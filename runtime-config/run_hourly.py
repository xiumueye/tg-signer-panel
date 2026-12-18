# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
"""Run scheduled check-in tasks and record per-account results."""

import asyncio
import hashlib
import json
import logging
import os
import random
import re
import signal
import subprocess
import sys
import time
from datetime import datetime, timedelta
from datetime import time as dt_time
from pathlib import Path

from croniter import CroniterBadCronError, croniter
from pyrogram import filters
from pyrogram.handlers import EditedMessageHandler, MessageHandler

ROOT = Path(__file__).resolve().parents[2]
SOURCE_ROOT = Path(__file__).resolve().parents[1]
WORKDIR = Path(os.environ.get("TG_SIGNER_WORKDIR", ROOT / "preview-data"))
LOG_DIR = Path(os.environ.get("TG_SIGNER_LOG_DIR", ROOT / "logs"))
ACCOUNT = os.environ.get("TG_ACCOUNT", "my_account")
DEFAULT_TASK = "chatuserfl_hourly"
TASK = os.environ.get("TG_SIGNER_TASK", DEFAULT_TASK)
STATE_FILE = WORKDIR / "hourly-task-status.json"
os.environ["TZ"] = "Asia/Shanghai"
sys.path[:0] = [str(SOURCE_ROOT), str(ROOT / ".runtime")]

from tg_signer.config import (  # noqa: E402
    ClickKeyboardByTextAction,
    SendDiceAction,
    SendTextAction,
    SignConfigV3,
)
from tg_signer.core import UserSigner, get_proxy  # noqa: E402
from tg_signer.logger import configure_logger  # noqa: E402
from tg_signer.runtime_schedule import (  # noqa: E402
    account_runner_lock,
    claim_run_request,
    hourly_runner_lock,
    list_saved_accounts,
    load_account_settings,
    load_optional_interval_settings,
    request_run_now,
    scheduler_lock,
    task_paused,
    task_status_path,
    validate_task_name,
)
from tg_signer.runtime_schedule import (  # noqa: E402
    load_interval_settings as read_interval_settings,
)
from tg_signer.utils import get_now  # noqa: E402

SUCCESS_TEXT = "\u7b7e\u5230\u6210\u529f"
INTERVAL_SECONDS = 3600
DELAY_SECONDS_MIN = 60
DELAY_SECONDS_MAX = 120
RUN_TIMEOUT_SECONDS = 120
HISTORY_LIMIT = 100


def configure_task(task_name):
    global TASK, STATE_FILE
    TASK = validate_task_name(task_name)
    STATE_FILE = task_status_path(WORKDIR, TASK)


configure_task(TASK)


def config_path():
    return WORKDIR / "signs" / TASK / "config.json"


def load_task_config():
    path = config_path()
    raw = json.loads(path.read_text(encoding="utf-8"))
    loaded = SignConfigV3.load(raw)
    if loaded is None:
        raise ValueError(f"无法解析签到任务配置: {path}")
    config, _ = loaded
    return config


def normalize_sign_at(value):
    expression = str(value or "").replace("：", ":").strip()
    try:
        at = dt_time.fromisoformat(expression)
    except ValueError:
        try:
            croniter(expression)
        except (CroniterBadCronError, KeyError, ValueError) as exc:
            raise ValueError(f"签到时间格式错误: {expression}") from exc
        return expression
    return f"{at.minute} {at.hour} * * *"


def load_interval_settings():
    return read_interval_settings(WORKDIR, TASK)


def load_schedule():
    interval = load_optional_interval_settings(WORKDIR, TASK)
    if interval is None and TASK == DEFAULT_TASK and not config_path().exists():
        interval = dict(read_interval_settings(WORKDIR, TASK))
    if interval is not None:
        return {
            "mode": "interval",
            "mode_key": "elapsed_interval",
            "settings": interval,
            "signature": (
                f"interval:{interval['interval_seconds']}:"
                f"{interval['delay_seconds_min']}:{interval['delay_seconds_max']}"
            ),
            "label": (
                f"interval:{interval['interval_seconds']}+random("
                f"{interval['delay_seconds_min']},{interval['delay_seconds_max']})"
            ),
        }
    config = load_task_config()
    expression = normalize_sign_at(config.sign_at)
    random_seconds = max(0, int(config.random_seconds or 0))
    return {
        "mode": "cron",
        "mode_key": "sign_at",
        "sign_at": expression,
        "random_seconds": random_seconds,
        "signature": f"cron:{expression}:{random_seconds}",
        "label": f"cron:{expression}+random(0,{random_seconds})",
    }


