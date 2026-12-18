# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
"""Exercise manual runs without real sessions or Telegram requests."""

import asyncio
import copy
import importlib
import importlib.util
import json
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from tg_signer import runtime_schedule as schedule

ANCHOR = datetime(2026, 12, 9, 10, tzinfo=timezone(timedelta(hours=8)))
ROOT = Path(__file__).parents[1]


@pytest.fixture
def runner(tmp_path, monkeypatch):
    monkeypatch.setenv("TG_SIGNER_WORKDIR", str(tmp_path))
    spec = importlib.util.spec_from_file_location(
        "hourly_control_test", ROOT / "runtime-config/run_hourly.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "get_now", lambda: ANCHOR)
    monkeypatch.setattr(module.random, "randint", lambda *_: 90)
    monkeypatch.setattr(module, "list_saved_accounts", lambda *_: [module.ACCOUNT])
    return module


def test_requests_coalesce_and_are_claimed_once(tmp_path):
    schedule.request_run_now(tmp_path)
    latest = schedule.request_run_now(tmp_path)
    assert schedule.claim_run_request(tmp_path) == latest
    assert schedule.claim_run_request(tmp_path) is None
    assert not list(tmp_path.glob("*.tmp"))
    assert not list(tmp_path.glob("*.claimed"))


def test_lock_detects_active_runner_and_releases_after_exception(tmp_path):
    assert not schedule.hourly_runner_active(tmp_path)
    with pytest.raises(RuntimeError), schedule.hourly_runner_lock(tmp_path) as acquired:
        assert acquired
        assert schedule.hourly_runner_active(tmp_path)
        with schedule.hourly_runner_lock(tmp_path) as other_acquired:
            assert not other_acquired
        raise RuntimeError("fixture stop")
    assert not schedule.hourly_runner_active(tmp_path)


@pytest.mark.asyncio
async def test_manual_request_preserves_waiting_success_and_its_schedule(runner):
    runner.update_state(last_callback_at=ANCHOR.isoformat())
    schedule.request_run_now(runner.WORKDIR)
    assert await runner.wait_until_due() == []
    state = runner.load_state()
    assert state["manual_run_request_id"]
    assert state["next_run_at"] == (ANCHOR + timedelta(seconds=3690)).isoformat()
    assert schedule.claim_run_request(runner.WORKDIR) is None
    completion = ANCHOR + timedelta(minutes=15)
    state.update(completed_at=completion.isoformat())
    assert runner.get_next_run(state, completion) == completion + timedelta(
        seconds=3690
    )


@pytest.mark.asyncio
async def test_account_history_is_bounded_and_failed_retry_preserves_last_success(
    runner,
):
    runner.update_state(
        schema_version=2,
        accounts={
            runner.ACCOUNT: {
                "history": [
                    {"outcome": "success", "completed_at": ANCHOR.isoformat()}
                    for _ in range(100)
                ],
                "last_success_at": ANCHOR.isoformat(),
            }
        },
    )
    runner.list_saved_accounts = lambda *_: []
    await runner.run_account(runner.ACCOUNT)
    saved = runner.account_state(runner.ACCOUNT)
    assert len(saved["history"]) == 100
    assert saved["history"][-1]["outcome"] == "failed"
    assert saved["last_success_at"] == ANCHOR.isoformat()
    assert saved["last_result"]["next_run_at"] == saved["next_run_at"]


@pytest.mark.asyncio
async def test_legacy_latest_result_is_retained_when_next_attempt_starts(runner):
    runner.update_state(
        schema_version=2,
        accounts={
            runner.ACCOUNT: {
                "completed_at": ANCHOR.isoformat(),
                "bot_reports_success": True,
                "bot_reply": "previous success",
                "last_attempt_at": ANCHOR.isoformat(),
                "next_run_at": (ANCHOR + timedelta(seconds=3690)).isoformat(),
            }
        },
    )
    runner.list_saved_accounts = lambda *_: []
    await runner.run_account(runner.ACCOUNT)
    saved = runner.account_state(runner.ACCOUNT)
    assert len(saved["history"]) == 2
    assert saved["history"][0]["bot_reply"] == "previous success"
    assert saved["history"][0]["outcome"] == "success"
    assert saved["history"][1]["outcome"] == "failed"
    assert saved["last_success_at"] == ANCHOR.isoformat()


def test_saved_random_delay_stays_stable_and_interval_changes_recalculate(runner):
    state = {"completed_at": ANCHOR.isoformat()}
    due = runner.get_next_run(state, ANCHOR)
    state["next_run_at"] = due.isoformat()
    assert runner.get_next_run(state, ANCHOR + timedelta(seconds=5)) == due
    settings = {
        "interval_seconds": 7200,
        "delay_seconds_min": 60,
        "delay_seconds_max": 120,
    }
    assert runner.get_next_run(state, ANCHOR, settings) == ANCHOR + timedelta(
        seconds=7290
    )


@pytest.mark.asyncio
async def test_waiter_reloads_interval_without_losing_failure(runner, monkeypatch):
    runner.update_state(completed_at=ANCHOR.isoformat(), last_error="fixture offline")
    times = [ANCHOR]
    sleeps = []
    monkeypatch.setattr(runner, "get_now", lambda: times[0])

    async def sleep(seconds):
        sleeps.append(seconds)
        schedule.save_interval_settings(
            runner.WORKDIR,
            runner.TASK,
            {"interval_seconds": 60, "delay_seconds_min": 0, "delay_seconds_max": 0},
        )
        times[0] = ANCHOR + timedelta(seconds=60)

    monkeypatch.setattr(runner.random, "randint", lambda lower, upper: lower)
    monkeypatch.setattr(runner.asyncio, "sleep", sleep)
    await runner.wait_until_due()
    assert sleeps == [5]
    state = runner.load_state()
    assert state["phase"] == "failed"
    assert state["next_run_at"] == times[0].isoformat()
    assert state["last_error"] == "fixture offline"


class FixtureStop(BaseException):
    pass


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["success", "offline", "timeout", "unauthorized"])
async def test_cycle_reconnects_cleans_up_and_schedules_even_after_failure(
    runner, monkeypatch, outcome
):
    clock = [ANCHOR]
    starts = []
    app = SimpleNamespace(
        is_connected=False,
        storage=SimpleNamespace(close=AsyncMock()),
        get_me=AsyncMock(return_value=SimpleNamespace(id=1)),
    )

    async def connect():
        starts.append(clock[0])
        if outcome == "offline":
            raise ConnectionError("fixture offline")
        app.is_connected = True
        return outcome != "unauthorized"

    async def disconnect():
        app.is_connected = False

    app.connect = AsyncMock(side_effect=connect)
    app.disconnect = AsyncMock(side_effect=disconnect)
    signer = SimpleNamespace(
        _account=runner.ACCOUNT,
        app=app,
        config=SimpleNamespace(chats=[SimpleNamespace(chat_id="@fixture_bot")]),
        load_config=Mock(),
        load_sign_record=Mock(return_value={}),
        persist_sign_record=Mock(),
    )

    async def sign(_chat):
        assert app.is_connected
        schedule.request_run_now(runner.WORKDIR)
        if outcome == "timeout":
            await asyncio.Event().wait()
        clock[0] += timedelta(seconds=4)
        runner.update_account_state(
            runner.ACCOUNT,
            callback_acknowledged=True,
            last_callback_at=clock[0].isoformat(),
        )

    signer.sign_a_chat = AsyncMock(side_effect=sign)
    monkeypatch.setattr(runner, "ObservedSigner", lambda **_: signer)
    monkeypatch.setattr(runner, "get_proxy", lambda **_: None)
    monkeypatch.setattr(runner, "get_now", lambda: clock[0])
    monkeypatch.setattr(runner, "RUN_TIMEOUT_SECONDS", 0.02)

    async def sleep(_seconds):
        state = runner.load_state()
        assert state["next_run_at"]
        assert state["completed_at"]
        assert not schedule.run_request_path(runner.WORKDIR).exists()
        assert app.is_connected is False
        assert state["phase"] == ("waiting" if outcome == "success" else "failed")
        if len(starts) >= 2:
            raise FixtureStop
        clock[0] = datetime.fromisoformat(state["next_run_at"])

    monkeypatch.setattr(runner.asyncio, "sleep", sleep)
    with pytest.raises(FixtureStop):
        await runner.run_task()
    assert len(starts) == 2
    assert starts[1] - starts[0] == timedelta(
        seconds=3694 if outcome == "success" else 3690
    )
    assert app.storage.close.await_count >= 2
    assert signer.persist_sign_record.call_count == (2 if outcome == "success" else 0)


