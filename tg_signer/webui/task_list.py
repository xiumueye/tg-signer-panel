# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
"""Build task-table display rows without touching configuration or the network."""

from collections.abc import Mapping
from datetime import datetime, time, timedelta, timezone

from tg_signer.runtime_schedule import ACTIVE_PHASES, validate_interval_settings

EMPTY = "—"
DISPLAY_TZ = timezone(timedelta(hours=8))
PHASES = {
    "waiting": ("等待中", "positive", "schedule"),
    "running": ("运行中", "info", "sync"),
    "connecting": ("连接中", "info", "sync"),
    "waiting_account": ("等待账号空闲", "info", "hourglass_empty"),
    "clicking": ("签到中", "info", "sync"),
    "callback_acknowledged": ("正在收尾", "info", "sync"),
    "failed": ("执行失败", "negative", "error_outline"),
    "partial": ("部分账号失败", "warning", "error_outline"),
    "no_accounts": ("等待账号登录", "neutral", "person_add_alt"),
    "stopped": ("已停止", "neutral", "pause_circle_outline"),
    "stopping": ("停止中", "warning", "pause_circle_outline"),
    "paused": ("已暂停", "neutral", "pause"),
    "pausing": ("暂停中", "warning", "pause"),
}
ACTION_NAMES = {
    1: "发送",
    2: "掷骰子",
    3: "点击",
    4: "识图选择",
    5: "计算题回复",
}


def _timestamp(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=DISPLAY_TZ)
    try:
        return parsed.astimezone(DISPLAY_TZ)
    except (OverflowError, ValueError):
        return None


def _put_time(row, field, value):
    row[field] = value.strftime("%Y-%m-%d %H:%M:%S") if value else EMPTY
    row[f"{field}_date"] = value.strftime("%Y-%m-%d") if value else EMPTY
    row[f"{field}_time"] = value.strftime("%H:%M:%S") if value else ""


def _latest_record(task_name, records):
    timestamps = []
    for group in records or []:
        if isinstance(group, (tuple, list)) and len(group) == 2:
            pairs = [group]
        else:
            getter = (
                group.get
                if isinstance(group, Mapping)
                else lambda key, current_group=group: getattr(current_group, key, None)
            )
            if (getter("task") or getter("task_name")) != task_name:
                continue
            pairs = getter("records") or []
            if isinstance(pairs, Mapping):
                pairs = pairs.items()
        for pair in pairs:
            if not isinstance(pair, (tuple, list)) or len(pair) != 2:
                continue
            date, clock = pair
            value = _timestamp(clock)
            if value is None:
                value = _timestamp(f"{date}T{clock}")
            if value is not None:
                timestamps.append(value)
    return max(timestamps, default=None)


def _seconds(value):
    if value % 3600 == 0 and value:
        return f"{value // 3600} 小时"
    if value % 60 == 0 and value:
        return f"{value // 60} 分钟"
    return f"{value} 秒"


def _delay(minimum, maximum):
    if minimum == maximum:
        return "无额外延迟" if not minimum else f"延迟 {_seconds(minimum)}"
    for unit, label in ((3600, "小时"), (60, "分钟"), (1, "秒")):
        if minimum % unit == 0 and maximum % unit == 0:
            return f"延迟 {minimum // unit}-{maximum // unit} {label}"


def _schedule(payload, interval_settings):
    if interval_settings is not None:
        settings = validate_interval_settings(interval_settings)
        return (
            f"每 {_seconds(settings['interval_seconds'])}",
            _delay(settings["delay_seconds_min"], settings["delay_seconds_max"]),
        )
    rule = str(payload.get("sign_at") or "").strip()
    if not rule:
        raise ValueError("缺少签到规则")
    parts = rule.split()
    if (
        len(parts) == 5
        and all(part.isdigit() for part in parts[:2])
        and parts[2:] == ["*", "*", "*"]
        and 0 <= int(parts[0]) <= 59
        and 0 <= int(parts[1]) <= 23
    ):
        schedule = f"每天 {int(parts[1]):02d}:{int(parts[0]):02d}"
    else:
        try:
            schedule = f"每天 {time.fromisoformat(rule).strftime('%H:%M')}"
        except ValueError:
            schedule = rule
    jitter = payload.get("random_seconds", 0)
    detail = f"随机延迟 0-{jitter} 秒" if jitter else ""
    return schedule, detail


