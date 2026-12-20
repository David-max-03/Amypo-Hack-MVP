"""Run untrusted code in a throwaway, locked-down container.

Generated code never runs in this process or on the host. Every job starts a fresh
container from the `amypo-sandbox` image with:

  * no network (NetworkMode none)
  * a read-only root filesystem and a 16 MB noexec /tmp
  * memory, CPU and process-count limits
  * every capability dropped, no-new-privileges, an unprivileged user
  * an empty environment and nothing from the host mounted

The job travels in the container's environment (AMYPO_JOB) - not on its command line,
which every process inside could read from /proc/1/cmdline; the runner makes itself
unreadable before it starts any program, then removes the variable. The result comes back
on stdout. The container is deleted afterwards whatever happened. The Docker Engine API is spoken
directly over its unix socket, so no extra client library is needed.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import struct
import time
from pathlib import Path
from typing import Any

import httpx

from ..config import settings

logger = logging.getLogger(__name__)


class SandboxUnavailable(RuntimeError):
    pass


def _socket_path() -> str | None:
    candidates = [settings.sandbox_docker_socket] if settings.sandbox_docker_socket else []
    host = os.environ.get("DOCKER_HOST", "")
    if host.startswith("unix://"):
        candidates.append(host[len("unix://"):])
    candidates += [
        "/var/run/docker.sock",
        str(Path.home() / ".colima" / "default" / "docker.sock"),
        str(Path.home() / ".docker" / "run" / "docker.sock"),
    ]
    return next((c for c in candidates if c and Path(c).exists()), None)


def _demux(raw: bytes) -> str:
    """Docker's log stream frames each chunk with an 8-byte header; keep stdout."""
    out, i = [], 0
    while i + 8 <= len(raw):
        stream, size = raw[i], struct.unpack(">I", raw[i + 4 : i + 8])[0]
        chunk = raw[i + 8 : i + 8 + size]
        if stream == 1:
            out.append(chunk)
        i += 8 + size
    return b"".join(out).decode("utf-8", "replace") if out else raw.decode("utf-8", "replace")


class Sandbox:
    def __init__(self) -> None:
        self._checked_at = 0.0
        self._status: tuple[bool, str] = (False, "not checked")

    def _client(self, timeout: float) -> httpx.Client:
        sock = _socket_path()
        if not sock:
            raise SandboxUnavailable("no Docker socket found")
        return httpx.Client(transport=httpx.HTTPTransport(uds=sock), base_url="http://docker", timeout=timeout)

    def status(self, refresh: bool = False) -> tuple[bool, str]:
        """(available, detail). Cached for a minute: health is polled often."""
        if not refresh and time.monotonic() - self._checked_at < 60:
            return self._status
        self._checked_at = time.monotonic()
        if not settings.sandbox_enabled:
            self._status = (False, "disabled by configuration")
            return self._status
        try:
            with self._client(5) as client:
                client.get("/_ping").raise_for_status()
                image = client.get(f"/images/{settings.sandbox_image}/json")
                if image.status_code != 200:
                    self._status = (False, f"image {settings.sandbox_image} is not built")
                else:
                    self._status = (True, f"docker sandbox ({settings.sandbox_image})")
        except Exception as exc:
            self._status = (False, f"{type(exc).__name__}: {exc}"[:200])
        if self._status[0]:
            try:  # at most once a minute (the status cache), best effort
                self.sweep()
            except Exception as exc:  # pragma: no cover - never blocks the health check
                logger.warning("sandbox sweep failed: %s", exc)
        return self._status

    @property
    def available(self) -> bool:
        return self.status()[0]

    def run(self, job: dict[str, Any]) -> dict[str, Any]:
        """Execute one job and return the runner's result. Raises SandboxUnavailable."""
        ok, detail = self.status()
        if not ok:
            raise SandboxUnavailable(detail)
        arg = base64.b64encode(json.dumps(job).encode()).decode()
        body = {
            "Image": settings.sandbox_image,
            # The job, for the runner only: the programs it starts get an empty environment.
            "Env": [f"AMYPO_JOB={arg}"],
            # Lets a leftover container be found (docker ps -a --filter label=amypo.sandbox).
            "Labels": {"amypo.sandbox": "1"},
            "NetworkDisabled": True,
            "HostConfig": {
                "NetworkMode": "none",
                "Memory": settings.sandbox_memory_mb * 1024 * 1024,
                "MemorySwap": settings.sandbox_memory_mb * 1024 * 1024,
                "NanoCpus": int(settings.sandbox_cpus * 1e9),
                "PidsLimit": 64,
                "ReadonlyRootfs": True,
                "Tmpfs": {"/tmp": "rw,noexec,nosuid,size=16m"},
                "CapDrop": ["ALL"],
                "SecurityOpt": ["no-new-privileges"],
            },
        }
        timeout = settings.sandbox_timeout_s
        with self._client(timeout + 10) as client:
            created = client.post("/containers/create", json=body)
            if created.status_code >= 300:
                raise SandboxUnavailable(f"could not create sandbox container: {created.text[:200]}")
            cid = created.json()["Id"]
            try:
                client.post(f"/containers/{cid}/start").raise_for_status()
                try:
                    client.post(f"/containers/{cid}/wait", timeout=timeout)
                except httpx.TimeoutException:
                    return {"ok": False, "error": f"sandbox timed out after {timeout:.0f} s", "timeout": True}
                logs = client.get(f"/containers/{cid}/logs", params={"stdout": 1, "stderr": 0})
                lines = _demux(logs.content).strip().splitlines()
                if not lines:
                    return {"ok": False, "error": "sandbox produced no output"}
                return json.loads(lines[-1])
            finally:
                self._remove(client, cid)

    def _remove(self, client: httpx.Client, cid: str) -> bool:
        """Delete one container. The connection that ran the job may be the thing that broke
        (the host slept, the Docker VM's socket forward dropped), so later attempts use a
        fresh connection. Whatever still fails is left to sweep()."""
        for attempt in range(3):
            fresh = None
            try:
                use = client if attempt == 0 else (fresh := self._client(15))
                if use.delete(f"/containers/{cid}", params={"force": 1}).status_code in (204, 404):
                    return True
            except Exception:
                pass
            finally:
                if fresh is not None:
                    fresh.close()
            time.sleep(0.5 * (attempt + 1))
        logger.warning("could not remove sandbox container %s; sweep() will retry", cid[:12])
        return False

    def sweep(self, older_than_s: float = 600.0) -> int:
        """Remove sandbox containers this code labelled and then abandoned: not running and
        older than `older_than_s` (a backend killed mid-job, a host that slept between create
        and delete). Running containers and anything without the label are never touched."""
        filters = json.dumps({"label": ["amypo.sandbox=1"], "status": ["created", "exited", "dead"]})
        removed = 0
        with self._client(10) as client:
            listed = client.get("/containers/json", params={"all": 1, "filters": filters})
            listed.raise_for_status()
            cutoff = time.time() - older_than_s
            for item in listed.json():
                if item.get("Created", cutoff) < cutoff and (item.get("Labels") or {}).get("amypo.sandbox") == "1":
                    if self._remove(client, item["Id"]):
                        removed += 1
        if removed:
            logger.info("removed %d abandoned sandbox container(s)", removed)
        return removed


sandbox = Sandbox()