def load_state():
    return (
        json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if STATE_FILE.exists()
        else {}
    )


def state_time(value):
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo is not None else None


def get_next_run(state, now, settings=None):
    settings = settings if settings is not None else load_interval_settings()
    timestamps = [
        parsed
        for key in ("last_attempt_at", "last_callback_at", "completed_at")
        if (parsed := state_time(state.get(key))) is not None
    ]
    if not timestamps:
        return now
    anchor = max(timestamps)
    interval = settings["interval_seconds"]
    delay_min = settings["delay_seconds_min"]
    delay_max = settings["delay_seconds_max"]
    earliest = anchor + timedelta(seconds=interval + delay_min)
    latest = anchor + timedelta(seconds=interval + delay_max)
    saved = state_time(state.get("next_run_at"))
    if saved is not None and earliest <= saved <= latest:
        return saved
    return anchor + timedelta(seconds=interval + random.randint(delay_min, delay_max))


def get_next_run_for_schedule(state, now, schedule):
    if schedule["mode"] == "interval":
        return get_next_run(state, now, schedule["settings"])
    timestamps = [
        parsed
        for key in ("last_attempt_at", "last_callback_at", "completed_at")
        if (parsed := state_time(state.get(key))) is not None
    ]
    saved = state_time(state.get("next_run_at"))
    saved_signature = state.get("schedule_signature")
    if (
        saved is not None
        and saved_signature == schedule["signature"]
        and (not timestamps or saved > max(timestamps))
    ):
        return saved
    anchor = (
        max(timestamps)
        if timestamps and saved_signature in (None, schedule["signature"])
        else now
    )
    raw_next = croniter(schedule["sign_at"], anchor).next(datetime)
    latest = raw_next + timedelta(seconds=schedule["random_seconds"])
    if saved is not None and raw_next <= saved <= latest:
        return saved
    return raw_next + timedelta(seconds=random.randint(0, schedule["random_seconds"]))


def resolve_task_accounts():
    settings = load_account_settings(WORKDIR, TASK)
    accounts = (
        list_saved_accounts(WORKDIR)
        if settings["mode"] == "all"
        else settings["accounts"]
    )
    return settings, accounts


def account_state(account, state=None):
    state = state if state is not None else load_state()
    saved = state.get("accounts", {}).get(account)
    if saved is not None:
        return dict(saved)
    # The original single-account state belongs only to the original account.
    if state.get("schema_version") != 2 and account == ACCOUNT:
        return {key: value for key, value in state.items() if key != "accounts"}
    return {}


def update_account_state(account, **changes):
    state = load_state()
    accounts = state.get("accounts", {})
    saved = account_state(account, state)
    saved.update(changes, updated_at=get_now().isoformat())
    accounts[account] = saved
    selected = state.get("selected_accounts") or resolve_task_accounts()[1]
    update_state(accounts=accounts, **summarize_accounts(accounts, selected))


def summarize_accounts(states, accounts):
    selected = [states.get(account, {}) for account in accounts]
    active = next(
        (
            account
            for account in accounts
            if states.get(account, {}).get("phase")
            in {
                "waiting_account",
                "connecting",
                "running",
                "clicking",
                "callback_acknowledged",
            }
        ),
        None,
    )
    failures = [saved for saved in selected if saved.get("last_error")]
    phase = "no_accounts" if not accounts else "waiting"
    if failures:
        phase = "failed" if len(failures) == len(accounts) else "partial"
    if active:
        phase = states[active]["phase"]
    summary = {
        "active_account": active,
        "phase": phase,
        "last_error": (
            failures[0]["last_error"]
            if len(accounts) == 1 and failures
            else (f"{len(failures)} 个账号执行失败" if failures else None)
        ),
        "bot_reply": selected[0].get("bot_reply") if len(selected) == 1 else None,
    }
    for key in ("last_attempt_at", "last_callback_at", "completed_at", "next_run_at"):
        values = [
            parsed
            for saved in selected
            if (parsed := state_time(saved.get(key))) is not None
        ]
        value = (
            (min(values) if key == "next_run_at" else max(values)) if values else None
        )
        summary[key] = value.isoformat() if value else None
    return summary


