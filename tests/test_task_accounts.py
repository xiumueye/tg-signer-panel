# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
"""Multi-account selection and scheduling using isolated sessions and clients."""

import importlib.util
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

from tg_signer import runtime_schedule as schedule

ANCHOR = datetime(2026, 12, 9, 10, tzinfo=timezone(timedelta(hours=8)))
ROOT = Path(__file__).parents[1]


def session(directory, name, user_id=123, is_bot=False):
    directory.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(directory / f"{name}.session") as connection:
        connection.execute("CREATE TABLE sessions (user_id INTEGER, is_bot INTEGER)")
        connection.execute("INSERT INTO sessions VALUES (?, ?)", (user_id, is_bot))


@pytest.fixture
def runner(tmp_path, monkeypatch):
    monkeypatch.setenv("TG_SIGNER_WORKDIR", str(tmp_path))
    monkeypatch.setenv("TG_ACCOUNT", "my_account")
    spec = importlib.util.spec_from_file_location(
        "account_runner_test", ROOT / "runtime-config/run_hourly.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "get_now", lambda: ANCHOR)
    monkeypatch.setattr(module.random, "randint", lambda *_: 90)
    return module


def test_legacy_default_preserves_environment_account(tmp_path, monkeypatch):
    monkeypatch.setenv("TG_ACCOUNT", "existing_account")
    assert schedule.load_account_settings(tmp_path) == {
        "mode": "selected",
        "accounts": ["existing_account"],
    }
    assert not schedule.account_settings_path(tmp_path, "chatuserfl_hourly").exists()


def test_selection_does_not_overwrite_interval_or_sessions(tmp_path):
    schedule.save_interval_settings(
        tmp_path, "chatuserfl_hourly", {"interval_seconds": 7200}
    )
    interval = schedule.runtime_settings_path(
        tmp_path, "chatuserfl_hourly"
    ).read_bytes()
    expected = {"mode": "selected", "accounts": ["first", "second"]}
    schedule.save_account_settings(
        tmp_path,
        "chatuserfl_hourly",
        {"mode": "selected", "accounts": ["first", "second", "first"]},
    )
    assert schedule.load_account_settings(tmp_path) == expected
    assert (
        schedule.runtime_settings_path(tmp_path, "chatuserfl_hourly").read_bytes()
        == interval
    )
    assert not list(tmp_path.glob("*.session"))
    assert not list(tmp_path.rglob("*.tmp"))


@pytest.mark.parametrize(
    "value",
    [
        {"mode": "selected", "accounts": []},
        {"mode": "selected", "accounts": ["../other"]},
        {"mode": "selected", "accounts": [True]},
        {"mode": "invalid", "accounts": ["first"]},
        {"mode": [], "accounts": ["first"]},
    ],
)
def test_invalid_selection_rejected(value):
    with pytest.raises(ValueError):
        schedule.validate_account_settings(value)


def test_discovery_excludes_incomplete_bot_and_corrupt_sessions(tmp_path):
    session(tmp_path, "first")
    session(tmp_path, "unfinished", user_id=None)
    session(tmp_path, "bot", is_bot=True)
    (tmp_path / "corrupt.session").write_text("fixture")
    assert schedule.list_saved_accounts(tmp_path) == ["first"]
    assert not list(tmp_path.glob("*-journal"))


def test_all_mode_discovers_new_accounts_without_saving_again(runner):
    schedule.save_account_settings(
        runner.WORKDIR, runner.TASK, {"mode": "all", "accounts": []}
    )
    assert runner.resolve_task_accounts()[1] == []
    session(runner.WORKDIR, "first")
    assert runner.resolve_task_accounts()[1] == ["first"]
    session(runner.WORKDIR, "second", user_id=456)
    assert runner.resolve_task_accounts()[1] == ["first", "second"]


@pytest.mark.asyncio
async def test_manual_run_skips_waiting_account_without_changing_its_result(runner):
    schedule.save_account_settings(
        runner.WORKDIR,
        runner.TASK,
        {"mode": "selected", "accounts": ["first", "second"]},
    )
    runner.update_state(
        schema_version=2,
        accounts={
            "first": {"completed_at": (ANCHOR - timedelta(seconds=4000)).isoformat()},
            "second": {
                "completed_at": ANCHOR.isoformat(),
                "button_message_id": 222,
                "bot_reply": "签到成功 second",
                "bot_reports_success": True,
            },
        },
    )
    assert await runner.wait_until_due() == ["first"]
    state = runner.load_state()
    assert (
        state["accounts"]["second"]["next_run_at"]
        == (ANCHOR + timedelta(seconds=3690)).isoformat()
    )
    waiting = runner.account_state("second")
    schedule.request_run_now(runner.WORKDIR)
    assert await runner.wait_until_due() == ["first"]
    assert runner.account_state("second") == waiting
    assert runner.load_state()["manual_run_skipped"] == ["second"]
    runner.update_account_state("first", target="@a", button_message_id=111)
    runner.update_target("@b", "first")
    assert runner.account_state("first")["button_message_id"] is None
    assert runner.account_state("second")["button_message_id"] == 222


@pytest.mark.asyncio
async def test_repeated_manual_requests_with_every_account_waiting_do_nothing(runner):
    schedule.save_account_settings(
        runner.WORKDIR,
        runner.TASK,
        {"mode": "selected", "accounts": ["first", "second"]},
    )
    runner.update_state(
        schema_version=2,
        accounts={
            name: {
                "completed_at": ANCHOR.isoformat(),
                "bot_reply": "签到成功 " + name,
                "bot_reports_success": True,
            }
            for name in ("first", "second")
        },
    )
    for _ in range(3):
        schedule.request_run_now(runner.WORKDIR)
        assert await runner.wait_until_due() == []
        saved = runner.load_state()
        assert saved["manual_run_accounts"] == []
        assert saved["phase"] == "waiting"
        assert saved["next_run_at"] == (ANCHOR + timedelta(seconds=3690)).isoformat()
        assert all(
            s["bot_reply"] == "签到成功 " + name
            for name, s in saved["accounts"].items()
        )
    assert all(
        "last_attempt_at" not in saved["accounts"][name] for name in ("first", "second")
    )


@pytest.mark.asyncio
async def test_manual_run_retries_failed_and_new_accounts_but_keeps_waiting(runner):
    schedule.save_account_settings(
        runner.WORKDIR,
        runner.TASK,
        {"mode": "selected", "accounts": ["waiting", "failed", "new"]},
    )
    runner.update_state(
        schema_version=2,
        accounts={
            "waiting": {
                "completed_at": ANCHOR.isoformat(),
                "bot_reply": "签到成功",
                "bot_reports_success": True,
            },
            "failed": {
                "completed_at": ANCHOR.isoformat(),
                "last_error": "fixture offline",
            },
        },
    )
    schedule.request_run_now(runner.WORKDIR)
    assert await runner.wait_until_due() == ["failed", "new"]
    assert runner.account_state("failed")["last_error"] == "fixture offline"


@pytest.mark.asyncio
async def test_another_account_completion_does_not_replace_global_earliest_plan(runner):
    schedule.save_account_settings(
        runner.WORKDIR,
        runner.TASK,
        {"mode": "selected", "accounts": ["first", "second"]},
    )
    earlier = (ANCHOR + timedelta(minutes=3)).isoformat()
    later = (ANCHOR + timedelta(minutes=30)).isoformat()
    runner.update_state(
        schema_version=2,
        selected_accounts=["first", "second"],
        accounts={
            "first": {
                "phase": "waiting",
                "next_run_at": earlier,
                "bot_reply": "first success",
            },
            "second": {"phase": "connecting"},
        },
    )
    runner.update_account_state(
        "second", phase="waiting", next_run_at=later, bot_reply="second success"
    )
    state = runner.load_state()
    assert state["next_run_at"] == earlier
    assert state["active_account"] is None
    assert state["bot_reply"] is None
    assert state["accounts"]["first"]["bot_reply"] == "first success"


@pytest.mark.asyncio
async def test_legacy_state_migrates_only_to_original_account(runner):
    runner.update_state(
        completed_at=ANCHOR.isoformat(), button_message_id=111, target="@old"
    )
    assert runner.account_state("my_account")["button_message_id"] == 111
    assert runner.account_state("second") == {}
    schedule.save_account_settings(
        runner.WORKDIR,
        runner.TASK,
        {"mode": "selected", "accounts": ["my_account", "second"]},
    )
    assert await runner.wait_until_due() == ["second"]
    assert runner.account_state("my_account")["button_message_id"] == 111
    assert "button_message_id" not in runner.account_state("second")


@pytest.mark.asyncio
async def test_legacy_timing_survives_temporarily_deselecting_original(runner):
    runner.update_state(completed_at=ANCHOR.isoformat(), button_message_id=111)
    schedule.save_account_settings(
        runner.WORKDIR, runner.TASK, {"mode": "selected", "accounts": ["second"]}
    )
    assert await runner.wait_until_due() == ["second"]
    assert runner.account_state("my_account")["completed_at"] == ANCHOR.isoformat()


def test_login_default_uses_an_unused_account_name(tmp_path):
    from nicegui import ui

    from tg_signer.webui.login import TelegramLoginDialog

    (tmp_path / "my_account.session").touch()
    (tmp_path / "account_2.session").touch()
    with patch.object(ui, "timer"):
        dialog = TelegramLoginDialog(lambda: tmp_path, lambda: None)
        dialog._reset_fields()
    assert dialog.block.account.value == "account_3"
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "account_2.session",
        "my_account.session",
    ]


