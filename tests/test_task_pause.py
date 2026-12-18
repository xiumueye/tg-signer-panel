# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
"""Exercise persistent pause/resume controls without contacting Telegram."""

import copy
import importlib
import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from tg_signer import runtime_schedule as schedule
from tg_signer.webui.task_list import build_account_rows

ROOT = Path(__file__).parents[1]
NOW = datetime(2026, 12, 12, 8, tzinfo=timezone(timedelta(hours=8)))


class PauseObserved(BaseException):
    pass


@pytest.fixture
def runner(tmp_path, monkeypatch):
    monkeypatch.setenv("TG_SIGNER_WORKDIR", str(tmp_path))
    spec = importlib.util.spec_from_file_location(
        "hourly_pause_test", ROOT / "runtime-config/run_hourly.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "get_now", lambda: NOW)
    monkeypatch.setattr(module.random, "randint", lambda *_: 90)
    return module


def saved_result(completed=NOW, error=None):
    next_run = (completed + timedelta(seconds=3690)).isoformat()
    return {
        "phase": "failed" if error else "waiting",
        "completed_at": completed.isoformat(),
        "last_attempt_at": completed.isoformat(),
        "next_run_at": next_run,
        "bot_reports_success": not error,
        "bot_reply": "fixture successful" if not error else "",
        "last_error": error,
        "history": [
            {
                "outcome": "failed" if error else "success",
                "completed_at": completed.isoformat(),
                "next_run_at": next_run,
            }
        ],
    }


def seed(runner, accounts):
    schedule.save_account_settings(
        runner.WORKDIR,
        runner.TASK,
        {"mode": "selected", "accounts": list(accounts)},
    )
    runner.update_state(
        schema_version=2,
        phase="waiting",
        selected_accounts=list(accounts),
        accounts=copy.deepcopy(accounts),
    )


def test_pause_persists_and_cancels_pending_requests(tmp_path):
    assert not schedule.task_paused(tmp_path)
    schedule.request_run_now(tmp_path)
    assert schedule.set_task_paused(tmp_path, True) == {"paused": True}
    assert schedule.task_paused(tmp_path)
    assert schedule.claim_run_request(tmp_path) is None
    assert schedule.load_runtime_status(tmp_path) == {
        "task": "chatuserfl_hourly",
        "paused": True,
        "phase": "paused",
    }
    assert not list(tmp_path.rglob("*.tmp"))
    schedule.set_task_paused(tmp_path, False)
    assert not schedule.task_paused(tmp_path)
    assert schedule.load_runtime_status(tmp_path) == {}


@pytest.mark.parametrize("value", [1, 0, "true", None, []])
def test_pause_requires_boolean(tmp_path, value):
    with pytest.raises(ValueError, match="boolean"):
        schedule.set_task_paused(tmp_path, value)
    assert not schedule.task_control_path(tmp_path).exists()


@pytest.mark.parametrize("value", ['{"paused": 1}', "[]", "null", "{"])
def test_corrupt_pause_settings_block_manual_runs(tmp_path, value):
    path = schedule.task_control_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text(value, encoding="utf-8")
    with pytest.raises(ValueError):
        schedule.request_run_now(tmp_path)
    assert not schedule.run_request_path(tmp_path).exists()


def test_manual_request_cannot_override_pause(tmp_path):
    schedule.set_task_paused(tmp_path, True)
    with pytest.raises(ValueError, match="任务已暂停"):
        schedule.request_run_now(tmp_path)
    assert schedule.task_paused(tmp_path)
    assert not schedule.run_request_path(tmp_path).exists()


@pytest.mark.parametrize("task", ["..", "../outside", "a\\b"])
def test_pause_path_keeps_task_scope(tmp_path, task):
    with pytest.raises(ValueError):
        schedule.set_task_paused(tmp_path, True, task)


@pytest.mark.asyncio
async def test_paused_waiter_preserves_all_account_records(runner, monkeypatch):
    accounts = {
        "waiting": saved_result(),
        "due": saved_result(NOW - timedelta(seconds=4000)),
        "failed": saved_result(error="fixture offline"),
    }
    seed(runner, accounts)
    schedule.set_task_paused(runner.WORKDIR, True)
    schedule.run_request_path(runner.WORKDIR).write_text(
        '{"request_id": "stale-request"}', encoding="utf-8"
    )

    async def sleep(seconds):
        assert seconds == 1
        raise PauseObserved

    monkeypatch.setattr(runner.asyncio, "sleep", sleep)
    with pytest.raises(PauseObserved):
        await runner.wait_until_due()
    state = runner.load_state()
    assert state["accounts"] == accounts
    assert state["phase"] == "paused"
    assert state["active_account"] is None
    assert schedule.claim_run_request(runner.WORKDIR) is None


@pytest.mark.asyncio
async def test_restart_still_observes_persisted_pause(runner, monkeypatch):
    seed(runner, {"due": saved_result(NOW - timedelta(seconds=4000))})
    schedule.set_task_paused(runner.WORKDIR, True)
    spec = importlib.util.spec_from_file_location(
        "hourly_pause_restart", ROOT / "runtime-config/run_hourly.py"
    )
    restarted = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(restarted)
    attempted = AsyncMock()
    monkeypatch.setattr(restarted, "run_account", attempted)

    async def sleep(_seconds):
        raise PauseObserved

    monkeypatch.setattr(restarted.asyncio, "sleep", sleep)
    with pytest.raises(PauseObserved):
        await restarted.run_task()
    attempted.assert_not_awaited()
    assert restarted.load_state()["phase"] == "paused"


@pytest.mark.asyncio
async def test_resume_runs_only_due_accounts_and_preserves_waiting(runner, monkeypatch):
    accounts = {
        "waiting": saved_result(),
        "due": saved_result(NOW - timedelta(seconds=4000)),
        "failed": saved_result(error="fixture offline"),
    }
    seed(runner, accounts)
    schedule.set_task_paused(runner.WORKDIR, True)

    async def sleep(_seconds):
        schedule.set_task_paused(runner.WORKDIR, False)

    monkeypatch.setattr(runner.asyncio, "sleep", sleep)
    assert await runner.wait_until_due() == ["due"]
    state = runner.load_state()
    assert state["accounts"]["waiting"] == accounts["waiting"]
    assert state["accounts"]["failed"] == accounts["failed"]
    assert state["phase"] == "partial"
    assert not schedule.run_request_path(runner.WORKDIR).exists()


@pytest.mark.asyncio
async def test_resume_waits_when_all_accounts_are_not_due(runner, monkeypatch):
    accounts = {"waiting": saved_result()}
    seed(runner, accounts)
    schedule.set_task_paused(runner.WORKDIR, True)
    sleeps = []

    async def sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) == 1:
            schedule.set_task_paused(runner.WORKDIR, False)
        else:
            raise PauseObserved

    monkeypatch.setattr(runner.asyncio, "sleep", sleep)
    with pytest.raises(PauseObserved):
        await runner.wait_until_due()
    assert sleeps == [1, 5]
    assert runner.load_state()["accounts"] == accounts
    assert runner.load_state()["phase"] == "waiting"