async def wait_until_due():
    while True:
        state = load_state()
        if task_paused(WORKDIR, TASK):
            if state.get("phase") != "paused" or state.get("active_account"):
                update_state(phase="paused", active_account=None)
            claim_run_request(WORKDIR, TASK)
            await asyncio.sleep(1)
            continue
        selection, accounts = resolve_task_accounts()
        schedule = load_schedule()
        states = dict(state.get("accounts", {}))
        if state.get("schema_version") != 2 and ACCOUNT not in states:
            legacy = account_state(ACCOUNT, state)
            if legacy:
                states[ACCOUNT] = legacy
        due, retry, fresh, next_runs = [], [], [], []
        now = get_now()
        for account in accounts:
            saved = account_state(account, state)
            next_run = get_next_run_for_schedule(saved, now, schedule)
            saved.update(
                next_run_at=next_run.isoformat(),
                phase="failed" if saved.get("last_error") else "waiting",
            )
            if schedule["mode"] == "cron":
                saved["schedule_signature"] = schedule["signature"]
            else:
                saved.pop("schedule_signature", None)
            states[account] = saved
            next_runs.append(next_run)
            if next_run <= now:
                due.append(account)
            elif saved.get("last_error"):
                retry.append(account)
            elif not any(
                state_time(saved.get(key)) is not None
                for key in ("last_attempt_at", "last_callback_at", "completed_at")
            ):
                fresh.append(account)
        request = claim_run_request(WORKDIR, TASK)
        changes = dict(
            schema_version=2,
            accounts=states,
            account_mode=selection["mode"],
            selected_accounts=accounts,
            **summarize_accounts(states, accounts),
            schedule=schedule["label"],
            schedule_mode=schedule["mode_key"],
            schedule_signature=schedule["signature"],
        )
        if schedule["mode"] == "interval":
            changes.update(schedule["settings"])
        if request is not None and accounts:
            runnable = [
                account
                for account in accounts
                if account in due or account in retry or account in fresh
            ]
            changes.update(
                manual_run_requested_at=get_now().isoformat(),
                manual_run_request_id=request.get("request_id"),
                manual_run_accounts=runnable,
                manual_run_skipped=[
                    account for account in accounts if account not in runnable
                ],
            )
        if any(state.get(key) != value for key, value in changes.items()):
            update_state(**changes)
        if task_paused(WORKDIR, TASK):
            continue
        if request is not None and accounts:
            return runnable
        if due:
            return due
        remaining = (min(next_runs) - get_now()).total_seconds() if next_runs else 5
        await asyncio.sleep(max(0, min(5, remaining)))


def update_state(**changes):
    state = load_state()
    state.update(changes, task=TASK, pid=os.getpid(), updated_at=get_now().isoformat())
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = STATE_FILE.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    temporary.replace(STATE_FILE)


def update_target(target, account=ACCOUNT):
    state = account_state(account)
    update_account_state(
        account,
        target=target,
        button_message_id=(
            state.get("button_message_id") if state.get("target") == target else None
        ),
    )