@pytest.mark.asyncio
async def test_failed_account_does_not_block_next_account(runner, monkeypatch):
    attempts = []
    instances = []
    schedule.save_account_settings(
        runner.WORKDIR,
        runner.TASK,
        {"mode": "selected", "accounts": ["first", "second"]},
    )
    monkeypatch.setattr(runner, "list_saved_accounts", lambda *_: ["first", "second"])
    monkeypatch.setattr(runner, "get_proxy", lambda **_: None)

    def construct(**kwargs):
        name = kwargs["account"]
        app = SimpleNamespace(
            is_connected=False, storage=SimpleNamespace(close=AsyncMock())
        )

        async def connect():
            attempts.append(name)
            if name == "first":
                raise ConnectionError("fixture offline")
            app.is_connected = True
            return True

        async def disconnect():
            app.is_connected = False

        app.connect = AsyncMock(side_effect=connect)
        app.disconnect = AsyncMock(side_effect=disconnect)
        app.get_me = AsyncMock(return_value=SimpleNamespace(id=456))
        signer = SimpleNamespace(
            _account=name,
            app=app,
            config=SimpleNamespace(chats=[SimpleNamespace(chat_id="@fixture")]),
            load_config=Mock(),
            load_sign_record=Mock(return_value={}),
            persist_sign_record=Mock(),
        )

        async def sign(_):
            runner.update_account_state(
                name,
                callback_acknowledged=True,
                bot_reports_success=True,
                bot_reply="fixture success",
                last_callback_at=ANCHOR.isoformat(),
                button_message_id=222,
            )

        signer.sign_a_chat = sign
        instances.append(signer)
        return signer

    class StopFixture(BaseException):
        pass

    async def sleep(_):
        raise StopFixture

    monkeypatch.setattr(runner, "ObservedSigner", construct)
    monkeypatch.setattr(runner.asyncio, "sleep", sleep)
    with pytest.raises(StopFixture):
        await runner.run_task()
    assert attempts == ["first", "second"]
    state = runner.load_state()
    assert state["phase"] == "partial"
    assert state["accounts"]["first"]["last_error"] == "fixture offline"
    assert state["accounts"]["second"]["last_error"] is None
    assert state["accounts"]["second"]["callback_acknowledged"]
    assert state["accounts"]["first"]["history"][-1]["outcome"] == "failed"
    assert state["accounts"]["second"]["history"][-1]["outcome"] == "success"
    assert state["accounts"]["first"]["history"][-1]["last_error"] == "fixture offline"
    assert state["accounts"]["second"]["last_success_at"] == ANCHOR.isoformat()
    assert state["accounts"]["first"]["last_success_at"] is None
    assert (
        state["accounts"]["first"]["next_run_at"]
        == (ANCHOR + timedelta(seconds=3690)).isoformat()
    )
    assert instances[0].persist_sign_record.call_count == 0
    instances[1].persist_sign_record.assert_called_once()
    assert all(
        not signer.app.is_connected and signer.app.storage.close.await_count == 1
        for signer in instances
    )