def build_task_row(
    task_name, payload, runtime=None, interval_settings=None, records=None, error=None
):
    """Summarize supplied data; an unrelated runtime never marks a task active."""
    row = {
        "name": task_name,
        "target": EMPTY,
        "action": EMPTY,
        "action_detail": "",
        "status": "未启动",
        "status_key": "idle",
        "status_tone": "neutral",
        "status_icon": "radio_button_unchecked",
        "schedule": EMPTY,
        "schedule_detail": "",
        "result": EMPTY,
        "task_error": False,
        "paused": False,
    }
    matched = (
        runtime
        if isinstance(runtime, Mapping) and runtime.get("task") == task_name
        else {}
    )
    latest = _latest_record(task_name, records)
    attempts = [
        parsed
        for key in ("last_attempt_at", "last_callback_at")
        if (parsed := _timestamp(matched.get(key))) is not None
    ]
    _put_time(row, "last_run", max(attempts, default=latest))
    _put_time(row, "next_run", _timestamp(matched.get("next_run_at")))
    if matched:
        row["paused"] = bool(matched.get("paused"))
        phase = matched.get("phase")
        if not isinstance(phase, str):
            phase = "unknown"
        row["status_key"] = phase or "unknown"
        row["status"], row["status_tone"], row["status_icon"] = PHASES.get(
            phase, ("状态未知", "warning", "help_outline")
        )
        row["result"] = str(
            matched.get("last_error") or matched.get("bot_reply") or EMPTY
        )
        if matched.get("accounts"):
            accounts = matched.get("selected_accounts", list(matched["accounts"]))
            details = build_account_rows(matched, accounts)
            row["result"] = account_summary(details)
            last_runs = [_timestamp(item["last_run"]) for item in details]
            next_runs = [_timestamp(item["next_run"]) for item in details]
            _put_time(row, "last_run", max(filter(None, last_runs), default=None))
            _put_time(row, "next_run", min(filter(None, next_runs), default=None))
    try:
        if error:
            raise ValueError(str(error))
        chats = payload.get("chats") if isinstance(payload, Mapping) else None
        if not isinstance(chats, list) or not chats:
            raise ValueError("任务缺少有效的签到目标")
        targets, summaries, total_actions = [], [], 0
        for chat in chats:
            if not isinstance(chat, Mapping) or chat.get("chat_id") is None:
                raise ValueError("任务包含无效的签到目标")
            target = str(chat["chat_id"])
            actions = chat.get("actions")
            if not isinstance(actions, list) or not actions:
                raise ValueError("任务缺少签到动作")
            labels = []
            for action in actions:
                if not isinstance(action, Mapping) or "action" not in action:
                    raise ValueError("任务包含无效的签到动作")
                kind = action["action"]
                label = ACTION_NAMES.get(kind, f"动作 {kind}")
                text = action.get("text") or action.get("dice")
                labels.append(f"{label}：{text}" if text else label)
            targets.append(target)
            summaries.append(f"{target} · {' → '.join(labels)}")
            total_actions += len(actions)
        row["target"] = "、".join(targets)
        row["action_detail"] = "；".join(summaries)
        row["action"] = (
            summaries[0].split(" · ", 1)[1]
            if len(chats) == 1
            else f"{len(chats)} 个目标 · {total_actions} 个动作"
        )
        row["schedule"], row["schedule_detail"] = _schedule(payload, interval_settings)
    except (TypeError, ValueError) as exc:
        row.update(
            status="配置异常",
            status_key="invalid",
            status_tone="negative",
            status_icon="error_outline",
            result=str(exc),
            task_error=True,
        )
    row["search_text"] = " ".join(
        str(row[key])
        for key in ("name", "target", "action", "action_detail", "status", "schedule")
    ).lower()
    return row


