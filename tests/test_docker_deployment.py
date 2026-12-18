# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
"""Offline checks for persistent Docker initialization and the hourly launcher."""

import asyncio
import importlib.util
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def initializer():
    return load_module("docker_test_init", ROOT / "docker/init_data.py")


def test_initializer_creates_container_defaults(tmp_path, monkeypatch, initializer):
    monkeypatch.setenv("TG_SIGNER_MIHOMO_API", "http://mihomo:9090")
    monkeypatch.setenv("TG_SIGNER_SOCKS_HOST", "mihomo")
    monkeypatch.setenv("TG_SIGNER_PROXY_ALLOW_LAN", "true")
    initializer.initialize_data(tmp_path)
    config_dir = tmp_path / "signs/chatuserfl_hourly"
    config = json.loads((config_dir / "config.json").read_text(encoding="utf-8"))
    assert config["chats"][0]["chat_id"] == "@chatuserfl_bot"
    assert config["chats"][0]["actions"] == [{"action": 3, "text": "立即签到"}]
    assert json.loads((config_dir / "runtime.json").read_text()) == {
        "interval_seconds": 3600,
        "delay_seconds_min": 60,
        "delay_seconds_max": 120,
    }
    proxy = json.loads((tmp_path / "proxy.json").read_text())
    core = json.loads((tmp_path / "mihomo/config.yaml").read_text())
    assert proxy["controller_url"] == "http://mihomo:9090"
    assert proxy["socks_host"] == "mihomo"
    assert core["allow-lan"] is True
    assert core["external-controller"] == "0.0.0.0:9090"
    assert core["secret"] == proxy["controller_secret"]


def test_initializer_preserves_saved_data(tmp_path, initializer):
    initializer.initialize_data(tmp_path)
    interval = tmp_path / "signs/chatuserfl_hourly/runtime.json"
    interval.write_text('{"interval_seconds":7200}', encoding="utf-8")
    status = tmp_path / "hourly-task-status.json"
    status.write_text('{"next_run_at":"fixture"}', encoding="utf-8")
    control = tmp_path / "signs/chatuserfl_hourly/control.json"
    control.write_text('{"paused":true}', encoding="utf-8")
    paths = [path for path in tmp_path.rglob("*") if path.is_file()]
    before = {path: path.read_bytes() for path in paths}
    initializer.initialize_data(tmp_path)
    assert {path: path.read_bytes() for path in paths} == before


def test_initializer_does_not_restore_interval_after_daily_switch(
    tmp_path, initializer
):
    initializer.initialize_data(tmp_path)
    runtime = tmp_path / "signs/chatuserfl_hourly/runtime.json"
    runtime.unlink()
    initializer.initialize_data(tmp_path)
    assert not runtime.exists()