@pytest.mark.asyncio
async def test_no_accounts_waits_then_picks_up_login(runner, monkeypatch):
    schedule.save_account_settings(
        runner.WORKDIR, runner.TASK, {"mode": "all", "accounts": []}
    )

    async def sleep(_):
        assert runner.load_state()["phase"] == "no_accounts"
        session(runner.WORKDIR, "new_account")

    monkeypatch.setattr(runner.asyncio, "sleep", sleep)
    assert await runner.wait_until_due() == ["new_account"]


def test_editor_selection_persists_in_both_modes_and_empty_is_rejected(
    tmp_path, monkeypatch
):
    from nicegui import ui

    from tg_signer.webui import app as dashboard

    monkeypatch.setattr(dashboard.state, "workdir", tmp_path)
    session(tmp_path, "my_account")
    session(tmp_path, "second", user_id=456)
    payload = json.loads(
        (ROOT / "runtime-config/signs/chatuserfl_hourly/config.json").read_text(
            encoding="utf-8"
        )
    )
    dashboard.save_config("signer", dashboard.HOURLY_TASK, payload, workdir=tmp_path)
    with patch.object(ui, "timer"), patch.object(ui, "notify"):
        block = dashboard.TaskListBlock()
        block.open_editor(dashboard.HOURLY_TASK)
        editor = block.editor_block
        assert editor.account_selector.accounts.value == ["my_account"]
        editor.account_selector.accounts.set_value(["my_account", "second"])
        assert editor.save_current()
        assert schedule.load_account_settings(tmp_path)["accounts"] == [
            "my_account",
            "second",
        ]
        block.open_editor(dashboard.HOURLY_TASK)
        editor.mode.set_value("advanced")
        editor.account_selector.mode.set_value("all")
        assert editor.save_current()
        assert schedule.load_account_settings(tmp_path)["mode"] == "all"
        block.open_editor(dashboard.HOURLY_TASK)
        editor.account_selector.mode.set_value("selected")
        editor.account_selector.accounts.set_value([])
        before = schedule.account_settings_path(
            tmp_path, dashboard.HOURLY_TASK
        ).read_bytes()
        assert not editor.save_current()
        assert (
            schedule.account_settings_path(tmp_path, dashboard.HOURLY_TASK).read_bytes()
            == before
        )