class ObservedSigner(UserSigner):
    def record_completed_action(self):
        update_account_state(
            self._account,
            action_count=int(account_state(self._account).get("action_count") or 0) + 1,
            action_completed_at=get_now().isoformat(),
        )

    async def send_message(self, *args, **kwargs):
        result = await super().send_message(*args, **kwargs)
        self.record_completed_action()
        return result

    async def send_dice(self, *args, **kwargs):
        result = await super().send_dice(*args, **kwargs)
        self.record_completed_action()
        return result

    async def _sign_history_button(self, chat, action):
        state = account_state(self._account)
        cached_id = (
            state.get("button_message_id")
            if state.get("target") == chat.chat_id
            else None
        )
        if cached_id:
            message = await self.app.get_messages(chat.chat_id, cached_id)
            if message and not getattr(message, "outgoing", False):
                if await self._click_keyboard_by_text(action, message):
                    return
        async for message in self.app.get_chat_history(chat.chat_id, limit=50):
            if message.id == cached_id or message.outgoing:
                continue
            if await self._click_keyboard_by_text(action, message):
                return
        update_account_state(
            self._account, last_error="The saved check-in button was not found"
        )
        raise RuntimeError("The saved check-in button was not found; no text was sent")

    async def sign_a_chat(self, chat):
        actions = list(getattr(chat, "actions", None) or [])
        if not actions:
            raise RuntimeError("签到任务没有可执行动作")
        if len(actions) == 1 and isinstance(actions[0], ClickKeyboardByTextAction):
            await self._sign_history_button(chat, actions[0])
            return
        for index, action in enumerate(actions):
            if isinstance(action, SendTextAction):
                await self.send_message(
                    chat.chat_id,
                    action.text,
                    chat.delete_after,
                    message_thread_id=chat.message_thread_id,
                )
            elif isinstance(action, SendDiceAction):
                await self.send_dice(
                    chat.chat_id,
                    action.dice,
                    chat.delete_after,
                    message_thread_id=chat.message_thread_id,
                )
            elif isinstance(action, ClickKeyboardByTextAction):
                before = int(account_state(self._account).get("action_count") or 0)
                await self.wait_for(chat, action, timeout=15)
                after = int(account_state(self._account).get("action_count") or 0)
                if after <= before:
                    raise RuntimeError("未找到可点击的签到按钮或机器人未响应")
            else:
                before = int(account_state(self._account).get("action_count") or 0)
                await self.wait_for(chat, action, timeout=30)
                after = int(account_state(self._account).get("action_count") or 0)
                if after <= before:
                    raise RuntimeError("签到动作未收到机器人响应")
            if index < len(actions) - 1:
                await asyncio.sleep(getattr(chat, "action_interval", 1))
        if not account_state(self._account).get("callback_acknowledged"):
            update_account_state(
                self._account,
                bot_reply="动作已发送，未确认签到结果",
            )

    async def request_callback_answer(
        self, client, chat_id, message_id, callback_data, **kwargs
    ):
        previous = await client.get_messages(chat_id, message_id)
        before = {}
        if previous is not None:
            before[message_id] = (
                previous.text or previous.caption or "",
                previous.edit_date,
            )
        async for message in client.get_chat_history(chat_id, limit=4):
            before[message.id] = (
                message.text or message.caption or "",
                message.edit_date,
            )
        watermark = max(before, default=0)
        callback_count = (
            int(account_state(self._account).get("callback_count") or 0) + 1
        )
        update_account_state(
            self._account,
            phase="clicking",
            last_attempt_at=get_now().isoformat(),
            button_message_id=message_id,
            target=chat_id,
            callback_count=callback_count,
        )
        result = await self._call_telegram_api(
            "messages.GetBotCallbackAnswer",
            lambda: client.request_callback_answer(
                chat_id, message_id, callback_data=callback_data, **kwargs
            ),
        )
        response = getattr(result, "message", None) or ""
        confirmed = SUCCESS_TEXT in response
        await asyncio.sleep(2)
        async for message in client.get_chat_history(chat_id, limit=4):
            if message.outgoing:
                continue
            text = message.text or message.caption or ""
            changed = message.id > watermark or (
                message.id in before and (text, message.edit_date) != before[message.id]
            )
            if changed and SUCCESS_TEXT in text:
                response = text
                confirmed = True
                break
        update_account_state(
            self._account,
            phase="callback_acknowledged",
            callback_acknowledged=True,
            bot_reports_success=confirmed,
            bot_reply=response[:250],
            last_callback_at=get_now().isoformat(),
        )
        self.record_completed_action()
        self.log("Bot callback acknowledged; success response=%s" % confirmed)

    async def on_message(self, client, message):
        await self._on_message(client, message)

    async def on_edited_message(self, client, message):
        while (
            self.context.waiting_message
            and self.context.waiting_message.id == message.id
        ):
            await asyncio.sleep(0.3)
        await self._on_message(client, message)


async def require_saved_session(*args, **kwargs):
    raise RuntimeError("Session expired; sign in again through the web login page")