def build_account_rows(runtime, accounts, labels=None):
    labels = labels or {}
    rows = []
    for account in accounts:
        saved = runtime.get("accounts", {}).get(account, {})
        phase = saved.get("phase")
        display_phase = (
            "paused" if runtime.get("paused") and phase not in ACTIVE_PHASES else phase
        )
        status, tone, icon = PHASES.get(display_phase, ("未运行", "neutral", "person"))
        result = saved
        if phase in {
            "waiting_account",
            "connecting",
            "running",
            "clicking",
            "callback_acknowledged",
        } and saved.get("last_result"):
            result = saved["last_result"]
        outcome = (
            "failed"
            if result.get("last_error")
            else "success"
            if result.get("bot_reports_success") or result.get("outcome") == "success"
            else "unconfirmed"
            if result.get("callback_acknowledged")
            or result.get("outcome") == "unconfirmed"
            else "pending"
        )
        row = {
            "account": account,
            "label": labels.get(account, account),
            "status": status,
            "status_key": display_phase,
            "status_tone": tone,
            "status_icon": icon,
            "outcome": outcome,
            "result_label": {
                "success": "签到成功",
                "failed": "执行失败",
                "unconfirmed": "未确认成功",
                "pending": "尚未运行",
            }[outcome],
            "result": str(result.get("last_error") or result.get("bot_reply") or EMPTY),
        }
        _put_time(row, "last_run", _timestamp(saved.get("last_attempt_at")))
        _put_time(row, "completed", _timestamp(saved.get("completed_at")))
        _put_time(row, "last_success", _timestamp(saved.get("last_success_at")))
        _put_time(row, "next_run", _timestamp(saved.get("next_run_at")))
        rows.append(row)
    return rows


def account_summary(rows):
    counts = {
        outcome: sum(row["outcome"] == outcome for row in rows)
        for outcome in ("success", "failed", "unconfirmed", "pending")
    }
    labels = {
        "success": "成功",
        "failed": "失败",
        "unconfirmed": "未确认",
        "pending": "未运行",
    }
    parts = [f"{labels[key]} {count}" for key, count in counts.items() if count]
    return f"{len(rows)} 个账号 · " + " · ".join(parts) if rows else "暂无账号"


def build_run_history(runtime, accounts, labels=None):
    """Read bounded per-account attempts, retaining a legacy latest result."""
    labels = labels or {}
    rows = []
    for account in accounts:
        saved = runtime.get("accounts", {}).get(account, {})
        history = saved.get("history", [])
        if not history and (saved.get("completed_at") or saved.get("last_callback_at")):
            history = [
                {
                    "completed_at": saved.get("completed_at")
                    or saved.get("last_callback_at"),
                    "started_at": saved.get("last_attempt_at"),
                    "next_run_at": saved.get("next_run_at"),
                    "outcome": (
                        "failed"
                        if saved.get("last_error")
                        else "success"
                        if saved.get("bot_reports_success")
                        else "unconfirmed"
                    ),
                    "bot_reply": saved.get("bot_reply"),
                    "last_error": saved.get("last_error"),
                }
            ]
        for index, entry in enumerate(history):
            outcome = entry.get("outcome", "unconfirmed")
            title, tone, icon = {
                "success": ("签到成功", "positive", "check_circle"),
                "failed": ("执行失败", "negative", "error_outline"),
            }.get(outcome, ("未确认成功", "warning", "help_outline"))
            row = {
                "id": f"{account}:{index}",
                "account": account,
                "label": labels.get(account, account),
                "outcome": outcome,
                "status": title,
                "status_tone": tone,
                "status_icon": icon,
                "result": str(
                    entry.get("last_error")
                    or entry.get("bot_reply")
                    or "机器人未返回签到成功确认"
                ),
            }
            _put_time(row, "completed", _timestamp(entry.get("completed_at")))
            _put_time(row, "started", _timestamp(entry.get("started_at")))
            _put_time(row, "next_run", _timestamp(entry.get("next_run_at")))
            rows.append(row)
    return sorted(rows, key=lambda row: row["completed"], reverse=True)
