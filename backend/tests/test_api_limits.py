"""A5 API hardening: Host allow-list (DNS rebinding), body-size cap, active-job cap."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.app import main
from backend.app.config import settings


@pytest.fixture
def client():
    return TestClient(main.app)


@pytest.mark.parametrize("host", ["localhost", "localhost:5173", "127.0.0.1:8000", "[::1]:8000", "backend:8000",
                                  "testserver"])
def test_known_hosts_are_served(client, host):
    assert client.get("/api/v1/taxonomy", headers={"Host": host}).status_code == 200


@pytest.mark.parametrize("host", ["evil.example", "evil.example:8000", "localhost.evil.example", "127.0.0.1.nip.io:8000"])
def test_a_rebinding_host_is_refused(client, host):
    r = client.get("/api/v1/taxonomy", headers={"Host": host})
    assert r.status_code == 400 and r.json()["detail"] == "Invalid host header"


def test_a_body_over_the_cap_is_refused_before_parsing(client, monkeypatch):
    monkeypatch.setattr(settings, "max_request_body_bytes", 1000)
    r = client.post("/api/v1/verify", content=b'{"response_text": "' + b"x" * 2000 + b'"}',
                    headers={"Content-Type": "application/json"})
    assert r.status_code == 413


def test_a_chunked_body_over_the_cap_is_refused(client, monkeypatch):
    monkeypatch.setattr(settings, "max_request_body_bytes", 1000)

    def chunks():
        yield b'{"response_text": "'
        for _ in range(10):
            yield b"x" * 200
        yield b'"}'

    r = client.post("/api/v1/verify", content=chunks(), headers={"Content-Type": "application/json"})
    assert r.status_code == 413


def test_a_two_thousand_word_text_is_within_the_default_cap():
    body = ('{"response_text": "' + " ".join(["word"] * 2000) + '", "source_context": ["'
            + " ".join(["source"] * 2000) + '"]}')
    assert len(body.encode()) < settings.max_request_body_bytes


def test_starting_work_beyond_the_cap_gets_429(client, monkeypatch):
    monkeypatch.setattr(settings, "max_active_jobs", 2)
    monkeypatch.setattr(main.RequestLimits, "_active_jobs", lambda self: 2)
    r = client.post("/api/v1/jobs", json={"seed_question": "Write a function that reverses a list.", "count": 1})
    assert r.status_code == 429 and r.headers["retry-after"] == "10"
    assert "already running" in r.json()["detail"]


def test_reading_is_never_limited_by_the_job_cap(client, monkeypatch):
    monkeypatch.setattr(main.RequestLimits, "_active_jobs", lambda self: 99)
    assert client.get("/api/v1/jobs").status_code == 200


def test_the_job_cap_counts_real_jobs(monkeypatch):
    from backend.app.jobs import jobs

    limits = main.RequestLimits(app=None)
    monkeypatch.setattr(jobs, "list", lambda limit=20: [{"status": "running"}, {"status": "completed"},
                                                        {"status": "queued"}])
    assert limits._active_jobs() >= 2


@pytest.mark.parametrize("body", [
    b'{"response_text": "a", "question": ' + b"[" * 5000 + b"]" * 5000 + b"}",
    b'{"response_text": "\\ud800 lone"}',
    b'{"response_text": "a", "source_context": [NaN, Infinity]}',
], ids=["deep-nesting", "lone-surrogate", "nan"])
def test_malformed_input_is_a_422_never_a_500(client, body):
    r = client.post("/api/v1/verify", content=body, headers={"Content-Type": "application/json"})
    assert r.status_code == 422
    assert all(set(e) <= {"type", "loc", "msg"} for e in r.json()["detail"])