async def run_cycle(signer):
    chats = list(signer.config.chats)
    if not chats:
        raise RuntimeError("签到任务没有目标聊天")
    needs_handlers = any(
        len(getattr(chat, "actions", None) or []) != 1
        or not isinstance(getattr(chat, "actions", None)[0], ClickKeyboardByTextAction)
        for chat in chats
        if getattr(chat, "actions", None)
    )
    handlers = []
    try:
        if needs_handlers and hasattr(signer, "ensure_ctx"):
            signer.context = signer.ensure_ctx()
            if hasattr(signer.app, "add_handler"):
                chat_ids = [chat.chat_id for chat in chats]
                handlers = [
                    MessageHandler(signer.on_message, filters.chat(chat_ids)),
                    EditedMessageHandler(
                        signer.on_edited_message, filters.chat(chat_ids)
                    ),
                ]
                for handler in handlers:
                    signer.app.add_handler(handler)
        if not await asyncio.wait_for(signer.app.connect(), timeout=35):
            raise RuntimeError("Existing session is not authorized; use the login page")
        signer.user = await asyncio.wait_for(signer.app.get_me(), timeout=15)
        signer.app.me = signer.user
        if needs_handlers:
            await asyncio.wait_for(signer.app.initialize(), timeout=15)
        account = signer._account
        before = int(account_state(account).get("action_count") or 0)
        update_account_state(account, phase="running")
        for index, chat in enumerate(chats):
            route_key = None
            if needs_handlers and hasattr(signer, "resolve_chat_route_key"):
                route_key = await signer.resolve_chat_route_key(chat)
                signer.context.sign_chats[route_key].append(chat)
            try:
                await signer.sign_a_chat(chat)
            finally:
                if route_key is not None:
                    signer.context.chat_messages[route_key].clear()
            if index < len(chats) - 1:
                await asyncio.sleep(getattr(signer.config, "sign_interval", 1))
        saved = account_state(account)
        if int(saved.get("action_count") or 0) <= before and not saved.get(
            "callback_acknowledged"
        ):
            raise RuntimeError("No check-in action completed")
        now = get_now()
        signer.persist_sign_record(
            signer.load_sign_record(), str(now.date()), now.isoformat()
        )
    finally:
        for handler in handlers:
            signer.app.remove_handler(handler)