def test_runner_uses_configured_paths_and_account(tmp_path, monkeypatch):
    monkeypatch.setenv("TG_SIGNER_WORKDIR", str(tmp_path / "data"))
    monkeypatch.setenv("TG_SIGNER_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("TG_ACCOUNT", "offline_account")
    runner = load_module("docker_test_runner", ROOT / "runtime-config/run_hourly.py")
    assert runner.WORKDIR == tmp_path / "data"
    assert runner.STATE_FILE == tmp_path / "data/hourly-task-status.json"
    assert runner.LOG_DIR == tmp_path / "logs"
    captured = {}

    class FixtureStop(BaseException):
        pass

    def construct(**kwargs):
        captured.update(kwargs)
        raise FixtureStop

    monkeypatch.setattr(runner, "get_proxy", lambda **kwargs: None)
    monkeypatch.setattr(runner, "list_saved_accounts", lambda *_: ["offline_account"])
    monkeypatch.setattr(runner, "ObservedSigner", construct)
    with pytest.raises(FixtureStop):
        asyncio.run(runner.run_task())
    assert captured["account"] == "offline_account"
    assert captured["workdir"] == captured["session_dir"] == tmp_path / "data"
    assert not list((tmp_path / "data").glob("*.session"))


def test_compose_runs_one_container_with_all_persistent_data():
    yaml = pytest.importorskip("yaml")
    compose = yaml.safe_load((ROOT / "docker/compose.proxy.yml").read_text())
    services = compose["services"]
    assert set(services) == {"tg-signer"}
    service = services["tg-signer"]
    assert service["container_name"] == "tg-signer"
    assert service["image"] == "tg-signer-allinone:latest"
    assert service["build"]["dockerfile"] == "docker/Container.Dockerfile"
    assert service["init"] is True
    assert service["restart"] == "unless-stopped"
    assert service["stop_grace_period"] == "120s"
    assert set(service["volumes"]) == {
        "signer-data:/data",
        "signer-logs:/app/logs",
        "mihomo-data:/root/.config/mihomo",
    }
    assert service["ports"] == [
        "${TG_SIGNER_BIND_HOST:-127.0.0.1}:${TG_SIGNER_WEB_PORT:-8080}:8080"
    ]
    assert service["extra_hosts"] == ["mihomo:127.0.0.1"]
    assert service["healthcheck"]["test"] == [
        "CMD",
        "python",
        "/app/docker/run_container.py",
        "--healthcheck",
    ]
    assert (
        ":?Set TG_SIGNER_GUI_AUTHCODE"
        in service["environment"]["TG_SIGNER_GUI_AUTHCODE"]
    )
    assert service["environment"]["TG_SIGNER_MIHOMO_API"] == "http://127.0.0.1:9090"
    assert service["environment"]["TG_SIGNER_SOCKS_HOST"] == "127.0.0.1"
    assert {"signer-data", "mihomo-data", "signer-logs"} == set(compose["volumes"])


def test_image_contains_runtime_and_excludes_private_build_data():
    dockerfile = (ROOT / "docker/Container.Dockerfile").read_text()
    assert "COPY runtime-config ./runtime-config" in dockerfile
    assert "COPY docker/init_data.py docker/run_container.py ./docker/" in dockerfile
    assert "COPY --from=proxy /mihomo /usr/local/bin/mihomo" in dockerfile
    assert 'CMD ["python", "/app/docker/run_container.py"]' in dockerfile
    assert "TG_SIGNER_WORKDIR=/data" in dockerfile
    assert "TG_SIGNER_LOG_DIR=/app/logs" in dockerfile
    ignored = set((ROOT / ".dockerignore").read_text().splitlines())
    assert {"**/*.session*", "**/.env", ".runtime", "preview-data", "logs"} <= ignored


def test_compose_project_rename_keeps_existing_volumes():
    yaml = pytest.importorskip("yaml")
    compose = yaml.safe_load((ROOT / "docker/compose.proxy.yml").read_text())
    assert compose["name"] == "tg-signer"
    assert compose["volumes"] == {
        "signer-data": {
            "name": "${TG_SIGNER_DATA_VOLUME:-docker_signer-data}",
            "external": True,
        },
        "mihomo-data": {
            "name": "${TG_SIGNER_MIHOMO_VOLUME:-docker_mihomo-data}",
            "external": True,
        },
        "signer-logs": {
            "name": "${TG_SIGNER_LOGS_VOLUME:-docker_signer-logs}",
            "external": True,
        },
    }


@pytest.mark.parametrize(
    ("action", "expected", "exit_code"),
    [
        ("start", "up -d --build", 0),
        ("hourly", "up -d --build", 0),
        ("update", "up -d --build", 0),
        ("stop", "stop tg-signer", 0),
        ("status", "ps -a", 0),
        ("logs", "logs --tail=100 -f tg-signer", 0),
        ("stop-hourly", "compose version", 2),
    ],
)
def test_deploy_commands_preserve_data(tmp_path, action, expected, exit_code):
    shell = os.environ.get("TG_TEST_SH") or shutil.which("sh")
    if not shell:
        pytest.skip("A POSIX shell is required to exercise the deploy wrapper")
    deployment = tmp_path / "deployment/docker"
    deployment.mkdir(parents=True)
    shutil.copyfile(ROOT / "docker/deploy.sh", deployment / "deploy.sh")
    calls = tmp_path / "calls.txt"
    executable_dir = tmp_path / "bin"
    executable_dir.mkdir()
    fake_docker = executable_dir / "docker"
    fake_docker.write_text(
        '#!/bin/sh\nprintf "%s\\n" "$*" >> "$DOCKER_TEST_CALLS"\nexit 0\n',
        encoding="utf-8",
    )
    fake_docker.chmod(0o755)
    fake_od = executable_dir / "od"
    fake_od.write_text(
        '#!/bin/sh\nprintf "%s\\n" "' + "01 " * 24 + '"\n',
        encoding="utf-8",
    )
    fake_od.chmod(0o755)
    environment = {
        **os.environ,
        "PATH": os.pathsep.join(
            [str(executable_dir), str(Path(shell).parent), os.environ["PATH"]]
        ),
        "DOCKER_TEST_CALLS": calls.as_posix(),
    }
    for _ in range(2):
        result = subprocess.run(
            [shell, (deployment / "deploy.sh").as_posix(), action],
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == exit_code, result.stderr
        if action == "stop-hourly":
            assert "Pause check-in tasks in the web panel" in result.stderr
        env_bytes = (deployment / ".env").read_bytes()
        if _ == 0:
            first_env = env_bytes
        assert env_bytes == first_env
        command = calls.read_text().splitlines()[-1]
        assert command.endswith(expected)
        assert "--profile" not in command
    assert "TG_SIGNER_GUI_AUTHCODE=" + "01" * 24 in first_env.decode()
    assert " down" not in calls.read_text()