@pytest.mark.asyncio
async def test_run_button_dispatch_and_duplicate_prevention(tmp_path, monkeypatch):
    monkeypatch.setenv("TG_SIGNER_WORKDIR", str(tmp_path))
    dashboard = importlib.import_module("tg_signer.webui.app")
    monkeypatch.setattr(dashboard.state, "workdir", tmp_path)
    payload = copy.deepcopy(dashboard.SIGNER_TEMPLATE)
    dashboard.save_config("signer", dashboard.HOURLY_TASK, payload, workdir=tmp_path)
    dashboard.save_config("signer", "unrelated", payload, workdir=tmp_path)
    block = object.__new__(dashboard.TaskListBlock)
    block.refresh = Mock()
    launch, notify = AsyncMock(), Mock()
    monkeypatch.setattr(dashboard, "launch_hourly_runner", launch)
    monkeypatch.setattr(dashboard.ui, "notify", notify)
    monkeypatch.setattr(
        dashboard, "load_runtime_status", lambda *_: {"phase": "running"}
    )
    await block.run_task("unrelated")
    launch.assert_awaited_once_with(tmp_path)
    assert schedule.claim_run_request(tmp_path, "unrelated")
    launch.reset_mock()
    await block.run_task(dashboard.HOURLY_TASK)
    launch.assert_awaited_once_with(tmp_path)
    assert schedule.claim_run_request(tmp_path)
    launch.reset_mock()
    with schedule.hourly_runner_lock(tmp_path):
        await block.run_task(dashboard.HOURLY_TASK)
        launch.assert_not_awaited()
        assert schedule.claim_run_request(tmp_path) is None
        monkeypatch.setattr(
            dashboard, "load_runtime_status", lambda *_: {"phase": "waiting"}
        )
        await block.run_task(dashboard.HOURLY_TASK)
        first = schedule.run_request_path(tmp_path).read_bytes()
        await block.run_task(dashboard.HOURLY_TASK)
        assert schedule.run_request_path(tmp_path).read_bytes() == first
        launch.assert_not_awaited()