def test_task_scoped_runtime_files_are_isolated(tmp_path):
    schedule.save_account_settings(
        tmp_path, "ordinary", {"mode": "selected", "accounts": ["first"]}
    )
    schedule.save_interval_settings(tmp_path, "ordinary", {"interval_seconds": 900})
    request = schedule.request_run_now(tmp_path, "ordinary")
    assert schedule.run_request_path(tmp_path, "ordinary").exists()
    assert not schedule.run_request_path(tmp_path).exists()
    assert schedule.claim_run_request(tmp_path) is None
    assert schedule.claim_run_request(tmp_path, "ordinary") == request
    status_path = schedule.task_status_path(tmp_path, "ordinary")
    status_path.write_text(
        json.dumps({"task": "ordinary", "phase": "waiting"}), encoding="utf-8"
    )
    assert schedule.load_runtime_status(tmp_path, "ordinary")["phase"] == "waiting"
    assert schedule.load_runtime_status(tmp_path) == {}
    assert schedule.delete_interval_settings(tmp_path, "ordinary")
    assert schedule.load_optional_interval_settings(tmp_path, "ordinary") is None
    assert not schedule.delete_interval_settings(tmp_path, "ordinary")


def test_ordinary_task_and_new_task_share_editor_behavior(tmp_path, monkeypatch):
    from nicegui import ui

    from tg_signer.webui import app as dashboard

    monkeypatch.setattr(dashboard.state, "workdir", tmp_path)
    monkeypatch.setenv("TG_ACCOUNT", "my_account")
    session(tmp_path, "my_account")
    session(tmp_path, "second", user_id=456)
    payload = json.loads(
        (ROOT / "runtime-config/signs/chatuserfl_hourly/config.json").read_text(
            encoding="utf-8"
        )
    )
    dashboard.save_config("signer", "ordinary", payload, workdir=tmp_path)
    with patch.object(ui, "timer"), patch.object(ui, "notify"):
        block = dashboard.TaskListBlock()
        block.open_editor("ordinary")
        editor = block.editor_block
        assert editor.quick.schedule_mode() == "cron"
        editor.account_selector.accounts.set_value(["my_account", "second"])
        assert editor.save_current()
        assert schedule.load_account_settings(tmp_path, "ordinary")["accounts"] == [
            "my_account",
            "second",
        ]
        editor.quick.schedule.set_value("interval")
        editor.quick.interval.set_value(900)
        editor.quick.minimum.set_value(0)
        editor.quick.maximum.set_value(30)
        assert editor.save_current()
        assert schedule.runtime_settings_path(tmp_path, "ordinary").exists()
        assert editor.quick.payload()["sign_at"] == "0 * * * *"
        block.open_editor("ordinary")
        assert editor.quick.schedule_mode() == "interval"
        assert editor.quick.interval_settings()["interval_seconds"] == 900
        editor.quick.schedule.set_value("daily")
        editor.quick.daily.set_value("09:30")
        assert editor.save_current()
        assert not schedule.runtime_settings_path(tmp_path, "ordinary").exists()
        assert schedule.load_account_settings(tmp_path, "ordinary")["accounts"] == [
            "my_account",
            "second",
        ]
        editor.account_selector.mode.set_value("all")
        assert editor.save_current()
        block.open_new()
        assert editor.account_selector.mode.value == "selected"
        assert editor.account_selector.accounts.value == ["my_account"]
        editor.name_input.value = "new_interval"
        editor.quick.schedule.set_value("interval")
        editor.quick.interval.set_value(600)
        editor.quick.minimum.set_value(0)
        editor.quick.maximum.set_value(0)
        editor.account_selector.accounts.set_value(["second"])
        assert editor.save_current()
        assert schedule.runtime_settings_path(tmp_path, "new_interval").exists()
        assert schedule.account_settings_path(tmp_path, "new_interval").exists()


