# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
"""Run the panel, scheduler, and proxy together with orderly shutdown."""

import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

SOURCE_ROOT = Path(__file__).resolve().parents[1]
STATE_FILE = Path("/tmp/tg-signer-services.json")


def controller_port(workdir: Path) -> int:
    settings = json.loads((workdir / "proxy.json").read_text(encoding="utf-8"))
    return urlsplit(settings["controller_url"]).port or 9090


def wait_for_proxy(child, port: int, stopping: threading.Event) -> bool:
    deadline = time.monotonic() + 45
    while not stopping.is_set():
        if child.poll() is not None:
            raise RuntimeError("Proxy exited before becoming ready")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                return True
        except OSError:
            if time.monotonic() >= deadline:
                raise RuntimeError("Proxy did not become ready within 45 seconds")
            stopping.wait(0.2)
    return False


def stop_services(children: dict, workdir: Path) -> bool:
    task_count = len(list((workdir / "signs").glob("*/config.json")))
    clean = True
    for name, child in reversed(list(children.items())):
        timeout = max(60, 20 + 15 * task_count) if name == "scheduler" else 20
        if child.poll() is None:
            print(f"Stopping {name}", flush=True)
            try:
                child.terminate()
                child.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                clean = False
                print(f"{name} did not stop within {timeout} seconds", flush=True)
                child.kill()
                child.wait(timeout=5)
            except ProcessLookupError:
                pass
        # Each service owns a process group. After its parent has finished the
        # normal shutdown, remove descendants left by an abnormal parent exit.
        if os.name == "posix":
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    return clean


def healthcheck() -> int:
    try:
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if set(state["children"]) != {"proxy", "webui", "scheduler"}:
            return 1
        for pid in [state["manager"], *state["children"].values()]:
            os.kill(pid, 0)
        with socket.create_connection(
            ("127.0.0.1", state["controller_port"]), timeout=2
        ):
            pass
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open("http://127.0.0.1:8080/", timeout=5) as response:
            return 0 if response.status == 200 else 1
    except (OSError, ValueError, KeyError, TypeError):
        return 1


def run() -> int:
    workdir = Path(os.environ.get("TG_SIGNER_WORKDIR", "/data"))
    stopping = threading.Event()
    children = {}
    previous_handlers = {}
    exit_code = 0

    def request_stop(_signum, _frame):
        stopping.set()

    for signum in (signal.SIGTERM, signal.SIGINT):
        previous_handlers[signum] = signal.signal(signum, request_stop)
    STATE_FILE.unlink(missing_ok=True)
    try:
        subprocess.run(
            [sys.executable, str(SOURCE_ROOT / "docker/init_data.py")],
            cwd=SOURCE_ROOT,
            check=True,
        )
        port = controller_port(workdir)
        commands = {
            "proxy": [
                "/usr/local/bin/mihomo",
                "-d",
                "/root/.config/mihomo",
                "-f",
                str(workdir / "mihomo/config.yaml"),
            ],
            "webui": [
                "tg-signer",
                "--workdir",
                str(workdir),
                "webgui",
                "--host",
                "0.0.0.0",
                "--port",
                "8080",
            ],
            "scheduler": [
                sys.executable,
                os.environ.get(
                    "TG_SIGNER_RUNNER",
                    str(SOURCE_ROOT / "runtime-config/run_hourly.py"),
                ),
            ],
        }
        for name, command in commands.items():
            if stopping.is_set():
                break
            children[name] = subprocess.Popen(
                command, cwd=SOURCE_ROOT, start_new_session=True
            )
            print(f"Started {name}", flush=True)
            if name == "proxy" and not wait_for_proxy(children[name], port, stopping):
                break
        if not stopping.is_set():
            temporary = STATE_FILE.with_suffix(".tmp")
            temporary.write_text(
                json.dumps(
                    {
                        "manager": os.getpid(),
                        "children": {
                            name: child.pid for name, child in children.items()
                        },
                        "controller_port": port,
                    }
                ),
                encoding="utf-8",
            )
            temporary.chmod(0o600)
            temporary.replace(STATE_FILE)
        while not stopping.wait(0.5):
            for name, child in children.items():
                status = child.poll()
                if status is not None:
                    raise RuntimeError(
                        f"{name} exited unexpectedly with status {status}"
                    )
    except (
        OSError,
        ValueError,
        KeyError,
        subprocess.SubprocessError,
        RuntimeError,
    ) as exc:
        print(f"Container service failure: {exc}", file=sys.stderr, flush=True)
        exit_code = 1
    finally:
        STATE_FILE.unlink(missing_ok=True)
        if not stop_services(children, workdir):
            exit_code = 1
        for signum, handler in previous_handlers.items():
            signal.signal(signum, handler)
    return exit_code


if __name__ == "__main__":
    if sys.argv[1:] == ["--healthcheck"]:
        raise SystemExit(healthcheck())
    if sys.argv[1:]:
        raise SystemExit("Usage: run_container.py [--healthcheck]")
    raise SystemExit(run())
