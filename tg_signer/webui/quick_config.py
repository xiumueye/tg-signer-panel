# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
"""Small, lossless editor for the common single-chat signer configuration."""

import copy
import re
from datetime import time
from typing import Any

from croniter import CroniterBadCronError, croniter

from tg_signer.config import SignConfigV3, parse_chat_id_or_username

ACTION_LABELS = {
    "button": "点击按钮",
    "text": "发送消息",
    "text_button": "发送消息后点击按钮",
}


def decode_schedule(payload: dict) -> dict[str, Any] | None:
    cron = str(payload.get("sign_at") or "0 6 * * *")
    daily = re.fullmatch(r"(\d{1,2}) (\d{1,2}) \* \* \*", cron)
    daily_time = "06:00"
    if daily and int(daily[1]) < 60 and int(daily[2]) < 24:
        daily_time = f"{int(daily[2]):02d}:{int(daily[1]):02d}"
    else:
        daily = None
        try:
            at = time.fromisoformat(cron)
        except ValueError:
            pass
        else:
            if at.second or at.microsecond or at.tzinfo:
                return None
            daily = True
            daily_time = f"{at.hour:02d}:{at.minute:02d}"
    return {
        "schedule_mode": "daily" if daily else "cron",
        "daily_time": daily_time,
        "cron": cron,
    }


def decode_simple(payload: dict) -> dict[str, Any] | None:
    """Return form values only when the complete action list can be represented."""
    if not isinstance(payload, dict):
        return None
    chats = payload.get("chats")
    if not isinstance(chats, list) or len(chats) != 1:
        return None
    chat = chats[0]
    if not isinstance(chat, dict):
        return None
    actions = chat.get("actions")
    if not isinstance(actions, list) or not all(
        isinstance(action, dict) for action in actions
    ):
        return None
    action_ids = [action.get("action") for action in actions]
    if action_ids not in ([1], [3], [1, 3]):
        return None
    # Unknown action properties may carry behavior the form cannot represent.
    if any(set(action) - {"action", "text"} for action in actions):
        return None
    if any(not isinstance(action.get("text"), str) for action in actions):
        return None
    action_mode = {(1,): "text", (3,): "button", (1, 3): "text_button"}[
        tuple(action_ids)
    ]
    schedule = decode_schedule(payload)
    if schedule is None:
        return None
    return {
        "chat_id": str(chat.get("chat_id") or ""),
        "action_mode": action_mode,
        "button_text": next(
            (action["text"] for action in actions if action["action"] == 3),
            "立即签到",
        ),
        "message_text": next(
            (action["text"] for action in actions if action["action"] == 1), ""
        ),
        **schedule,
    }


def build_simple(original: dict, fields: dict[str, Any]) -> dict:
    """Apply editable fields while preserving thread, deletion and timing settings."""
    if decode_simple(original) is None:
        raise ValueError("这个任务包含复杂动作，请使用高级配置。")
    result = copy.deepcopy(original)
    chat = result["chats"][0]
    try:
        chat["chat_id"] = parse_chat_id_or_username(fields.get("chat_id", ""))
    except (TypeError, ValueError) as exc:
        raise ValueError("请填写 @机器人用户名 或有效的聊天 ID。") from exc
    action_mode = fields.get("action_mode")
    if action_mode not in ACTION_LABELS:
        raise ValueError("请选择签到动作。")
    actions = []
    if action_mode in ("text", "text_button"):
        message_text = str(fields.get("message_text") or "")
        if not message_text.strip():
            raise ValueError("请填写要发送的消息。")
        actions.append({"action": 1, "text": message_text})
    if action_mode in ("button", "text_button"):
        button_text = str(fields.get("button_text") or "").strip()
        if not button_text:
            raise ValueError("请填写签到按钮文字。")
        actions.append({"action": 3, "text": button_text})
    chat["actions"] = actions
    schedule_mode = fields.get("schedule_mode")
    if schedule_mode == "daily":
        try:
            at = time.fromisoformat(str(fields.get("daily_time") or ""))
        except ValueError as exc:
            raise ValueError("请填写有效的每日时间，例如 06:00。") from exc
        if at.second or at.microsecond or at.tzinfo:
            raise ValueError("每日时间请精确到分钟，例如 06:00。")
        result["sign_at"] = f"{at.minute} {at.hour} * * *"
    elif schedule_mode == "cron":
        expression = str(fields.get("cron") or "").strip()
        try:
            croniter(expression)
        except (CroniterBadCronError, ValueError, KeyError) as exc:
            raise ValueError("请填写有效的定时表达式。") from exc
        result["sign_at"] = expression
    elif schedule_mode != "interval":
        raise ValueError("请选择执行时间。")
    if SignConfigV3.load(result) is None:
        raise ValueError("配置校验失败，请检查机器人和动作内容。")
    return result


