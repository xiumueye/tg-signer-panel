# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
"""Offline lifecycle checks for the combined container entry point."""

import importlib.util
import json
import signal
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location(
        "container_runtime", ROOT / "docker/run_container.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "STATE_FILE", tmp_path / "services.json")
    monkeypatch.setenv("TG_SIGNER_WORKDIR", str(tmp_path))
    (tmp_path / "proxy.json").write_text(
        json.dumps({"controller_url": "http://mihomo:9090"}), encoding="utf-8"
    )
    monkeypatch.setattr(module, "wait_for_proxy", lambda *_: True)
    monkeypatch.setattr(module.subprocess, "run", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(module.os, "killpg", lambda *_: None, raising=False)
    return module


class Child:
    def __init__(self, name, events):
        self.name = name
        self.events = events
        self.pid = 100 + len(events)
        self.status = None

    def poll(self):
        return self.status

    def terminate(self):
        self.events.append(("terminate", self.name))
        self.status = 0

    def wait(self, timeout):
        self.events.append(("wait", self.name, timeout))
        return self.status


def test_start_failure_closes_started_services(runtime, monkeypatch):
    events = []
    child = Child("proxy", events)

    def start(command, **_kwargs):
        if command[0] == "tg-signer":
            raise OSError("offline failure")
        return child

    monkeypatch.setattr(runtime.subprocess, "Popen", start)
    assert runtime.run() == 1
    assert events == [("terminate", "proxy"), ("wait", "proxy", 20)]
    assert not runtime.STATE_FILE.exists()


def test_unexpected_exit_closes_remaining_services(runtime, monkeypatch):
    events = []
    children = []

    def start(command, **_kwargs):
        name = ["proxy", "webui", "scheduler"][len(children)]
        child = Child(name, events)
        children.append(child)
        if name == "scheduler":
            child.status = 0
        return child

    monkeypatch.setattr(runtime.subprocess, "Popen", start)
    assert runtime.run() == 1
    assert [event[1] for event in events if event[0] == "terminate"] == [
        "webui",
        "proxy",
    ]
    assert not runtime.STATE_FILE.exists()


def test_sigterm_stops_scheduler_before_webui_and_proxy(runtime, monkeypatch):
    events = []
    children = []
    handlers = {}
    previous = {}

    def register(signum, handler):
        previous.setdefault(signum, signal.SIG_DFL)
        result = handlers.get(signum, previous[signum])
        handlers[signum] = handler
        return result

    def start(_command, **_kwargs):
        name = ["proxy", "webui", "scheduler"][len(children)]
        child = Child(name, events)
        children.append(child)
        if name == "scheduler":
            handlers[signal.SIGTERM](signal.SIGTERM, None)
        return child

    monkeypatch.setattr(runtime.signal, "signal", register)
    monkeypatch.setattr(runtime.subprocess, "Popen", start)
    assert runtime.run() == 0
    assert [event[1] for event in events if event[0] == "terminate"] == [
        "scheduler",
        "webui",
        "proxy",
    ]
    assert handlers == previous
    assert not runtime.STATE_FILE.exists()


def test_scheduler_shutdown_timeout_fails_container(runtime, monkeypatch, tmp_path):
    events = []
    child = Child("scheduler", events)

    def wait(timeout):
        if timeout != 5:
            raise subprocess.TimeoutExpired("scheduler", timeout)
        return -9

    monkeypatch.setattr(child, "wait", wait)
    monkeypatch.setattr(
        child, "kill", lambda: events.append(("kill", "scheduler")), raising=False
    )
    assert runtime.stop_services({"scheduler": child}, tmp_path) is False
    assert events == [("terminate", "scheduler"), ("kill", "scheduler")]