async def _run_account(account):
    signer = None
    previous = account_state(account)
    history = previous.get("history", [])
    if not history and previous.get("completed_at"):
        history = [
            previous.get("last_result")
            or {
                "started_at": previous.get("last_attempt_at"),
                "completed_at": previous["completed_at"],
                "next_run_at": previous.get("next_run_at"),
                "outcome": "failed"
                if previous.get("last_error")
                else "success"
                if previous.get("bot_reports_success")
                else "unconfirmed",
                "bot_reply": previous.get("bot_reply") or "",
                "last_error": previous.get("last_error"),
            }
        ]
    update_state(
        active_account=account,
        phase="connecting",
    )
    update_account_state(
        account,
        phase="connecting",
        callback_acknowledged=False,
        bot_reports_success=False,
        action_completed_at=None,
        bot_reply="",
        last_error=None,
        error_type=None,
        last_attempt_at=get_now().isoformat(),
        next_run_at=None,
        history=history,
        last_result=previous.get("last_result") or (history[-1] if history else None),
        last_success_at=previous.get("last_success_at")
        or (
            previous.get("completed_at")
            if previous.get("bot_reports_success")
            else None
        ),
    )
    try:
        if account not in list_saved_accounts(WORKDIR):
            raise RuntimeError("账号未登录，请在账号页面登录后重试")
        proxy = get_proxy(workdir=WORKDIR)
        signer = ObservedSigner(
            task_name=TASK,
            account=account,
            workdir=WORKDIR,
            session_dir=WORKDIR,
            proxy=proxy,
            loop=asyncio.get_running_loop(),
        )
        signer.app.authorize = require_saved_session
        signer.load_config()
        if not signer.config.chats:
            raise RuntimeError("签到任务没有目标聊天")
        target = "、".join(str(chat.chat_id) for chat in signer.config.chats)
        update_target(target, account)
        update_account_state(
            account,
            proxy_endpoint=f"{proxy['hostname']}:{proxy['port']}" if proxy else None,
        )
        await asyncio.wait_for(run_cycle(signer), timeout=RUN_TIMEOUT_SECONDS)
    except Exception as exc:
        update_account_state(
            account,
            phase="failed",
            last_error=str(exc) or "The check-in attempt timed out",
            error_type=type(exc).__name__,
        )
        logging.getLogger("tg-signer").exception(
            "Check-in failed for account %s", account
        )
    finally:
        if signer is not None:
            try:
                if getattr(signer.app, "is_initialized", False):
                    await asyncio.wait_for(signer.app.terminate(), timeout=15)
            except Exception as exc:
                update_account_state(
                    account,
                    phase="failed",
                    last_error=str(exc),
                    error_type=type(exc).__name__,
                )
            finally:
                try:
                    if signer.app.is_connected:
                        await asyncio.wait_for(signer.app.disconnect(), timeout=15)
                except Exception as exc:
                    update_account_state(
                        account,
                        phase="failed",
                        last_error=str(exc),
                        error_type=type(exc).__name__,
                    )
                finally:
                    try:
                        await asyncio.wait_for(signer.app.storage.close(), timeout=15)
                    except Exception as exc:
                        update_account_state(
                            account,
                            phase="failed",
                            last_error=str(exc)
                            or "Session storage could not be closed",
                            error_type=type(exc).__name__,
                        )
        completed = get_now()
        saved = account_state(account)
        saved["completed_at"] = completed.isoformat()
        try:
            schedule = load_schedule()
        except (OSError, ValueError):
            schedule = {
                "mode": "interval",
                "settings": load_interval_settings(),
                "signature": "",
            }
        next_run = get_next_run_for_schedule(saved, completed, schedule).isoformat()
        outcome = (
            "failed"
            if saved.get("last_error")
            else "success"
            if saved.get("bot_reports_success")
            else "unconfirmed"
        )
        result = {
            "started_at": saved.get("last_attempt_at"),
            "completed_at": completed.isoformat(),
            "outcome": outcome,
            "bot_reply": saved.get("bot_reply") or "",
            "last_error": saved.get("last_error"),
            "next_run_at": next_run,
        }
        history = [*saved.get("history", []), result][-HISTORY_LIMIT:]
        update_account_state(
            account,
            completed_at=completed.isoformat(),
            next_run_at=next_run,
            phase="failed" if saved.get("last_error") else "waiting",
            last_result=result,
            history=history,
            last_success_at=(
                completed.isoformat()
                if outcome == "success"
                else saved.get("last_success_at")
            ),
            **(
                {"schedule_signature": schedule["signature"]}
                if schedule["mode"] == "cron"
                else {}
            ),
        )


async def run_account(account):
    expected_schedule = load_state().get("schedule_signature")
    while not task_paused(WORKDIR, TASK):
        if TASK != DEFAULT_TASK and not config_path().exists():
            return
        _, selected = resolve_task_accounts()
        if account not in selected:
            break
        try:
            current_schedule = load_schedule()["signature"]
        except (OSError, ValueError):
            break
        if expected_schedule is None:
            expected_schedule = current_schedule
        elif expected_schedule != current_schedule:
            break
        with account_runner_lock(WORKDIR, account) as acquired:
            if acquired:
                await _run_account(account)
                return
        update_account_state(account, phase="waiting_account")
        await asyncio.sleep(1)
    saved = account_state(account)
    update_account_state(
        account, phase="failed" if saved.get("last_error") else "waiting"
    )


async def run_task():
    WORKDIR.mkdir(parents=True, exist_ok=True)
    update_state(started_at=get_now().isoformat(), timezone="Asia/Shanghai")
    while True:
        if TASK != DEFAULT_TASK and not config_path().exists():
            return
        try:
            accounts = await wait_until_due()
        except (OSError, ValueError) as exc:
            update_state(phase="failed", last_error=str(exc), active_account=None)
            await asyncio.sleep(5)
            continue
        for account in accounts:
            if task_paused(WORKDIR, TASK):
                break
            _, selected = resolve_task_accounts()
            if account in selected:
                await run_account(account)
        # Coalesce requests received while this batch is executing.
        claim_run_request(WORKDIR, TASK)