def test_complex_actions_keep_json_schedule_semantics_and_share_schedule_controls(
    tmp_path, monkeypatch
):
    from nicegui import ui

    from tg_signer.webui import app as dashboard

    monkeypatch.setattr(dashboard.state, "workdir", tmp_path)
    session(tmp_path, "my_account")
    payload = {
        "chats": [
            {
                "chat_id": "@complex_bot",
                "actions": [{"action": 2, "dice": "🎲"}],
            }
        ],
        "sign_at": "0 6 * * *",
        "random_seconds": 0,
        "sign_interval": 1,
    }
    dashboard.save_config("signer", "complex", payload, workdir=tmp_path)
    original_chats = dashboard.load_config(
        "signer", "complex", workdir=tmp_path
    ).payload["chats"]
    with patch.object(ui, "timer"), patch.object(ui, "notify"):
        block = dashboard.TaskListBlock()
        block.open_editor("complex")
        editor = block.editor_block
        assert editor.mode.value == "advanced"
        assert editor.quick.schedule.value == "config"
        assert editor.quick.container.visible
        assert editor.quick.schedule_container.visible
        assert not editor.quick.fields_container.visible
        assert not editor.name_input.enabled

        edited = json.loads(json.dumps(payload))
        edited["sign_at"] = "15 8 * * *"
        dashboard.BaseConfigBlock.set_payload(editor, edited)
        assert editor.save_current()
        saved = dashboard.load_config("signer", "complex", workdir=tmp_path).payload
        assert saved["sign_at"] == "15 8 * * *"
        assert saved["chats"] == original_chats
        assert schedule.load_optional_interval_settings(tmp_path, "complex") is None

        block.open_editor("complex")
        editor.quick.schedule.set_value("interval")
        editor.quick.interval.set_value(900)
        editor.quick.minimum.set_value(0)
        editor.quick.maximum.set_value(30)
        assert editor.save_current()
        saved = dashboard.load_config("signer", "complex", workdir=tmp_path).payload
        assert saved["sign_at"] == "15 8 * * *"
        assert saved["chats"] == original_chats
        assert (
            schedule.load_optional_interval_settings(tmp_path, "complex")[
                "interval_seconds"
            ]
            == 900
        )

        block.open_editor("complex")
        assert editor.quick.schedule_mode() == "interval"
        editor.quick.schedule.set_value("cron")
        editor.quick.cron.set_value("30 9 * * 1-5")
        assert editor.save_current()
        saved = dashboard.load_config("signer", "complex", workdir=tmp_path).payload
        assert saved["sign_at"] == "30 9 * * 1-5"
        assert saved["chats"] == original_chats
        assert schedule.load_optional_interval_settings(tmp_path, "complex") is None