@pytest.mark.asyncio
async def test_pause_during_attempt_finishes_current_and_blocks_next(
    runner, monkeypatch
):
    accounts = {
        name: saved_result(NOW - timedelta(seconds=4000))
        for name in ("first", "second")
    }
    seed(runner, accounts)
    monkeypatch.setattr(runner, "list_saved_accounts", lambda *_: list(accounts))
    monkeypatch.setattr(runner, "get_proxy", lambda **_: None)
    starts, instances = [], []

    def construct(**kwargs):
        name = kwargs["account"]
        starts.append(name)
        app = SimpleNamespace(
            is_connected=False,
            storage=SimpleNamespace(close=AsyncMock()),
            get_me=AsyncMock(return_value=SimpleNamespace(id=1001)),
        )

        async def connect():
            app.is_connected = True
            return True

        async def disconnect():
            app.is_connected = False

        app.connect = AsyncMock(side_effect=connect)
        app.disconnect = AsyncMock(side_effect=disconnect)

        async def sign(_chat):
            runner.update_account_state(
                name,
                callback_acknowledged=True,
                bot_reports_success=True,
                bot_reply="fixture success",
                last_callback_at=NOW.isoformat(),
            )
            schedule.set_task_paused(runner.WORKDIR, True)

        signer = SimpleNamespace(
            _account=name,
            app=app,
            config=SimpleNamespace(chats=[SimpleNamespace(chat_id="@fixture")]),
            load_config=Mock(),
            sign_a_chat=sign,
            load_sign_record=Mock(return_value={}),
            persist_sign_record=Mock(),
        )
        instances.append(signer)
        return signer

    async def sleep(_seconds):
        raise PauseObserved

    monkeypatch.setattr(runner, "ObservedSigner", construct)
    monkeypatch.setattr(runner.asyncio, "sleep", sleep)
    with pytest.raises(PauseObserved):
        await runner.run_task()
    assert starts == ["first"]
    state = runner.load_state()
    assert state["phase"] == "paused"
    assert state["accounts"]["second"] == accounts["second"]
    current = state["accounts"]["first"]
    assert current["last_result"]["outcome"] == "success"
    assert current["history"][-1]["outcome"] == "success"
    assert current["next_run_at"] == (NOW + timedelta(seconds=3690)).isoformat()
    assert not instances[0].app.is_connected
    instances[0].app.disconnect.assert_awaited_once()
    instances[0].app.storage.close.assert_awaited_once()