def discover_tasks(workdir=None):
    root = Path(workdir or WORKDIR) / "signs"
    if not root.is_dir():
        return []
    tasks = []
    for config in sorted(root.glob("*/config.json")):
        if not config.is_file():
            continue
        try:
            tasks.append(validate_task_name(config.parent.name))
        except ValueError:
            continue
    return tasks


def task_log_path(task_name=None):
    task_name = task_name or TASK
    if task_name == DEFAULT_TASK:
        return LOG_DIR / "chatuserfl-hourly.log"
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", task_name).strip("._") or "task"
    digest = hashlib.sha1(task_name.encode("utf-8")).hexdigest()[:8]
    return LOG_DIR / f"task-{safe[:40]}-{digest}.log"


def spawn_task_worker(task_name):
    environment = os.environ.copy()
    environment["TG_SIGNER_WORKDIR"] = str(WORKDIR)
    environment["TG_SIGNER_LOG_DIR"] = str(LOG_DIR)
    environment["TG_SIGNER_TASK"] = task_name
    return subprocess.Popen(
        [
            sys.executable,
            str(Path(__file__).resolve()),
            "--task",
            task_name,
        ],
        cwd=str(SOURCE_ROOT),
        env=environment,
    )


def _stop_child(child):
    if child is None or child.poll() is not None:
        return
    child.terminate()
    try:
        child.wait(timeout=10)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait(timeout=5)


def run_supervisor(scan_limit=None):
    WORKDIR.mkdir(parents=True, exist_ok=True)
    configure_logger(log_dir=LOG_DIR, log_file=LOG_DIR / "scheduler.log")
    stopping = False

    def stop_handler(_signum, _frame):
        nonlocal stopping
        stopping = True

    previous_handlers = {}
    for signum in (signal.SIGINT, signal.SIGTERM):
        try:
            previous_handlers[signum] = signal.signal(signum, stop_handler)
        except (ValueError, OSError):
            pass
    children = {}
    scans = 0
    try:
        with scheduler_lock(WORKDIR) as acquired:
            if not acquired:
                return
            while not stopping and (scan_limit is None or scans < scan_limit):
                scans += 1
                tasks = set(discover_tasks(WORKDIR))
                for name in list(children):
                    if name not in tasks or children[name].poll() is not None:
                        if name not in tasks:
                            _stop_child(children[name])
                        children.pop(name, None)
                for name in sorted(tasks):
                    if name not in children:
                        try:
                            children[name] = spawn_task_worker(name)
                        except OSError:
                            logging.getLogger("tg-signer").exception(
                                "Failed to start worker for task %s", name
                            )
                if scan_limit is None or scans < scan_limit:
                    time.sleep(2)
    finally:
        for child in children.values():
            try:
                _stop_child(child)
            except OSError:
                pass
        for signum, handler in previous_handlers.items():
            try:
                signal.signal(signum, handler)
            except (ValueError, OSError):
                pass


def run_worker(task_name):
    configure_task(task_name)
    if not config_path().is_file():
        return
    configure_logger(log_dir=LOG_DIR, log_file=task_log_path(TASK))
    with hourly_runner_lock(WORKDIR, TASK) as acquired:
        if not acquired or not config_path().is_file():
            return
        try:
            asyncio.run(run_task())
        except BaseException as exc:
            update_state(
                phase="stopped", error_type=type(exc).__name__, last_error=str(exc)
            )
            logging.getLogger("tg-signer").exception("Task %s stopped", TASK)
            raise


def main():
    arguments = sys.argv[1:]
    WORKDIR.mkdir(parents=True, exist_ok=True)
    if arguments in ([], ["--all-tasks"]):
        run_supervisor()
        return
    if arguments == ["--run-now"]:
        configure_task(DEFAULT_TASK)
        request_run_now(WORKDIR, DEFAULT_TASK)
        run_worker(DEFAULT_TASK)
        return
    if len(arguments) == 2 and arguments[0] == "--task":
        run_worker(arguments[1])
        return
    raise SystemExit("Usage: run_hourly.py [--run-now | --task TASK | --all-tasks]")


if __name__ == "__main__":
    main()
