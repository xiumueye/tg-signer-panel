# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
"""Persist task-scoped account, schedule and runtime control settings."""

import errno
import json
import os
import re
import sqlite3
import tempfile
import uuid
from contextlib import closing, contextmanager
from pathlib import Path

DEFAULT_INTERVAL_SETTINGS = {
    "interval_seconds": 3600,
    "delay_seconds_min": 60,
    "delay_seconds_max": 120,
}
DEFAULT_ACCOUNT_SETTINGS = {
    "mode": "selected",
    "accounts": ["my_account"],
}
DEFAULT_TASK = "chatuserfl_hourly"
ACTIVE_PHASES = {
    "waiting_account",
    "connecting",
    "running",
    "clicking",
    "callback_acknowledged",
}


def validate_task_name(task_name: str) -> str:
    if (
        not isinstance(task_name, str)
        or not task_name
        or task_name in {".", ".."}
        or "\x00" in task_name
        or any(separator in task_name for separator in ("/", "\\"))
    ):
        raise ValueError("Expected a task name without directory separators")
    return task_name


@contextmanager
def _exclusive_lock(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt

                lock.seek(0)
                if not lock.read(1):
                    lock.write(b"0")
                    lock.flush()
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                raise
            yield False
        else:
            yield True


def runner_lock_path(workdir: Path | str, task_name: str = DEFAULT_TASK) -> Path:
    validate_task_name(task_name)
    if task_name == DEFAULT_TASK:
        return Path(workdir) / "hourly-task.lock"
    return Path(workdir) / "signs" / task_name / "runner.lock"


@contextmanager
def hourly_runner_lock(workdir: Path | str, task_name: str = DEFAULT_TASK):
    with _exclusive_lock(runner_lock_path(workdir, task_name)) as acquired:
        yield acquired


def hourly_runner_active(workdir: Path | str, task_name: str = DEFAULT_TASK) -> bool:
    path = runner_lock_path(workdir, task_name)
    if not path.exists():
        return False
    with hourly_runner_lock(workdir, task_name) as acquired:
        return not acquired


def scheduler_lock_path(workdir: Path | str) -> Path:
    return Path(workdir) / "scheduler.lock"


@contextmanager
def scheduler_lock(workdir: Path | str):
    with _exclusive_lock(scheduler_lock_path(workdir)) as acquired:
        yield acquired


def scheduler_active(workdir: Path | str) -> bool:
    path = scheduler_lock_path(workdir)
    if not path.exists():
        return False
    with scheduler_lock(workdir) as acquired:
        return not acquired


@contextmanager
def account_runner_lock(workdir: Path | str, account: str):
    validate_account_settings({"mode": "selected", "accounts": [account]})
    path = Path(workdir) / "account-locks" / f"{account}.lock"
    with _exclusive_lock(path) as acquired:
        yield acquired


def validate_interval_settings(values: dict) -> dict[str, int]:
    if not isinstance(values, dict):
        raise ValueError("Interval settings must be an object")
    settings = {
        key: values.get(key, default)
        for key, default in DEFAULT_INTERVAL_SETTINGS.items()
    }
    if any(type(value) is not int for value in settings.values()):
        raise ValueError("Interval settings must use whole seconds")
    if settings["interval_seconds"] < 60:
        raise ValueError("The check-in interval must be at least 60 seconds")
    if settings["delay_seconds_min"] < 0:
        raise ValueError("The additional delay cannot be negative")
    if settings["delay_seconds_max"] < settings["delay_seconds_min"]:
        raise ValueError("The maximum delay must not be below the minimum delay")
    return settings


def runtime_settings_path(workdir: Path | str, task_name: str) -> Path:
    validate_task_name(task_name)
    return Path(workdir) / "signs" / task_name / "runtime.json"


def account_settings_path(workdir: Path | str, task_name: str) -> Path:
    validate_task_name(task_name)
    return Path(workdir) / "signs" / task_name / "accounts.json"


def task_status_path(workdir: Path | str, task_name: str = DEFAULT_TASK) -> Path:
    validate_task_name(task_name)
    if task_name == DEFAULT_TASK:
        return Path(workdir) / "hourly-task-status.json"
    return Path(workdir) / "signs" / task_name / "status.json"


def run_request_path(workdir: Path | str, task_name: str = DEFAULT_TASK) -> Path:
    validate_task_name(task_name)
    if task_name == DEFAULT_TASK:
        return Path(workdir) / "hourly-task-run-now.json"
    return Path(workdir) / "signs" / task_name / "run-now.json"


def list_saved_accounts(workdir: Path | str) -> list[str]:
    """Read only session identity, excluding incomplete logins and bot sessions."""
    names = []
    for path in sorted(Path(workdir).glob("*.session")):
        if not path.is_file() or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", path.stem):
            continue
        try:
            with closing(
                sqlite3.connect(
                    path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.2
                )
            ) as connection:
                row = connection.execute(
                    "SELECT user_id, is_bot FROM sessions LIMIT 1"
                ).fetchone()
            if row and row[0] and not row[1]:
                names.append(path.stem)
        except sqlite3.Error:
            continue
    return names


def validate_account_settings(values: dict) -> dict:
    if not isinstance(values, dict):
        raise ValueError("Account settings must be an object")
    mode = values.get("mode", DEFAULT_ACCOUNT_SETTINGS["mode"])
    if not isinstance(mode, str) or mode not in {"selected", "all"}:
        raise ValueError("Account mode must be selected or all")
    accounts = values.get("accounts", DEFAULT_ACCOUNT_SETTINGS["accounts"])
    if not isinstance(accounts, list):
        raise ValueError("Accounts must be a list")
    clean = []
    for account in accounts:
        if not isinstance(account, str) or not account.strip():
            raise ValueError("Account names must be non-empty strings")
        account = account.strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", account):
            raise ValueError(
                "Account names may contain letters, numbers, underscores and hyphens"
            )
        if account not in clean:
            clean.append(account)
    if mode == "selected" and not clean:
        raise ValueError("Select at least one Telegram account")
    return {"mode": mode, "accounts": clean}


def default_account_settings() -> dict:
    return validate_account_settings(
        {
            "mode": "selected",
            "accounts": [os.environ.get("TG_ACCOUNT", "my_account")],
        }
    )


def load_account_settings(workdir: Path | str, task_name: str = DEFAULT_TASK) -> dict:
    path = account_settings_path(workdir, task_name)
    if not path.exists():
        return default_account_settings()
    return validate_account_settings(json.loads(path.read_text(encoding="utf-8")))


def save_account_settings(workdir: Path | str, task_name: str, values: dict) -> dict:
    settings = validate_account_settings(values)
    path = account_settings_path(workdir, task_name)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False
        ) as handle:
            temporary = Path(handle.name)
            json.dump(settings, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return settings


def task_control_path(workdir: Path | str, task_name: str = DEFAULT_TASK) -> Path:
    return runtime_settings_path(workdir, task_name).with_name("control.json")


def task_paused(workdir: Path | str, task_name: str = DEFAULT_TASK) -> bool:
    path = task_control_path(workdir, task_name)
    if not path.exists():
        return False
    settings = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(settings, dict) or type(settings.get("paused")) is not bool:
        raise ValueError("Task pause settings must contain a boolean paused field")
    return settings["paused"]


def set_task_paused(
    workdir: Path | str, paused: bool, task_name: str = DEFAULT_TASK
) -> dict[str, bool]:
    if type(paused) is not bool:
        raise ValueError("Task pause state must be a boolean")
    settings = {"paused": paused}
    path = task_control_path(workdir, task_name)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False
        ) as handle:
            temporary = Path(handle.name)
            json.dump(settings, handle)
            handle.write("\n")
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    if paused:
        claim_run_request(workdir, task_name)
    return settings