def validate_interval_settings(settings: dict) -> dict[str, int]:
    labels = {
        "interval_seconds": "签到间隔",
        "delay_seconds_min": "额外延迟下限",
        "delay_seconds_max": "额外延迟上限",
    }
    parsed = {}
    for key, label in labels.items():
        raw = settings.get(key)
        if isinstance(raw, bool):
            raise ValueError(f"{label}必须是整数秒。")
        try:
            number = int(raw)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"{label}必须是整数秒。") from exc
        if isinstance(raw, float) and raw != number:
            raise ValueError(f"{label}必须是整数秒。")
        if isinstance(raw, str) and str(number) != raw.strip():
            raise ValueError(f"{label}必须是整数秒。")
        parsed[key] = number
    if parsed["interval_seconds"] < 60:
        raise ValueError("签到间隔不能少于 60 秒。")
    if parsed["delay_seconds_min"] < 0:
        raise ValueError("额外延迟不能小于 0 秒。")
    if parsed["delay_seconds_max"] < parsed["delay_seconds_min"]:
        raise ValueError("额外延迟上限不能小于下限。")
    return parsed


class QuickSignerForm:
    def __init__(self):
        from nicegui import ui

        self._original: dict = {}
        self._supported = False
        self._schedule_mode = "daily"
        with ui.column().classes("quick-form w-full gap-5") as self.container:
            self.warning = ui.label(
                "这个任务包含复杂动作，请在高级配置中编辑动作。"
            ).classes("text-amber-800")
            self.warning.set_visibility(False)
            with ui.column().classes("w-full gap-5") as self.fields_container:
                with ui.element("div").classes("form-grid w-full"):
                    self.chat = (
                        ui.input("机器人/群组", placeholder="@chatuserfl_bot")
                        .props("outlined dense")
                        .classes("w-full")
                    )
                    self.action = (
                        ui.select(
                            ACTION_LABELS,
                            value="button",
                            label="动作",
                            on_change=lambda _: self._sync_visibility(),
                        )
                        .props("outlined dense")
                        .classes("w-full")
                    )
                    self.button = (
                        ui.input("按钮文字", value="立即签到")
                        .props("outlined dense")
                        .classes("w-full")
                    )
                    self.message = (
                        ui.input("消息内容").props("outlined dense").classes("w-full")
                    )
            with ui.column().classes("w-full gap-3") as self.schedule_container:
                ui.label("执行时间").classes("text-sm font-semibold")
                self.schedule = ui.toggle(
                    {
                        "daily": "每天定时",
                        "cron": "自定义时间",
                        "interval": "周期签到",
                    },
                    value="daily",
                    on_change=lambda _: self._sync_visibility(),
                ).props("no-caps unelevated")
                self.schedule_hint = ui.label(
                    "按高级配置时间会沿用 JSON 的 sign_at。选择每天定时或自定义时间"
                    "会更新 sign_at。周期签到按下方间隔执行。"
                ).classes("text-sm text-gray-500")
                self.schedule_hint.set_visibility(False)
                with ui.column().classes("w-full gap-3") as self.native_schedule:
                    self.daily = (
                        ui.input("每天执行时间", value="06:00")
                        .props("outlined dense type=time")
                        .classes("w-full")
                    )
                    self.cron = (
                        ui.input("定时表达式", value="0 6 * * *")
                        .props("outlined dense")
                        .classes("w-full")
                    )
                with ui.element("div").classes(
                    "form-grid interval-fields w-full"
                ) as self.interval_container:
                    self.interval = (
                        ui.number(
                            "签到间隔（秒）",
                            value=3600,
                            min=60,
                            step=1,
                            format="%d",
                        )
                        .props("outlined dense")
                        .classes("w-full")
                    )
                    self.minimum = (
                        ui.number(
                            "额外延迟下限（秒）",
                            value=60,
                            min=0,
                            step=1,
                            format="%d",
                        )
                        .props("outlined dense")
                        .classes("w-full")
                    )
                    self.maximum = (
                        ui.number(
                            "额外延迟上限（秒）",
                            value=120,
                            min=0,
                            step=1,
                            format="%d",
                        )
                        .props("outlined dense")
                        .classes("w-full")
                    )
        self._sync_visibility()

    def _sync_visibility(self):
        mode = self.schedule.value or "daily"
        self._schedule_mode = mode
        interval = mode == "interval"
        self.action.set_enabled(True)
        self.button.set_visibility(self.action.value in ("button", "text_button"))
        self.message.set_visibility(self.action.value in ("text", "text_button"))
        self.native_schedule.set_visibility(mode in {"daily", "cron"})
        self.interval_container.set_visibility(interval)
        self.daily.set_visibility(mode == "daily")
        self.cron.set_visibility(mode == "cron")

    def load(self, payload: dict, *, interval_settings: dict | None = None) -> bool:
        self._original = copy.deepcopy(payload)
        fields = decode_simple(payload)
        self._supported = fields is not None
        self.warning.set_visibility(not self._supported)
        self.fields_container.set_visibility(self._supported)
        if fields is not None:
            self.chat.value = fields["chat_id"]
            self.action.value = fields["action_mode"]
            self.button.value = fields["button_text"]
            self.message.value = fields["message_text"]
        schedule = decode_schedule(payload) or {
            "schedule_mode": "cron",
            "daily_time": "06:00",
            "cron": str(payload.get("sign_at") or ""),
        }
        self.daily.value = schedule["daily_time"]
        self.cron.value = schedule["cron"]
        if interval_settings is not None:
            parsed = validate_interval_settings(interval_settings)
            self.schedule.value = "interval"
            self.interval.value = parsed["interval_seconds"]
            self.minimum.value = parsed["delay_seconds_min"]
            self.maximum.value = parsed["delay_seconds_max"]
        else:
            self.schedule.value = schedule["schedule_mode"]
        self._schedule_mode = self.schedule.value
        self._sync_visibility()
        return self._supported

    def set_advanced_mode(self, advanced: bool):
        options = {
            "daily": "每天定时",
            "cron": "自定义时间",
            "interval": "周期签到",
        }
        current = self.schedule_mode()
        if advanced:
            options = {"config": "按高级配置时间", **options}
            current = "interval" if current == "interval" else "config"
        elif current == "config":
            schedule = decode_schedule(self._original)
            current = schedule["schedule_mode"] if schedule else "cron"
        self.schedule.options = options
        self.schedule.value = current
        self.schedule.update()
        self.fields_container.set_visibility(self._supported and not advanced)
        self.warning.set_visibility(not self._supported)
        self.schedule_hint.set_visibility(advanced)
        self._sync_visibility()

    def schedule_mode(self) -> str:
        return self.schedule.value or self._schedule_mode

    def payload(self) -> dict:
        if not self._supported:
            raise ValueError("这个任务包含复杂动作，请使用高级配置。")
        return build_simple(
            self._original,
            {
                "chat_id": self.chat.value,
                "action_mode": self.action.value,
                "button_text": self.button.value,
                "message_text": self.message.value,
                "schedule_mode": self.schedule.value,
                "daily_time": self.daily.value,
                "cron": self.cron.value,
            },
        )

    def interval_settings(self) -> dict[str, int] | None:
        if self.schedule_mode() != "interval":
            return None
        return validate_interval_settings(
            {
                "interval_seconds": self.interval.value,
                "delay_seconds_min": self.minimum.value,
                "delay_seconds_max": self.maximum.value,
            }
        )

    def apply_schedule(self, payload: dict) -> dict:
        """Apply the selected schedule without changing advanced task actions."""
        if self.schedule_mode() in {"config", "interval"}:
            return payload
        result = copy.deepcopy(payload)
        mode = self.schedule_mode()
        if mode == "daily":
            try:
                at = time.fromisoformat(str(self.daily.value or ""))
            except ValueError as exc:
                raise ValueError("请填写有效的每日时间，例如 06:00。") from exc
            if at.second or at.microsecond or at.tzinfo:
                raise ValueError("每日时间请精确到分钟，例如 06:00。")
            result["sign_at"] = f"{at.minute} {at.hour} * * *"
        elif mode == "cron":
            expression = str(self.cron.value or "").strip()
            try:
                croniter(expression)
            except (CroniterBadCronError, ValueError, KeyError) as exc:
                raise ValueError("请填写有效的定时表达式。") from exc
            result["sign_at"] = expression
        else:
            raise ValueError("请选择执行时间。")
        return result
