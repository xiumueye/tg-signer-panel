# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
import asyncio
import importlib.util
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from tg_signer.config import (
    ClickKeyboardByTextAction,
    ReplyByCalculationProblemAction,
    SendDiceAction,
    SendTextAction,
)
from tg_signer.core import UserSigner

ANCHOR = datetime(2026, 12, 9, 10, tzinfo=timezone(timedelta(hours=8)))


@pytest.fixture
def runner(tmp_path, monkeypatch):
    monkeypatch.setenv("TG_SIGNER_WORKDIR", str(tmp_path))
    spec = importlib.util.spec_from_file_location(
        "scheduler_action_test",
        Path(__file__).parents[1] / "runtime-config/run_hourly.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "get_now", lambda: ANCHOR)
    monkeypatch.setattr(module, "get_proxy", lambda **_: None)
    monkeypatch.setattr(module, "list_saved_accounts", lambda *_: [module.ACCOUNT])
    return module


def make_signer(runner):
    signer = object.__new__(runner.ObservedSigner)
    signer._account = runner.ACCOUNT
    signer.task_name = runner.TASK
    return signer


def make_chat(actions):
    return SimpleNamespace(
        chat_id=123,
        actions=actions,
        delete_after=None,
        message_thread_id=None,
        action_interval=0,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("action", "method"),
    [
        (SendTextAction(text="/checkin"), "send_message"),
        (SendDiceAction(dice="🎲"), "send_dice"),
    ],
)
async def test_delivery_records_action_without_claiming_bot_success(
    runner, monkeypatch, action, method
):
    delivered = SimpleNamespace(id=1)
    sender = AsyncMock(return_value=delivered)
    monkeypatch.setattr(UserSigner, method, sender)
    signer = make_signer(runner)

    await signer.sign_a_chat(make_chat([action]))

    sender.assert_awaited_once()
    saved = runner.account_state(signer._account)
    assert saved["action_count"] == 1
    assert saved["action_completed_at"] == ANCHOR.isoformat()
    assert not saved.get("callback_acknowledged")
    assert not saved.get("bot_reports_success")
    assert saved["bot_reply"] == "动作已发送，未确认签到结果"


@pytest.mark.asyncio
async def test_calculation_text_answer_completes_without_callback(runner, monkeypatch):
    sender = AsyncMock(return_value=SimpleNamespace(id=1))
    monkeypatch.setattr(UserSigner, "send_message", sender)
    signer = make_signer(runner)
    signer.get_ai_tools = Mock(
        return_value=SimpleNamespace(calculate_problem=AsyncMock(return_value="2"))
    )
    problem = SimpleNamespace(
        text="1 + 1 = ?",
        reply_markup=None,
        chat=SimpleNamespace(id=123),
    )

    async def answer(_chat, action, **_kwargs):
        assert await signer._reply_by_calculation_problem(action, problem)

    signer.wait_for = answer
    await signer.sign_a_chat(make_chat([ReplyByCalculationProblemAction()]))

    sender.assert_awaited_once_with(123, "2", message_thread_id=None)
    saved = runner.account_state(signer._account)
    assert saved["action_count"] == 1
    assert not saved.get("last_error")
    assert not saved.get("callback_acknowledged")
    assert not saved.get("bot_reports_success")


@pytest.mark.asyncio
async def test_response_timeout_is_not_hidden_by_prior_sent_action(runner, monkeypatch):
    monkeypatch.setattr(UserSigner, "send_message", AsyncMock())
    signer = make_signer(runner)
    signer.wait_for = AsyncMock(return_value=None)

    with pytest.raises(RuntimeError, match="未找到可点击"):
        await signer.sign_a_chat(
            make_chat(
                [
                    SendTextAction(text="/checkin"),
                    ClickKeyboardByTextAction(text="签到"),
                ]
            )
        )

    assert runner.account_state(signer._account)["action_count"] == 1


class FakeClient:
    def __init__(self, events, fail_initialize=False):
        self.events = events
        self.fail_initialize = fail_initialize
        self.is_connected = False
        self.is_initialized = False
        self.handlers = []
        self.storage = SimpleNamespace(close=AsyncMock())

    def add_handler(self, handler):
        self.handlers.append(handler)

    def remove_handler(self, handler):
        self.handlers.remove(handler)

    async def connect(self):
        assert not self.is_connected
        self.events.append("connect")
        self.is_connected = True
        return True

    async def get_me(self):
        return SimpleNamespace(id=1)

    async def initialize(self):
        assert self.is_connected
        assert not self.is_initialized
        self.events.append("initialize")
        self.is_initialized = True
        if self.fail_initialize:
            raise RuntimeError("initialization failed")

    async def terminate(self):
        assert self.is_initialized
        self.events.append("terminate")
        self.is_initialized = False

    async def disconnect(self):
        assert not self.is_initialized
        self.events.append("disconnect")
        self.is_connected = False


def make_cycle_signer(runner, client, *, fail_action=False, callback_only=False):
    action = (
        ClickKeyboardByTextAction(text="签到")
        if callback_only
        else SendTextAction(text="/checkin")
    )
    signer = SimpleNamespace(
        _account=runner.ACCOUNT,
        app=client,
        config=SimpleNamespace(chats=[make_chat([action])]),
        load_config=Mock(),
        ensure_ctx=lambda: SimpleNamespace(
            sign_chats=defaultdict(list), chat_messages=defaultdict(dict)
        ),
        resolve_chat_route_key=AsyncMock(return_value=(123, None)),
        on_message=AsyncMock(),
        on_edited_message=AsyncMock(),
        load_sign_record=Mock(return_value={}),
        persist_sign_record=Mock(),
    )

    async def sign(_chat):
        if not callback_only:
            assert client.is_initialized
            assert len(client.handlers) == 2
        if fail_action:
            raise TimeoutError("fixture action timed out")
        saved = runner.account_state(runner.ACCOUNT)
        runner.update_account_state(
            runner.ACCOUNT,
            action_count=int(saved.get("action_count") or 0) + 1,
            callback_acknowledged=callback_only,
            bot_reports_success=False,
        )

    signer.sign_a_chat = sign
    return signer


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [None, "action", "initialize"])
async def test_two_cycles_release_handlers_and_client_lifecycle(
    runner, monkeypatch, failure
):
    events = []
    client = FakeClient(events, fail_initialize=failure == "initialize")
    signers = []

    def construct(**_kwargs):
        signer = make_cycle_signer(runner, client, fail_action=failure == "action")
        signers.append(signer)
        return signer

    monkeypatch.setattr(runner, "ObservedSigner", construct)
    for _ in range(2):
        await runner._run_account(runner.ACCOUNT)
        assert not client.handlers
        assert not client.is_connected
        assert not client.is_initialized

    assert events == ["connect", "initialize", "terminate", "disconnect"] * 2
    assert client.storage.close.await_count == 2
    saved = runner.account_state(runner.ACCOUNT)
    assert len(saved["history"]) == 2
    assert saved["history"][-1]["outcome"] == ("failed" if failure else "unconfirmed")
    assert saved.get("last_success_at") is None
    assert len(signers) == 2


