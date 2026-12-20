"""Sandbox containers must not be left behind when the connection that ran the job breaks
(the host slept between create and delete: a real leftover, `crazy_cray`, 2026-12-19), and
abandoned labelled containers are swept. No Docker needed: the Engine API is faked."""

from __future__ import annotations

import json
import time

import httpx
import pytest

from backend.app.answers import sandbox as sb


class FakeDocker:
    def __init__(self, *, wait_error: bool = False, first_delete_error: bool = False, listed=()):
        self.wait_error, self.first_delete_error = wait_error, first_delete_error
        self.listed = list(listed)
        self.deleted: list[str] = []
        self.delete_attempts = 0
        self.created_body = None

    def handler(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        if method == "POST" and path == "/containers/create":
            self.created_body = json.loads(request.content)
            return httpx.Response(201, json={"Id": "c0ffee" * 10})
        if method == "POST" and path.endswith("/start"):
            return httpx.Response(204)
        if method == "POST" and path.endswith("/wait"):
            if self.wait_error:
                raise httpx.ReadError("connection reset (host slept)")
            return httpx.Response(200, json={"StatusCode": 0})
        if method == "GET" and path.endswith("/logs"):
            line = json.dumps({"ok": True, "result": {}}).encode() + b"\n"
            return httpx.Response(200, content=b"\x01\x00\x00\x00" + len(line).to_bytes(4, "big") + line)
        if method == "GET" and path == "/containers/json":
            assert json.loads(request.url.params["filters"])["label"] == ["amypo.sandbox=1"]
            return httpx.Response(200, json=self.listed)
        if method == "DELETE":
            self.delete_attempts += 1
            if self.first_delete_error and self.delete_attempts == 1:
                raise httpx.ReadError("connection reset")
            self.deleted.append(path.rsplit("/", 1)[-1])
            return httpx.Response(204)
        return httpx.Response(404)


@pytest.fixture
def fake(monkeypatch):
    def install(docker: FakeDocker) -> sb.Sandbox:
        box = sb.Sandbox()
        monkeypatch.setattr(box, "status", lambda refresh=False: (True, "ok"))
        monkeypatch.setattr(box, "_client", lambda timeout: httpx.Client(
            transport=httpx.MockTransport(docker.handler), base_url="http://docker", timeout=timeout))
        monkeypatch.setattr(sb.time, "sleep", lambda s: None)
        return box
    return install


def test_the_job_travels_in_the_environment_not_on_the_command_line(fake):
    docker = FakeDocker()
    fake(docker).run({"mode": "math", "program": "ANSWER = 2", "candidate": ["2"]})
    body = docker.created_body
    assert "Cmd" not in body and len(body["Env"]) == 1 and body["Env"][0].startswith("AMYPO_JOB=")
    assert body["Labels"] == {"amypo.sandbox": "1"}
    assert docker.deleted == ["c0ffee" * 10]


def test_a_broken_connection_mid_job_still_removes_the_container(fake):
    docker = FakeDocker(wait_error=True, first_delete_error=True)
    with pytest.raises(httpx.ReadError):
        fake(docker).run({"mode": "math", "program": "ANSWER = 2", "candidate": ["2"]})
    # The first delete (same, broken connection) failed; a fresh connection removed it.
    assert docker.delete_attempts == 2 and docker.deleted == ["c0ffee" * 10]


def test_sweep_removes_only_old_abandoned_labelled_containers(fake):
    now = time.time()
    docker = FakeDocker(listed=[
        {"Id": "old", "Created": now - 3600, "Labels": {"amypo.sandbox": "1"}},
        {"Id": "recent", "Created": now - 30, "Labels": {"amypo.sandbox": "1"}},
        {"Id": "unlabelled", "Created": now - 3600, "Labels": {}},
    ])
    assert fake(docker).sweep() == 1
    assert docker.deleted == ["old"]