@pytest.mark.asyncio
async def test_launcher_uses_configured_docker_path_and_does_not_requeue(
    tmp_path, monkeypatch
):
    dashboard = importlib.import_module("tg_signer.webui.app")
    executable = tmp_path / "run_hourly.py"
    executable.write_text("# fixture", encoding="utf-8")
    monkeypatch.setenv("TG_SIGNER_RUNNER", str(executable))
    spawn = AsyncMock(return_value=SimpleNamespace(returncode=None))
    monkeypatch.setattr(dashboard.asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setattr(dashboard.asyncio, "sleep", AsyncMock())
    await dashboard.launch_hourly_runner(tmp_path)
    assert spawn.call_args.args == (dashboard.sys.executable, str(executable))
    assert spawn.call_args.kwargs["env"]["TG_SIGNER_WORKDIR"] == str(tmp_path.resolve())
    assert "--run-now" not in spawn.call_args.args


def test_cli_request_is_written_even_if_another_runner_holds_lock(runner, monkeypatch):
    monkeypatch.setattr(runner.sys, "argv", ["run_hourly.py", "--run-now"])
    monkeypatch.setattr(runner, "configure_logger", Mock())
    with schedule.hourly_runner_lock(runner.WORKDIR):
        runner.main()
        assert schedule.claim_run_request(runner.WORKDIR)


def test_task_scoped_requests_and_locks_do_not_interfere(runner):
    request = schedule.request_run_now(runner.WORKDIR, "ordinary")
    assert request["task"] == "ordinary"
    assert schedule.claim_run_request(runner.WORKDIR) is None
    assert schedule.claim_run_request(runner.WORKDIR, "ordinary") == request
    with schedule.hourly_runner_lock(runner.WORKDIR, "ordinary") as acquired:
        assert acquired
        assert schedule.hourly_runner_active(runner.WORKDIR, "ordinary")
        assert not schedule.hourly_runner_active(runner.WORKDIR)


def test_cron_schedule_runs_at_configured_time_with_jitter(runner, monkeypatch):
    task_dir = runner.WORKDIR / "signs" / "ordinary"
    task_dir.mkdir(parents=True)
    (task_dir / "config.json").write_text(
        json.dumps(
            {
                "chats": [
                    {
                        "chat_id": "@fixture_bot",
                        "actions": [{"action": 1, "text": "/checkin"}],
                    }
                ],
                "sign_at": "0 6 * * *",
                "random_seconds": 120,
            }
        ),
        encoding="utf-8",
    )
    runner.configure_task("ordinary")
    monkeypatch.setattr(runner.random, "randint", lambda *_: 90)
    schedule_data = runner.load_schedule()
    assert schedule_data["mode"] == "cron"
    assert schedule_data["sign_at"] == "0 6 * * *"
    state = {"completed_at": ANCHOR.isoformat()}
    due = runner.get_next_run_for_schedule(state, ANCHOR, schedule_data)
    assert due == datetime(2026, 12, 10, 6, 1, 30, tzinfo=ANCHOR.tzinfo)
    state["next_run_at"] = due.isoformat()
    state["schedule_signature"] = schedule_data["signature"]
    assert (
        runner.get_next_run_for_schedule(
            state, ANCHOR + timedelta(minutes=1), schedule_data
        )
        == due
    )
    fresh = runner.get_next_run_for_schedule({}, ANCHOR, schedule_data)
    assert fresh == datetime(2026, 12, 10, 6, 1, 30, tzinfo=ANCHOR.tzinfo)


def test_fresh_cron_keeps_due_time_after_restart_and_replans_changed_rule(runner):
    rule = {
        "mode": "cron",
        "sign_at": "0 6 * * *",
        "random_seconds": 120,
        "signature": "cron:0 6 * * *:120",
    }
    due = runner.get_next_run_for_schedule({}, ANCHOR, rule)
    saved = {
        "next_run_at": due.isoformat(),
        "schedule_signature": rule["signature"],
    }
    assert runner.get_next_run_for_schedule(saved, due, rule) == due
    assert (
        runner.get_next_run_for_schedule(saved, due + timedelta(hours=1), rule) == due
    )
    changed = dict(rule, sign_at="0 8 * * *", signature="cron:0 8 * * *:120")
    saved["completed_at"] = (ANCHOR - timedelta(days=1)).isoformat()
    assert runner.get_next_run_for_schedule(saved, ANCHOR, changed) == datetime(
        2026, 12, 10, 8, 1, 30, tzinfo=ANCHOR.tzinfo
    )


@pytest.mark.asyncio
async def test_fresh_cron_waits_until_configured_time_and_manual_request_can_run(
    runner, monkeypatch
):
    rule = {
        "mode": "cron",
        "mode_key": "sign_at",
        "sign_at": "0 6 * * *",
        "random_seconds": 120,
        "signature": "cron:0 6 * * *:120",
        "label": "cron fixture",
    }
    monkeypatch.setattr(runner, "load_schedule", lambda: rule)
    clock = [ANCHOR]
    monkeypatch.setattr(runner, "get_now", lambda: clock[0])
    sleeps = []

    async def sleep(_seconds):
        sleeps.append(clock[0])
        assert len(sleeps) == 1
        saved = runner.account_state(runner.ACCOUNT)
        assert saved["schedule_signature"] == rule["signature"]
        clock[0] = datetime.fromisoformat(saved["next_run_at"])

    monkeypatch.setattr(runner.asyncio, "sleep", sleep)
    assert await runner.wait_until_due() == [runner.ACCOUNT]
    assert sleeps == [ANCHOR]
    clock[0] = ANCHOR
    schedule.request_run_now(runner.WORKDIR)
    assert await runner.wait_until_due() == [runner.ACCOUNT]
    assert runner.load_state()["manual_run_accounts"] == [runner.ACCOUNT]


def test_account_lock_is_shared_by_tasks_and_separate_for_each_account(tmp_path):
    with schedule.account_runner_lock(tmp_path, "shared") as acquired:
        assert acquired
        with schedule.account_runner_lock(tmp_path, "shared") as duplicate:
            assert not duplicate
        with schedule.account_runner_lock(tmp_path, "second") as independent:
            assert independent
    with schedule.account_runner_lock(tmp_path, "shared") as released:
        assert released


@pytest.mark.asyncio
async def test_cron_completion_keeps_its_randomized_next_run(runner, monkeypatch):
    rule = {
        "mode": "cron",
        "sign_at": "0 6 * * *",
        "random_seconds": 120,
        "signature": "cron:0 6 * * *:120",
    }
    monkeypatch.setattr(runner, "load_schedule", lambda: rule)
    monkeypatch.setattr(runner, "list_saved_accounts", lambda *_: [])
    await runner._run_account(runner.ACCOUNT)
    saved = runner.account_state(runner.ACCOUNT)
    assert saved["schedule_signature"] == rule["signature"]
    monkeypatch.setattr(runner.random, "randint", lambda *_: 10)
    assert (
        runner.get_next_run_for_schedule(saved, ANCHOR, rule).isoformat()
        == (saved["last_result"]["next_run_at"])
    )


@pytest.mark.asyncio
async def test_account_wait_stops_when_task_paused(runner, monkeypatch):
    execute = AsyncMock()
    monkeypatch.setattr(runner, "_run_account", execute)

    async def pause(_seconds):
        assert runner.account_state(runner.ACCOUNT)["phase"] == "waiting_account"
        schedule.set_task_paused(runner.WORKDIR, True)

    monkeypatch.setattr(runner.asyncio, "sleep", pause)
    with schedule.account_runner_lock(runner.WORKDIR, runner.ACCOUNT):
        await runner.run_account(runner.ACCOUNT)
    execute.assert_not_awaited()
    assert runner.account_state(runner.ACCOUNT)["phase"] == "waiting"


@pytest.mark.asyncio
async def test_account_wait_replans_when_schedule_changes(runner, monkeypatch):
    execute = AsyncMock()
    monkeypatch.setattr(runner, "_run_account", execute)
    runner.update_state(schedule_signature=runner.load_schedule()["signature"])

    async def change_schedule(_seconds):
        schedule.save_interval_settings(
            runner.WORKDIR,
            runner.TASK,
            {"interval_seconds": 7200},
        )

    monkeypatch.setattr(runner.asyncio, "sleep", change_schedule)
    with schedule.account_runner_lock(runner.WORKDIR, runner.ACCOUNT):
        await runner.run_account(runner.ACCOUNT)
    execute.assert_not_awaited()
    assert runner.account_state(runner.ACCOUNT)["phase"] == "waiting"


@pytest.mark.asyncio
async def test_generic_send_text_task_marks_action_complete(
    runner, tmp_path, monkeypatch, telegram_server
):
    from tg_signer.config import SendTextAction
    from tg_signer.core import UserSigner

    signer = runner.ObservedSigner(
        task_name="ordinary",
        workdir=tmp_path,
        session_dir=tmp_path,
        session_string=telegram_server.session_string,
        loop=asyncio.get_running_loop(),
    )
    sender = AsyncMock(return_value=SimpleNamespace(id=1))
    monkeypatch.setattr(UserSigner, "send_message", sender)
    chat = SimpleNamespace(
        chat_id="@fixture_bot",
        actions=[SendTextAction(text="/checkin")],
        delete_after=None,
        message_thread_id=None,
        action_interval=1,
    )
    await signer.sign_a_chat(chat)
    saved = runner.account_state(signer._account)
    assert saved["action_count"] == 1
    assert not saved.get("callback_acknowledged")
    assert not saved.get("bot_reports_success")
    sender.assert_awaited_once_with(
        "@fixture_bot", "/checkin", None, message_thread_id=None
    )


def test_supervisor_discovers_and_stops_task_workers(runner, tmp_path, monkeypatch):
    for name in ("ordinary", "second"):
        task_dir = runner.WORKDIR / "signs" / name
        task_dir.mkdir(parents=True)
        (task_dir / "config.json").write_text("{}", encoding="utf-8")
    assert runner.discover_tasks(runner.WORKDIR) == ["ordinary", "second"]

    class Child:
        def __init__(self, name):
            self.name = name
            self.running = True
            self.terminated = False

        def poll(self):
            return None if self.running else 0

        def terminate(self):
            self.terminated = True

        def wait(self, timeout=None):
            self.running = False
            return 0

    children = []
    monkeypatch.setattr(runner, "configure_logger", Mock())
    monkeypatch.setattr(
        runner,
        "spawn_task_worker",
        lambda name: children.append(Child(name)) or children[-1],
    )
    monkeypatch.setattr(runner.time, "sleep", Mock())
    runner.run_supervisor(scan_limit=1)
    assert [child.name for child in children] == ["ordinary", "second"]
    assert all(child.terminated for child in children)


def test_default_entrypoint_starts_multi_task_supervisor(runner, monkeypatch):
    monkeypatch.setattr(runner.sys, "argv", ["run_hourly.py"])
    supervisor = Mock()
    monkeypatch.setattr(runner, "run_supervisor", supervisor)
    runner.main()
    supervisor.assert_called_once_with()


@pytest.mark.parametrize("task_name", ["chatuserfl_hourly", "ordinary"])
def test_late_worker_does_not_restart_deleted_task(runner, monkeypatch, task_name):
    runner.configure_task(task_name)
    config = runner.config_path()
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text("{}", encoding="utf-8")

    @contextmanager
    def lock(*_args):
        config.unlink()
        yield True

    monkeypatch.setattr(runner, "hourly_runner_lock", lock)
    monkeypatch.setattr(runner, "configure_logger", Mock())
    execute = Mock()
    monkeypatch.setattr(runner.asyncio, "run", execute)
    runner.run_worker(task_name)
    execute.assert_not_called()


@pytest.mark.asyncio
async def test_real_client_reconnects_for_two_cycles_offline(
    runner, tmp_path, monkeypatch, telegram_server
):
    from pyrogram import raw

    signer = runner.ObservedSigner(
        task_name=runner.TASK,
        workdir=tmp_path,
        session_dir=tmp_path,
        session_string=telegram_server.session_string,
        loop=asyncio.get_running_loop(),
    )
    signer.config = SimpleNamespace(chats=[SimpleNamespace(chat_id="@fixture_bot")])

    async def click(_chat):
        assert signer.app.is_connected
        runner.update_account_state(
            signer._account,
            callback_acknowledged=True,
            last_callback_at=ANCHOR.isoformat(),
        )

    monkeypatch.setattr(signer, "sign_a_chat", click)
    for _ in range(2):
        runner.update_account_state(signer._account, callback_acknowledged=False)
        await runner.run_cycle(signer)
        await signer.app.disconnect()
    assert len(telegram_server.started) == len(telegram_server.stopped) == 2
    assert not any(
        isinstance(q, raw.functions.messages.GetDialogs)
        for q in telegram_server.queries
    )