@pytest.mark.asyncio
async def test_ordinary_task_callback_without_success_remains_unconfirmed(
    runner, monkeypatch
):
    runner.configure_task("ordinary")
    client = FakeClient([])
    signer = make_cycle_signer(runner, client, callback_only=True)
    monkeypatch.setattr(runner, "ObservedSigner", lambda **_: signer)

    await runner._run_account(runner.ACCOUNT)

    saved = runner.account_state(runner.ACCOUNT)
    assert saved["callback_acknowledged"]
    assert not saved["bot_reports_success"]
    assert saved["last_result"]["outcome"] == "unconfirmed"
    assert saved.get("last_success_at") is None


@pytest.mark.asyncio
async def test_real_client_initializes_and_reconnects_for_message_actions_offline(
    runner, tmp_path, monkeypatch, telegram_server
):
    signer = runner.ObservedSigner(
        task_name=runner.TASK,
        account=runner.ACCOUNT,
        workdir=tmp_path,
        session_dir=tmp_path,
        session_string=telegram_server.session_string,
        loop=asyncio.get_running_loop(),
    )
    signer.config = SimpleNamespace(
        chats=[make_chat([SendTextAction(text="/checkin")])]
    )
    monkeypatch.setattr(signer, "load_config", lambda: signer.config)

    async def sign(_chat):
        assert signer.app.is_initialized
        assert signer.app.me.id == signer.user.id
        signer.record_completed_action()

    monkeypatch.setattr(signer, "sign_a_chat", sign)
    monkeypatch.setattr(runner, "ObservedSigner", lambda **_: signer)
    for _ in range(2):
        await runner._run_account(runner.ACCOUNT)
        assert not signer.app.is_initialized
        assert not signer.app.is_connected
        assert not any(signer.app.dispatcher.groups.values())

    assert len(telegram_server.started) == len(telegram_server.stopped) == 2
    saved = runner.account_state(runner.ACCOUNT)
    assert not saved.get("last_error")
    assert saved["action_count"] == 2
    assert [result["outcome"] for result in saved["history"]] == [
        "unconfirmed",
        "unconfirmed",
    ]