def request_run_now(
    workdir: Path | str, task_name: str = DEFAULT_TASK
) -> dict[str, str]:
    if task_paused(workdir, task_name):
        raise ValueError("任务已暂停，请先恢复。")
    request = {
        "request_id": uuid.uuid4().hex,
        "task": task_name,
    }
    path = run_request_path(workdir, task_name)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False
        ) as handle:
            temporary = Path(handle.name)
            json.dump(request, handle)
            handle.write("\n")
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return request


def claim_run_request(
    workdir: Path | str, task_name: str = DEFAULT_TASK
) -> dict[str, str] | None:
    path = run_request_path(workdir, task_name)
    claimed = path.with_name(f"{path.name}.{uuid.uuid4().hex}.claimed")
    try:
        os.replace(path, claimed)
    except FileNotFoundError:
        return None
    try:
        value = json.loads(claimed.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else None
    except (OSError, ValueError):
        return None
    finally:
        claimed.unlink(missing_ok=True)


def load_interval_settings(
    workdir: Path | str, task_name: str = DEFAULT_TASK
) -> dict[str, int]:
    path = runtime_settings_path(workdir, task_name)
    if not path.exists():
        return dict(DEFAULT_INTERVAL_SETTINGS)
    return validate_interval_settings(json.loads(path.read_text(encoding="utf-8")))


def load_optional_interval_settings(
    workdir: Path | str, task_name: str = DEFAULT_TASK
) -> dict[str, int] | None:
    path = runtime_settings_path(workdir, task_name)
    if not path.exists():
        return None
    return validate_interval_settings(json.loads(path.read_text(encoding="utf-8")))


def save_interval_settings(
    workdir: Path | str, task_name: str, values: dict
) -> dict[str, int]:
    settings = validate_interval_settings(values)
    path = runtime_settings_path(workdir, task_name)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False
        ) as handle:
            temporary = Path(handle.name)
            json.dump(settings, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return settings


def delete_interval_settings(
    workdir: Path | str, task_name: str = DEFAULT_TASK
) -> bool:
    path = runtime_settings_path(workdir, task_name)
    existed = path.exists()
    path.unlink(missing_ok=True)
    return existed


def delete_task_state(workdir: Path | str, task_name: str = DEFAULT_TASK) -> None:
    validate_task_name(task_name)
    paths = [
        runtime_settings_path(workdir, task_name),
        account_settings_path(workdir, task_name),
        task_control_path(workdir, task_name),
        task_status_path(workdir, task_name),
        run_request_path(workdir, task_name),
    ]
    if not hourly_runner_active(workdir, task_name):
        paths.append(runner_lock_path(workdir, task_name))
    for path in paths:
        path.unlink(missing_ok=True)
    task_dir = Path(workdir) / "signs" / task_name
    try:
        task_dir.rmdir()
    except OSError:
        pass


def load_runtime_status(workdir: Path | str, task_name: str = DEFAULT_TASK) -> dict:
    path = task_status_path(workdir, task_name)
    status = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    status = (
        status if isinstance(status, dict) and status.get("task") == task_name else {}
    )
    paused = task_paused(workdir, task_name)
    if not status and not paused:
        return {}
    status = dict(status, task=task_name, paused=paused)
    if paused:
        status["phase"] = (
            "pausing"
            if status.get("phase") in ACTIVE_PHASES
            and hourly_runner_active(workdir, task_name)
            else "paused"
        )
    elif status.get("phase") == "paused":
        status["phase"] = "waiting"
    return status