def test_runtime_overlay_reports_pausing_only_for_active_worker(runner):
    seed(runner, {"first": saved_result()})
    runner.update_state(phase="connecting", active_account="first")
    original = runner.STATE_FILE.read_bytes()
    schedule.set_task_paused(runner.WORKDIR, True)
    assert schedule.load_runtime_status(runner.WORKDIR)["phase"] == "paused"
    with schedule.hourly_runner_lock(runner.WORKDIR):
        assert schedule.load_runtime_status(runner.WORKDIR)["phase"] == "pausing"
    assert runner.STATE_FILE.read_bytes() == original
    schedule.set_task_paused(runner.WORKDIR, False)
    assert schedule.load_runtime_status(runner.WORKDIR)["phase"] == "connecting"


def test_account_display_retains_result_and_times_while_paused(runner):
    seed(runner, {"waiting": saved_result()})
    schedule.set_task_paused(runner.WORKDIR, True)
    runtime = schedule.load_runtime_status(runner.WORKDIR)
    row = build_account_rows(runtime, ["waiting"])[0]
    assert row["status"] == "已暂停"
    assert row["outcome"] == "success"
    assert row["result"] == "fixture successful"
    assert row["next_run"] == "2026-12-12 09:01:30"
    assert runner.account_state("waiting") == saved_result()


@pytest.fixture
def dashboard(tmp_path, monkeypatch):
    module = importlib.import_module("tg_signer.webui.app")
    monkeypatch.setattr(module.state, "workdir", tmp_path)
    module.save_config(
        "signer",
        module.HOURLY_TASK,
        copy.deepcopy(module.SIGNER_TEMPLATE),
        workdir=tmp_path,
    )
    block = object.__new__(module.TaskListBlock)
    block.refresh = Mock()
    launch, notify = AsyncMock(), Mock()
    monkeypatch.setattr(module, "launch_hourly_runner", launch)
    monkeypatch.setattr(module.ui, "notify", notify)
    monkeypatch.setattr(module, "notify_error", Mock())
    return module, block, launch, notify


@pytest.mark.asyncio
async def test_pause_button_preserves_raw_status_and_cancels_request(dashboard):
    module, block, launch, _notify = dashboard
    path = module.state.workdir / "hourly-task-status.json"
    original = json.dumps(
        {
            "task": module.HOURLY_TASK,
            "phase": "waiting",
            "accounts": {"waiting": saved_result()},
        }
    ).encode()
    path.write_bytes(original)
    schedule.request_run_now(module.state.workdir)
    await block.pause_task(module.HOURLY_TASK)
    assert schedule.task_paused(module.state.workdir)
    assert path.read_bytes() == original
    assert schedule.claim_run_request(module.state.workdir) is None
    launch.assert_not_awaited()
    block.refresh.assert_called_once()


@pytest.mark.asyncio
async def test_run_button_is_blocked_while_paused(dashboard):
    module, block, launch, notify = dashboard
    schedule.set_task_paused(module.state.workdir, True)
    await block.run_task(module.HOURLY_TASK)
    launch.assert_not_awaited()
    notify.assert_called_once_with("任务已暂停，请先恢复。", type="warning")
    assert not schedule.run_request_path(module.state.workdir).exists()


@pytest.mark.asyncio
async def test_resume_reuses_worker_without_manual_request(dashboard):
    module, block, launch, _notify = dashboard
    schedule.set_task_paused(module.state.workdir, True)
    with schedule.hourly_runner_lock(module.state.workdir):
        await block.resume_task(module.HOURLY_TASK)
    launch.assert_not_awaited()
    assert not schedule.task_paused(module.state.workdir)
    assert not schedule.run_request_path(module.state.workdir).exists()


@pytest.mark.asyncio
async def test_resume_launches_inactive_worker_once_without_requeue(dashboard):
    module, block, launch, _notify = dashboard
    schedule.set_task_paused(module.state.workdir, True)
    await block.resume_task(module.HOURLY_TASK)
    await block.resume_task(module.HOURLY_TASK)
    launch.assert_awaited_once_with(module.state.workdir)
    assert not schedule.task_paused(module.state.workdir)
    assert not schedule.run_request_path(module.state.workdir).exists()


@pytest.mark.asyncio
async def test_failed_resume_restores_pause(dashboard):
    module, block, launch, _notify = dashboard
    schedule.set_task_paused(module.state.workdir, True)
    launch.side_effect = OSError("fixture runner could not start")
    await block.resume_task(module.HOURLY_TASK)
    assert schedule.task_paused(module.state.workdir)
    block.refresh.assert_called_once()


@pytest.mark.asyncio
async def test_controls_work_for_ordinary_task(dashboard):
    module, block, launch, _notify = dashboard
    module.save_config(
        "signer",
        "ordinary",
        copy.deepcopy(module.SIGNER_TEMPLATE),
        workdir=module.state.workdir,
    )
    await block.pause_task("ordinary")
    assert schedule.task_paused(module.state.workdir, "ordinary")
    await block.resume_task("ordinary")
    assert not schedule.task_paused(module.state.workdir, "ordinary")
    launch.assert_awaited_once_with(module.state.workdir)
    assert not schedule.task_control_path(module.state.workdir).exists()
    assert block.refresh.call_count == 2
