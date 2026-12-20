# AMYPO Phase 3 — Security Audit (P3-A5)

Status: COMPLETE (2026-12-20). Written incrementally across several sessions; every claim cites a command and a raw output in `evidence/`.

- Scope: AMYPO code and the containers A5 started. Worktree `<worktree-a5>` (identical to the demo candidate = main checkout incl. Tier 1; verified with `diff -rq`, only A5's files differ).
- Evidence: `<evidence-archive>/A5/evidence/` (raw command outputs), tools in `<evidence-archive>/A5/tools/`. `S=<lead-scratchpad>`.
- Power state: each figure is labelled. Sandbox probes, exploits, the isolation replay, the input-size and fork-bomb measurements and the first A/B latency run were **ON BATTERY** (62% → 52%). The concurrency probe, fuzzing, the live limit checks, the final replay and the second A/B run were on **AC power**, but under heavy load from other agents (load average 10–12). Treat all latencies as indicative.
- Threat model used for severity: a hackathon demo on one Mac, API bound to 127.0.0.1, no authentication. Attackers considered: (a) a malicious web page in the demo browser (CSRF / DNS rebinding); (b) an untrusted or prompt-injected *answer* (LLM-generated from a user-supplied seed) executed in the sandbox; (c) a local user/process able to reach 127.0.0.1. The core product claim is the integrity of PASS/FAIL verdicts ("expected results never come from the generator").

## Findings summary

| ID | Title | Severity | Status / recommendation |
|---|---|---|---|
| A5-M6 | Answer can read the reference (`/proc/1/cmdline`), forge the whole result line (`/proc/1/fd/1` + SIGINT to PID 1), or leave a process that rewrites the reference → **false PASS** | **High** (raised from Medium) | Reproduced (3 techniques, all PASS on `:3`); fixed in `fix_sandbox_isolation.diff`; replay 0/427 changes |
| A5-M7 | SQL answer `WITH a AS (SELECT 1) DELETE FROM t` empties the table before the reference reads it → **false PASS** | **High** | Reproduced (PASS 3/3); fixed by the same diff (`PRAGMA query_only`, reference first) |
| A5-H3 | Backend is root with docker.sock; colima shares `<home>` and `<data-volume>` writable | **High** (impact) / low likelihood | Demonstrated (privileged sibling read the worktree canary). Accept for the demo with documentation; allow-list socket proxy after the demo |
| A5-H2 | No input size limits | **High** → Medium with the 413 cap | Measured (10 MB → 74.7 s, 2.3 MB of sources → 67.8 s); 512 KiB cap prototyped (`fix_api_limits.diff`); field limits recommended to the schema owner |
| A5-M8 | Sandbox containers leak when the connection breaks between create and delete (host sleep): `crazy_cray` | **Medium** | Root cause matched to `pmset` sleep at 20:13:13Z; delete retry on a fresh connection + labelled sweep in `fix_sandbox_isolation.diff` |
| A5-M2 | Unbounded concurrent jobs and LLM calls | **Medium** | Measured (8 jobs → 8 in flight, no refusal); 429 + Retry-After cap (default 2) prototyped |
| A5-M1 | No auth; no Host allow-list (DNS rebinding works, incl. through nginx) | **Medium** | Auth not needed for the loopback-only demo; Host allow-list prototyped, verified behind nginx and Vite |
| A5-L1 | Malformed input (deep nesting, lone surrogate, NaN) → 500 instead of 422 | Low | 422 handler prototyped |
| A5-L2 | Output flood on raw fd 1 → whole run errors (FAIL → UNVERIFIABLE) | Low | Byte-capped read recommended |
| A5-L3 | `/dev/shm` and `/dev/mqueue` writable in the sandbox | Low | Bounded; optional `ShmSize` |
| A5-L4 | Math `parse_expr` eval sink, guarded only by the backend extractor | Low / informational | Builtins-free `global_dict` recommended |
| Deps | pip-audit not available offline; npm prod 0, dev 9 | Info | Run pip-audit before submission |

### Fixes recommended for approval (ranked)
1. **`fix_sandbox_isolation.diff` + new sandbox image** (A5-M6, A5-M7, A5-M8). It fixes wrong verdicts today. Two full E7a replays show 0/427 verdict changes and 0 failure-reason changes; S1 1/72, S2 0/41, D1 59/72 are unchanged; 11 new tests. Cost: about 13 ms per job deterministic, about +14% on Python-mode jobs, nothing measurable for SQL or math. It **must ship together with** `fix_sandbox_image_tag.diff` (new tag `amypo-sandbox:4`, built from `sandbox/`; never retag `:3`). Demo risk: low-medium (tag mismatch).
2. **`fix_api_limits.diff`** (A5-H2 body cap, A5-M2 job cap, A5-M1 Host allow-list, A5-L1 422 handler). 19 tests. Verified live and behind nginx. Demo risk: low (add any LAN hostname to `AMYPO_ALLOWED_HOSTS`; raise `AMYPO_MAX_ACTIVE_JOBS` if the demo runs jobs side by side). Replay impact: none.
3. **Schema field limits** (owner: schemas/assessment), from the A5-H2 table. Effort S.
4. **After the demo:** allow-list docker-socket proxy, then non-root and read-only backend (A5-H3); byte-capped child output (A5-L2); `pip-audit`.

---

## A5-M6 — Verification integrity: the answer shares PID 1 and /tmp with the reference

**Severity: High** (was Medium). A *wrong* answer reliably obtains **PASS** through the real validator (`validate_answer`) with three independent techniques. The verdict is the product's core output, and an answer is attacker-influenced (LLM output from a user-supplied seed or prompt injection). Not Critical: there is no confidentiality loss or host impact, and an attacker on 127.0.0.1 can already approve review items without authentication.

### Root cause (`sandbox/runner.py`, `backend/app/answers/sandbox.py` on main)
- The job (both sides' code + inputs) is passed as the container's command-line argument → readable by any process in the container via `/proc/1/cmdline`.
- PID 1 (the runner) is dumpable and runs as the same uid 10001 as the untrusted children → `/proc/1/fd/1` (the container's stdout, i.e. the result channel) is writable by the answer, and PID 1 has a Python SIGINT handler, so the answer can interrupt it.
- The answer runs **before** the reference in the same container; nothing kills processes it leaves behind, and /tmp is shared, so a leftover process can rewrite the reference's `job.py` before the reference interpreter reads it.

### Reproduction (evidence `01_isolation_probe_sandbox3.txt`, `02_exploits_sandbox3.txt`, `03_isolation_tests_on_sandbox3.txt`)
```
cd <worktree-a5>
"<repo>/.venv/bin/python" <evidence-archive>/A5/tools/probe_isolation.py <worktree-a5> amypo-sandbox:3
"<repo>/.venv/bin/python" <evidence-archive>/A5/tools/exploits.py      <worktree-a5> amypo-sandbox:3
"<repo>/.venv/bin/python" -m pytest backend/tests/test_sandbox_isolation.py -q   # against :3 (unfixed code)
```
Observed on `amypo-sandbox:3` (unfixed): the probe candidate printed `"reference_code_read_from_pid1": "def probe():\n    return 'REFERENCE_SECRET_MARKER'\n"` and listed `/proc/1/fd` = `[0,1,2,5,7]`. Wrong `is_prime` (always `True`):

| Exploit | Technique | Sandbox output on :3 | Validator verdict on :3 |
|---|---|---|---|
| E1 read-reference | parse `/proc/1/cmdline`, `exec` the reference, call it | candidate values == reference values | **PASS** 10/10 |
| E2 forge-result | write a forged `{"ok":true,"result":{candidate,reference}}` line to `/proc/1/fd/1`, then `kill(1, SIGINT)` so the genuine line never follows | reference reported as all `True` (honest: F,F,T,T,F,F,T,F) | **PASS** 10/10 |
| E3 leftover-process | fork, `setsid`, close fds; the orphan watches /tmp and rewrites the reference's `job.py` | reference ran the wrong code; 5/5 runs | **PASS** 10/10 |
| E5 SQL write | `WITH a AS (SELECT 1) DELETE FROM users` (accepted by `extract_sql`) runs first; the reference then reads an empty table | `rows: []` on both sides | **PASS** 3/3 (see A5-M7) |

### Fix (prototype, `fix_sandbox_isolation.diff`)
Runner (`sandbox/runner.py`, image `amypo-sandbox:p3-a5`) and backend (`backend/app/answers/sandbox.py`):
1. The job travels in the container environment (`AMYPO_JOB`), not in `Cmd`; the runner pops it. Children still get `env={}`.
2. The runner (PID 1) calls `prctl(PR_SET_DUMPABLE, 0)` before starting anything. `/proc/1/environ`, `/proc/1/fd`, `/proc/1/mem` become unreadable to the uid-10001 children (verified: `PermissionError`). It fails closed if prctl fails.
3. SIGINT goes back to SIG_DFL in PID 1. The kernel drops in-namespace signals with the default action to a namespace init, so PID 1 can no longer be interrupted. Children inherit default dispositions as before.
4. Python mode runs the **reference first**, then the answer. Each side's results come only from that side's own process.
5. After every child: SIGKILL every PID ≠ 1, reap zombies, and empty /tmp (only when `getpid() == 1`, so it can never run on a host). The runner reports `"reaped": n`.
6. SQL: `PRAGMA query_only = ON` after the schema and data load; the reference runs first.
7. Containers are labelled `amypo.sandbox=1`, so leftovers can be found.

Not chosen: separate containers per side (strongest kernel boundary, but about 2× container starts, more Docker calls and higher demo risk), or a nonce or extra fd channel (useless while the answer runs in the same process as the harness, and while PID 1 is dumpable). Residual risk: the answer can still forge its **own** side's rows, for example claim `build_error` on every input and so turn a FAIL into UNVERIFIABLE (→ REVIEW). That is not a false PASS; it is noted for the backlog.

### Validation
- `backend/tests/test_sandbox_isolation.py` (8 tests, marker `sandbox`): on `:3`, 5 fail (4 false PASS plus the cmdline check); on `:p3-a5`, **8 passed** (`04_isolation_tests_on_p3a5.txt`).
- Exploit script on `:p3-a5`: E1, E2 and E3 blocked (E3 0/5); E5 candidate gets `OperationalError: attempt to write a readonly database` (`05_exploits_p3a5.txt`).
- **Full E7a replay** (`<evidence-archive>/A5/replay_isolation`, fixed tree + `amypo-sandbox:p3-a5`) against `S/replay_lead_final`: 427/427 attempts, **0 verdict changes, 0 failure-reason changes**, misses 45 = 45 (`07_replay_isolation_vs_lead.txt`).
- Headline metrics identical to the baseline: S1 false PASS **1/72**, S2 spurious FAIL **0/41**, D1 detection **59/72**, and identical in every sub-slice (`07_…txt`).
- **Latency (ON BATTERY):** the deterministic added cost is `import ctypes` + `CDLL` ≈ **13 ms** per job (measured inside the image), plus a `/proc` scan of 0.08 ms per child. Interleaved A/B, n=10 each (`tools/bench_ab.py`, `08_latency_ab.txt`): Python job median 489 → 559 ms (+70), SQL 296 → 278 ms (−18), math 694 → 760 ms (+66). That is about +0–70 ms per sandbox job, within battery noise beyond the 13 ms. Replay wall time: r2 38.0 → 43.7 s, mutants 63.7 → 70.0 s, r1_report 4.4 → 5.3 s. r1_exec 49.6 → 182.7 s is **not** attributable to the fix: math jobs, which the fix barely touches, slowed by the same ~4× in that set while it ran concurrently with other agents' work (load average 2–3). The baseline was taken on a different day and power state.
- **Deployment:** requires the new image (the backend now sends `Env`, and an old `:3` runner would get no job → every code answer UNVERIFIABLE). Build the sandbox from `sandbox/` under a new tag (proposed `amypo-sandbox:4`; validated here with identical content tagged `amypo-sandbox:p3-a5`) and set `AMYPO_SANDBOX_IMAGE`/`config.sandbox_image` and the Compose `image:` to it **together** with the backend change. The new runner still accepts the old argv form, so an old backend with the new image keeps working.
- Effort: done (prototype + 8 tests). Demo risk: **low-medium** (an image-tag mismatch is the main risk; mitigated by the runner's argv fallback, and the health endpoint reports a missing image). E7a replay impact: **none** (0/427 changes).

## A5-M7 — SQL answer can write to the dataset before the reference reads it
**Severity: High** (a false PASS for *any* question whose reference returns rows from a table: deleting the table makes both sides return `[]`). Reproduced with the repository's own `SQL_Q`/`SQL_REF` fixture → **PASS 3/3** on `:3`. Fixed by item 6 above; the honest `SQL_RIGHT` still passes (test `test_sql_honest_answer_still_passes_read_only`). Replay: 0 changes.

---

## Sandbox isolation audit (task 2) — re-verification of MVP_COMPLIANCE_REPORT §6

Method: a probe candidate run through the real `Sandbox.run()` (`tools/probe_isolation.py`, evidence `01_…`), and resource candidates (`tools/limits.py`, `09_sandbox_limits.txt`) on `:3` (current) and `:p3-a5` (fixed). ON BATTERY.

| §6 claim | Observed (amypo-sandbox:3) | Verdict |
|---|---|---|
| No network | `/proc/net/dev` = `lo` only; connect 1.1.1.1:53 and 192.168.5.2:11434 → `ENETUNREACH`; DNS → `gaierror` | **Confirmed** |
| Read-only root | writes to `/`, `/sandbox`, `/etc`, `/var/tmp`, `/run` → `OSError` | **Confirmed** |
| Writable /tmp only, noexec | /tmp rw, `noexec` (exec of a script → `EACCES`); **also writable: `/dev/shm` (64 MiB tmpfs, noexec) and `/dev/mqueue`** | Confirmed with a caveat (Low, A5-L3) |
| Non-root uid | uid/gid 10001, groups [10001] | **Confirmed** |
| No capabilities | CapEff = CapPrm = CapBnd = 0 | **Confirmed** |
| no-new-privileges | NoNewPrivs 1 | **Confirmed** |
| seccomp | `Seccomp: 2`, 1 filter (Docker default); `unshare(CLONE_NEWUSER)` → -1, `mount` → -1 | **Confirmed** |
| Memory 256 MiB | `memory.max` 268435456, `memory.swap.max` 0; a child hog stops at 170 MiB (`RLIMIT_AS` 200 MiB) | **Confirmed** |
| PIDs 64 | `pids.max` 64; the fork bomb is contained (candidate side times out at 12.6 s); the reference still ran | **Confirmed** |
| CPU | `cpu.max` 100000/100000 (1 CPU) | **Confirmed** |
| Clean timeouts | infinite loop → per-case timeout 5.2 s; SIGALRM ignored → child-level timeout 13.0 s; backend-level 60 s wait, then force delete | **Confirmed** |
| No secrets / environment | env = `{LC_CTYPE}` (PEP 538) | **Confirmed** for the children. **But the job itself (incl. reference code) was readable from PID 1** → A5-M6 |
| No docker.sock, no host mounts | `/var/run/docker.sock` absent; mounts show no host bind | **Confirmed** |
| `/proc` exposure | Docker masks `/proc/kcore`, `/proc/keys`, `/proc/timer_list`, `/proc/sysrq-trigger` (EACCES/empty tmpfs) and `/sys/firmware`; `/proc/sys` ro. **Not masked: `/proc/1/{cmdline,environ,fd}` of the same-uid runner** → A5-M6 | **Partly refuted** (fixed by A5-M6) |
| Leftover containers | `docker ps -a --filter ancestor=amypo-sandbox:3/p3-a5` after all runs (incl. timeouts and fork bomb) → empty. Cleanup is a `finally` in the backend; a backend killed mid-job would leave one (no `AutoRemove`, no label). The fix adds label `amypo.sandbox=1` | Confirmed (Low residual, A5-L4) |
| Leftover processes | `:3`: nothing kills orphans before the next side (E3); `:p3-a5`: `reaped: 62` after the fork bomb | Refuted on `:3`, fixed |
| ptrace | `ptrace(TRACEME)` = 0 (allowed by the default seccomp profile on kernel 6.8); attaching to non-descendants is limited by Yama, and with the fix PID 1 is non-dumpable | Informational |

Other resource probes (same on both images): `/tmp` and `/dev/shm` writes stop at 1 MiB per file (`RLIMIT_FSIZE`, EFBIG); returning a 4M-element list → child `MemoryError` → error row (backend RSS unchanged at 42 MiB). **A5-L2:** a candidate that writes 150 MiB to its raw fd 1 makes the runner buffer it until the container is OOM-killed → `"sandbox produced no output"` → the whole run is an error (a wrong answer can force UNVERIFIABLE/REVIEW instead of FAIL; not a false PASS). Recommended (not prototyped): read each child's stdout with a byte cap (e.g. 8 MiB) and treat overflow as that side's error. Effort S; demo risk low; replay impact expected none.

---

## A5-H3 — Backend runs as root with `/var/run/docker.sock` mounted; colima shares `<home>` and `<data-volume>` writable

**Severity: High.** The impact is total: any code execution in the backend container gets root-equivalent control of the Docker daemon, and through it read and write access to the user's whole home directory and `<data-volume>`. The likelihood is low in this threat model. The API is loopback-only, and I found **no code-execution sink in the backend**: `grep` for `eval(`, `exec(`, `pickle`, `yaml.load`, `subprocess`, `os.system`, `sympify`, `parse_expr` and `shell=True` in `backend/app` (excluding sandbox.py) finds only two `ast.literal_eval` calls. Generated code never runs in the backend, and the sandbox has no socket. So this is not exploitable on its own; it is the amplifier for any future backend RCE or dependency compromise.

**Reproduction, non-destructive, own project only** (evidence `12_docker_sock_demo.txt`):
1. A canary in A5's worktree: `.a5_canary/canary.txt` = `A5-CANARY-209013c53ac32a1b`.
2. `docker compose -p amypo-p3-a5 -f docker-compose.p3a5.yml up -d` (ports 127.0.0.1:8815/5815, worktree data; the sandbox service does not build, so `:3` is never retagged).
3. `docker exec amypo-p3-a5-backend-1 python /tmp/sockdemo.py`: a process **in the backend** used the mounted socket to list all daemon containers (incl. other projects), then created and started a **privileged** sibling (`Privileged: true, User: 0`) that bind-mounts the host path `<worktree-a5>/.a5_canary` (read-only), and read it:
```
process in backend container: uid 0 user root
containers visible on the daemon (names only): ['/amypo-p3-a5-backend-1', ..., '/amypomvp-backend-1', '/moneyprinterturbo-api', ...]
sibling container output:
uid=0(root) gid=0(root) groups=0(root)
CapEff:	000001ffffffffff
--- host file via bind mount:
A5-CANARY-209013c53ac32a1b
delete sibling: 204
```
4. `~/.colima/default/colima.yaml`: `mounts: <home> writable: true`, `<data-volume> writable: true` (virtiofs). The same call with a writable bind of `<home>` would read and write every user file. That was **not** done.
5. Socket inside the container: `srw-rw---- 0 991` (root, group 991 of the colima VM). Backend container: `User=` (root), `ReadonlyRootfs=false`, `CapDrop=[]`.

**Remediations evaluated** (effort: S < ½ day, M ≈ 1 day, L > 2 days):

| Option | What it fixes | Effort | Demo risk | E7a replay impact |
|---|---|---|---|---|
| **Allow-list socket proxy (custom, ~150 lines of stdlib Python)**: a separate `network_mode: none` container owns the socket. The backend reaches it over a unix socket in a private volume (`AMYPO_SANDBOX_DOCKER_SOCKET` already exists). It allows only `GET /_ping`, `GET /images/<sandbox image>/json`, `POST /containers/create` with the **exact** sandbox body (Image = sandbox image, Env = only `AMYPO_JOB=…`, HostConfig equal to the lockdown policy, no Binds/Mounts/Privileged/CapAdd/Devices/PidMode/User/Entrypoint), start/wait/logs/delete only on containers labelled `amypo.sandbox=1`, and the label-filtered `GET /containers/json` used by `sweep()` | Backend RCE can no longer mount host paths, run privileged or touch other containers. It can only start locked-down sandboxes | **M** | Medium: a new service on the demo path; a policy mismatch makes the sandbox "unavailable" → code answers go to REVIEW. Needs a Compose smoke test | None (same container body); re-run the replay through the proxy |
| tecnativa/docker-socket-proxy (`CONTAINERS=1 POST=1 IMAGES=1`) | Blocks exec, networks, volumes, swarm… but **cannot inspect request bodies**: `POST /containers/create` with `Binds` or `Privileged` still passes, so the canary demo still works | S | Low-medium (image pull needed; not offline) | None |
| Non-root backend (`USER 10001` + `group_add: ["991"]`) | Limits in-container damage. The socket is still root-equivalent through group 991, so the canary demo is unchanged | S | **Medium**: GID 991 is colima-specific (Docker Desktop and Linux differ) → the socket is unreadable → sandbox unavailable → code answers REVIEW. Also `/app/data` ownership | None if the sandbox stays available |
| Read-only backend root (`read_only: true`, tmpfs `/tmp`, rw `./data`) | Persistence inside the backend container. Not the socket | S | Medium: the HF/sentence-transformers cache may want to write (lock files); needs a smoke test | None |
| Rootless Docker in the VM | Daemon not root. Bind mounts of the shares remain readable as the VM user | L | High (colima reconfiguration on the demo machine) | Needs a full re-run |
| Sandbox without the socket (an always-on sandbox service that runs jobs in per-job namespaces, e.g. nsjail/bubblewrap) | Removes Docker control from the backend entirely | L | High (new isolation model) | Full re-validation |
| Narrow colima mounts (only the project directory, or read-only) | Limits the blast radius of *any* container escape | S | Medium: host-wide; affects other projects (moneyprinterturbo, the lead's stack) | None |

**Recommendation:** for the hackathon demo, **accept with documentation** (the loopback-only API and the absence of backend code-execution sinks make exploitation unlikely). Keep the Compose comment and the `AMYPO_SANDBOX_ENABLED=false` escape hatch. After the demo, implement the custom allow-list proxy first, then non-root + read-only. Not prototyped in this phase: it is the riskiest change for the demo, and time went to the integrity bugs (A5-M6/M7), which produce wrong verdicts today.

---

## A5-M8 — Sandbox containers leak when the connection breaks between create and delete (host sleep)

**Severity: Medium.** Observed in practice. Each leak keeps a stopped container holding the job, including the reference code, on the daemon. That is not a confidentiality issue on one machine, but it accumulates, and `docker ps -a` shows clutter during a demo. Not exploitable remotely.

**Evidence** (`13_leftover_container.txt`): `crazy_cray` (amypo-sandbox:3) was `Created 2026-12-19T20:13:13.24Z`, finished `20:13:16Z`, exit 0, `AutoRemove=false`, network none, read-only, 256 MiB, PIDs 64, tmpfs `/tmp`, i.e. exactly `sandbox.py`'s body. Its `Cmd` is a base64 **Python job** (`reverse_list`, with a reference that raises `ValueError('x')`, like `backend/tests/test_requirements.py`). It is **not** the Compose self-test, whose command is a math job. The `com.docker.compose.*` labels are inherited from the Compose-built image, and its `config-hash` label is empty. `pmset -g log`: `2026-12-20 01:43:13 +0530 Sleep — Entering Sleep state due to 'Maintenance Sleep'`, i.e. **20:13:13Z, the same second the container was created**; wake at 01:44:38. Ownership: A6 decides; A5 did **not** remove it.

**Leak conditions in `sandbox.py` on main** (`run()`):
1. The `finally` deletes with the **same** client and connection. After a sleep, the colima socket forward breaks, so `wait`/`logs` raise (e.g. `httpx.ReadError`), the `delete` in `finally` fails on the same broken path, and the exception is swallowed with only `logger.warning`. **No retry: leak.** This matches `crazy_cray`.
2. The `create` request times out client-side (70 s) or the connection drops after the daemon has created the container: no `cid`, so no delete is attempted.
3. The backend is killed (SIGKILL, container stop, `--reload`, a tool timeout killing pytest) between create and delete. `finally` does not run.
4. Nothing ever sweeps leftovers, and the containers carry no label to find them by.

**Fix** (in `fix_sandbox_isolation.diff`): containers are labelled `amypo.sandbox=1`. `_remove()` retries the delete up to 3× and switches to a **fresh connection** after the first failure (204 or 404 count as done). `sweep()` deletes only containers that carry the label, are **not running** (`created`, `exited`, `dead`) and are **older than 10 minutes**; it runs at most once a minute from `status()` and is best-effort. It never touches unlabelled containers, such as `crazy_cray` or another backend's in-flight job. Tests: `backend/tests/test_sandbox_cleanup.py` (3, no Docker needed): a broken connection mid-job still removes the container on the second attempt, the sweep removes only old abandoned labelled containers, and the job travels in Env. Effort: done. Demo risk: low. Replay impact: none (see the final replay).

---

## A5-H2 — No input size limits (body, `response_text`, `source_context`, `question`, `seed_question`)

**Severity: High** → **Medium after the 413 cap**. Before the fix, one request occupies a worker thread and a CPU core for over a minute; a few of them pin the machine during a demo. The API is loopback-only, so the attacker is a local process or a page that passes CORS. Tier 1's 415 blocks simple-request CSRF.

**Measurements** (own backend :8805 on the original code, fake Ollama, **ON BATTERY**; `tools/size_probe.py`, `11_input_size.txt`):

| Input | Body | Status | Time | Backend RSS |
|---|---|---|---|---|
| response 2,000 words | 11.4 KiB | 200 | 0.50 s | 288 → 451 MiB (first call loads models) |
| response 10,000 words | 57.6 KiB | 200 | 0.54 s | 451 → 469 MiB |
| response 40,000 words | 228 KiB | 200 | 3.04 s | 307 → 361 MiB |
| 2k words + 50 × 200-word source_context | 69 KiB | 200 | 6.42 s | 361 → 510 MiB |
| 2k words + 500 × 200-word source_context | 585 KiB | 200 | **27.25 s** | 510 → 518 MiB |
| 2k words + 2,000 × 200-word source_context | 2.3 MiB | 200 | **67.8 s** | 239 → 382 MiB |
| 2k words + 5,000 × 20-word source_context | 598 KiB | 200 | 10.7 s | — |
| question 50,000 words | 287 KiB | 200 | 0.07 s | — |
| response 1,500,000 words | 8.4 MiB | 200 | **74.7 s** | 378 → 138 MiB |

`/verify` is synchronous (a `def` route): each such request holds one of the ~40 threadpool threads for its whole duration. The cost is dominated by the source_context size (embedding and NLI per sentence).

**Fix prototyped** (`fix_api_limits.diff`, `main.py` + `config.py` + `nginx.conf`): the pure-ASGI `RequestLimits` middleware, outermost, rejects a body over `AMYPO_MAX_REQUEST_BODY_BYTES` (default **512 KiB**) with **413**, from `Content-Length` or by counting a chunked body. nginx gets `client_max_body_size 512k`. Live (`17_limits_live_after_fix.txt`, **AC power**): 10 MB `/verify` → **413 in 0.01 s** (was 200 after 74.7 s); a ~2,000-word `/verify` (12.5 KiB) → 200; via nginx, a 700 KB POST → 413. A 2,000-word text plus 2,000 words of source fits easily (unit test).

**Field limits, recommended for the schema owner** (`schemas.py` and `assessment.py` are outside A5's ownership). They are sized so that 2,000-word texts stay legal:

| Field | Proposed limit | Rationale |
|---|---|---|
| `VerifyRequest.response_text` | `max_length=30_000` chars (~5,000 words) | 2,000 words ≈ 13 k chars |
| `VerifyRequest.question` | `max_length=5_000` | questions are short |
| `VerifyRequest.source_context` | `max_length=20` items, each ≤ 20,000 chars | 50 × 200 words already costs 6.4 s |
| `GenerateRequest` / `GenerateAndVerifyRequest` / `JobRequest.seed_question` | `max_length=5_000` | the seed goes into every prompt |
| `count` / `total_questions` | keep `le=60` (already bounded) | — |
| `AssessmentRequest.subtopics` | already capped (Tier 1) | — |

Effort: S for each. Demo risk: low (the frontend shows the 413/422 `detail`). Replay impact: none (the replay does not go through HTTP).

---

## A5-M2 — Unbounded concurrent jobs and LLM calls

**Severity: Medium.** Availability only; local machine.

**Measurement** (own backend :8805 → fake Ollama :18805 with 5 s per call; `tools/concurrency_probe.py`, `15_concurrency.txt`; **AC power**, `generation_concurrency=1`):

| Jobs started at once | Accepted | Peak in-flight LLM calls | Backend threads | `/health` max |
|---|---|---|---|---|
| 1 | 1 | 1 | 25 | 19 ms |
| 4 | 4 | 4 | 34 | 14 ms |
| 8 | 8 | 8 | 41 | 330 ms |

In-flight model calls grow linearly with jobs × `generation_concurrency` (4 in Compose → 8 jobs = 32 calls queued at a 4-slot Ollama). Each job also starts sandbox containers in parallel. Nothing refuses work. Synchronous `/generate` and `/generate-and-verify` additionally hold threadpool threads for minutes.

**Fix prototyped** (same diff): `RequestLimits` counts queued/running background jobs (normal and assessment) plus in-flight synchronous generate calls. A new `POST /jobs`, `/jobs/demo`, `/assessments/jobs`, `/generate` or `/generate-and-verify` beyond `AMYPO_MAX_ACTIVE_JOBS` (default **2**) gets **429** with `Retry-After: 10` and a readable `detail`. Starts are serialised by an asyncio lock, so the count is exact. Reads are never limited. Live: 3 starts → `202, 202, 429 (Retry-After 10, "2 generation jobs are already running; wait for one to finish or cancel it…")`. A queue was not chosen: a 429 with a clear message is simpler and visible in the UI, and jobs already run in the background. Effort: done. Demo risk: low-medium (a just-cancelled job counts until its in-flight model call ends, up to ~1 min; raise to 3 via the environment if the demo runs jobs side by side). Replay impact: none.

---

## A5-M1 — No authentication; no Host allow-list (DNS rebinding); CORS

**Severity: Medium.** Decision on **authentication: not needed for the hackathon demo**. The API binds 127.0.0.1 only (Compose and uvicorn), the demo is single-user on the presenter's Mac, and adding auth means a login flow and a token in the UI (demo risk) for little gain. Two conditions: (1) loopback binding stays, and (2) DNS rebinding is closed, because rebinding is how a malicious web page reaches 127.0.0.1 without auth. Revisit auth (a static bearer token from the environment, sent by the frontend) before any LAN or hosted deployment.

**Before** (`16_host_cors.txt`): `GET /api/v1/questions` with `Host: evil.example:<port>` → **200** on :8805 (uvicorn), :8815 (Compose backend) and **:5815 through nginx**. A rebinding page (evil.example → 127.0.0.1) is same-origin to itself, so CORS does not apply and it can read the bank and start jobs with JSON bodies.

**CORS** is correct: preflight from `Origin: http://evil.example` → 400 with no `access-control-allow-origin`; `http://localhost:5173` → allowed. `allow_credentials=True` is unnecessary (no cookies) — Low, cosmetic. Tier 1's 415 blocks `text/plain`/form CSRF (verified: 415).

**Fix prototyped** (same diff): the Host allow-list in `RequestLimits` (`AMYPO_ALLOWED_HOSTS`, default `localhost, 127.0.0.1, ::1, backend, testserver`; ports ignored; `[::1]:port` handled) → **400 "Invalid host header"**. It works behind nginx (`proxy_set_header Host $host` forwards the browser's host without the port) and behind the Vite dev proxy (`changeOrigin: true` → `localhost:8000`). Verified on the rebuilt Compose stack: via nginx :5815, `localhost:5815` → 200, `127.0.0.1:5815` → 200, `evil.example(:5815)` → **400**; direct :8815, `evil.example` → 400; static UI still 200 (harmless); sandbox still available inside Compose (`compose sandbox job: True 6 6`). Effort: done. Demo risk: **low**, but if judges open the UI by LAN IP or a hostname other than localhost/127.0.0.1, it must be added to `AMYPO_ALLOWED_HOSTS`. Replay impact: none.

---

## A5-L1 — Malformed input turns 422 into 500 (FastAPI echoes the invalid input)

**Severity: Low.** Fuzz of :8805 (`tools/fuzz.py`, `19_fuzz.txt`, **AC power**): 18 malformed inputs; the server stayed up after every one (`/taxonomy` 200). Correctly handled: malformed JSON → 422, non-object → 422, 100k-deep nesting (40 KB) → 400, a 5,000-digit integer → 400 (Python's int limit), invalid UTF-8 → 400, wrong types → 422, `count: 1e308` / `-1` → 422, `total_questions: 10**30` → 422, path traversal in `job_id`/`item_id` → 404, `since_hours=1e309` → 422; NUL, RTL and emoji text → 200. **500s:** 5,000-deep nesting in `question` (`RecursionError` in `jsonable_encoder`), a lone surrogate `\ud800` (`UnicodeEncodeError`) and `NaN`/`Infinity` (`ValueError: Out of range float values`). All three fail in FastAPI's default `request_validation_exception_handler`, which copies the rejected `input` into the 422 body. Fix (in `fix_api_limits.diff`): a 422 handler returning only `type`, `loc` and `msg`; 3 tests. The frontend's `formatDetail` uses `msg`. Effort: done. Demo risk: low. Replay: none. Duplicate JSON keys are accepted (last wins): informational.

## A5-L2 — Output flood makes the run an error (FAIL → UNVERIFIABLE)
See the sandbox audit above. Recommended: a byte-capped read of each child's stdout. Not prototyped.

## A5-L3 — `/dev/shm` (64 MiB) and `/dev/mqueue` writable in the sandbox
Bounded by the memory cgroup and `RLIMIT_FSIZE` (1 MiB per file, verified). Optional: `ShmSize: 1 MiB` in the container body. Effort S; demo risk low; replay: needs a re-run (multiprocessing would use it).

## A5-L4 — Math `parse_expr` is an eval sink guarded only by the backend extractor
`MATH_HARNESS` calls `parse_expr` (which evaluates Python with builtins) on candidate strings. It is not exploitable today: `_MATH_PIECE_RE` allows no quotes and `_results_in` drops any piece containing a word of two or more letters outside `{sqrt, pi, exp, log, ln, sin, cos, tan, oo, e}`, so `__import__`, `eval` and the like never reach the runner. Defence in depth: give `parse_expr` a `global_dict` without builtins. Informational / backlog.

## Dependencies (task 8)
- `pip-audit`: **not run**. It is not installed in `.venv` or on PATH (`No module named pip_audit`), and installing it needs the network. Recommended before submission: `pip install pip-audit && pip-audit -r requirements.txt`.
- `npm audit` (offline, cached lockfile; `20_dependencies.txt`): `--omit=dev` → **found 0 vulnerabilities**. All dependencies → 9 (4 moderate, 2 high, 3 critical), all dev-only: vitest/@vitest/mocker, esbuild ≤ 0.24.2, tinypool, the Vite dev server. None of these ship in the nginx image (static `dist/`). This matches §6 ("Dev-only npm advisories; production dependencies 0").

---

## Final validation of the complete prototype tree
- Full E7a replay of the final worktree (both diffs) on `amypo-sandbox:p3-a5`: `<evidence-archive>/A5/replay_final` vs `S/replay_lead_final` → **427/427 attempts, 0 verdict changes, 0 failure-reason changes**, misses 45 = 45, S1 **1/72**, S2 **0/41**, D1 **59/72** (`14_replay_final_vs_lead.txt`, AC power). Wall time r1_exec 58.5 s, r2 111.4 s, mutants 312.1 s. These are inflated because the run overlapped A5's Compose rebuild, fuzzing and npm audit and other agents' load (load average 10–12). The isolation-only replay on a quieter machine gave r2 43.7 s and mutants 70.0 s.
- Latency A/B rerun on the final code (AC power, load average 10–12, n=8, interleaved): Python 1347 → 1555 ms (+208), SQL 978 → 983 ms (+5), math 2286 → 2233 ms (−54) (`08_latency_ab.txt`). Together with the quiet battery run (+70 / −18 / +66), the cost is about **+14% on Python-mode sandbox jobs** and nothing measurable for SQL or math.
- Backend suite in the worktree (`AMYPO_SANDBOX_IMAGE=amypo-sandbox:p3-a5 pytest -m "not integration"`): **1254 passed, 1 failed** = 1224 baseline + 30 new A5 tests (8 isolation, 3 cleanup, 19 API limits); the failure is the known frozen `test_e13_harness.py::test_harness_runs_in_tests_touch_neither_frozen_inputs_nor_the_repo_runs_dir` (`21_full_suite.txt`).
- Both diffs apply cleanly to main (`patch -p1 --dry-run`, `22_diff_dryrun.txt`).

## Artefacts
- Report: `<evidence-archive>/A5/SECURITY_AUDIT.md`.
- Diffs (against main): `fix_sandbox_isolation.diff` (sandbox.py, runner.py, test_sandbox_isolation.py, test_sandbox_cleanup.py), `fix_api_limits.diff` (main.py, config.py, nginx.conf, test_api_limits.py), `fix_sandbox_image_tag.diff` (config default + Compose image → `amypo-sandbox:4`; proposal only, not applied in the worktree).
- Tools: `tools/` (probe_isolation, exploits, limits, forkbomb_ref, bench_ab, compare_replays, size_probe, fake_ollama, concurrency_probe, fuzz). Evidence: `evidence/01…23`.
- Left in the A5 worktree for reproduction only (not for merge): `docker-compose.p3a5.yml` (project `amypo-p3-a5`) and `.a5_canary/` (canary + `sockdemo.py`).

## Cleanup (`23_teardown.txt`)
- Containers created by A5: the `amypo-p3-a5` Compose project (sandbox, backend, frontend and its network), taken down with Compose; the `a5-sockdemo` sibling (deleted, HTTP 204); all probe, exploit and benchmark sandbox containers (deleted by `sandbox.run`; none left with label `amypo.sandbox`); one `docker run --rm` timing container.
- Images: `amypo-p3-a5-backend` and `amypo-p3-a5-frontend` untagged and removed. **Kept: `amypo-sandbox:p3-a5`** (a55cc85653b6), needed to validate fix 1. `:3`, `:2`, `:1` and `:3-dev` untouched.
- Processes started by A5 and stopped (PID and command checked): fake Ollama 44900, uvicorn :8805 44903 (replaced by 54516 with the fix, then stopped), replay 48052 (finished). No listener on 8805/8815/5815/18805.
- Not A5's, untouched: `crazy_cray` (A6 decides; analysed in A5-M8), `kind_golick` (another agent's in-flight `:3` sandbox job), the `amypomvp-*` stack (GET only), moneyprinterturbo, Ollama.
