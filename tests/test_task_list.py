# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
from copy import deepcopy
from types import SimpleNamespace

import pytest

from tg_signer.webui.task_list import (
    build_account_rows,
    build_run_history,
    build_task_row,
)


@pytest.fixture
def payload():
    return {
        "chats": [
            {
                "chat_id": "@fixture_bot",
                "actions": [{"action": 3, "text": "立即签到"}],
            }
        ],
        "sign_at": "0 * * * *",
        "random_seconds": 0,
    }


@pytest.fixture
def runtime():
    return {
        "task": "hourly_fixture",
        "phase": "waiting",
        "last_attempt_at": "2026-12-07T12:10:44+08:00",
        "last_callback_at": "2026-12-07T12:10:47+08:00",
        "next_run_at": "2026-12-07T13:12:31+08:00",
        "bot_reply": "签到成功",
    }


def test_hourly_row_uses_saved_runtime_and_human_interval(payload, runtime):
    before = deepcopy((payload, runtime))
    row = build_task_row(
        "hourly_fixture",
        payload,
        runtime,
        interval_settings={
            "interval_seconds": 3600,
            "delay_seconds_min": 60,
            "delay_seconds_max": 120,
        },
    )
    assert row["status"] == "等待中"
    assert row["status_tone"] == "positive"
    assert row["schedule"] == "每 1 小时"
    assert row["schedule_detail"] == "延迟 1-2 分钟"
    assert row["last_run"] == "2026-12-07 12:10:47"
    assert row["next_run_date"] == "2026-12-07"
    assert row["next_run_time"] == "13:12:31"
    assert row["action"] == "点击：立即签到"
    assert row["result"] == "签到成功"
    assert (payload, runtime) == before


def test_unrelated_runtime_cannot_mark_another_task_running(payload, runtime):
    row = build_task_row("ordinary", payload, runtime)
    assert row["status"] == "未启动"
    assert row["status_tone"] == "neutral"
    assert row["last_run"] == row["next_run"] == "—"
    assert row["result"] == "—"


def test_no_runtime_does_not_invent_schedule_or_success(payload):
    row = build_task_row("ordinary", payload)
    assert row["status_key"] == "idle"
    assert row["next_run"] == "—"
    assert row["schedule"] == "0 * * * *"
    assert row["result"] == "—"


@pytest.mark.parametrize(
    ("phase", "status", "tone"),
    [
        ("running", "运行中", "info"),
        ("connecting", "连接中", "info"),
        ("waiting_account", "等待账号空闲", "info"),
        ("failed", "执行失败", "negative"),
        ("stopped", "已停止", "neutral"),
        ("stopping", "停止中", "warning"),
        ("paused", "已暂停", "neutral"),
        ("pausing", "暂停中", "warning"),
        ("future_phase", "状态未知", "warning"),
    ],
)
def test_runtime_phase_mapping(payload, runtime, phase, status, tone):
    runtime.update(phase=phase)
    row = build_task_row("hourly_fixture", payload, runtime)
    assert row["status"] == status
    assert row["status_tone"] == tone


def test_failed_status_and_error_win_over_previous_success(payload, runtime):
    runtime.update(phase="failed", last_error="连接失败")
    row = build_task_row("hourly_fixture", payload, runtime)
    assert row["status"] == "执行失败"
    assert row["result"] == "连接失败"


def test_invalid_timestamps_are_safe_placeholders(payload, runtime):
    runtime.update(last_attempt_at="bad", last_callback_at=None, next_run_at=7)
    row = build_task_row("hourly_fixture", payload, runtime)
    assert row["last_run"] == row["next_run"] == "—"
    assert row["last_run_time"] == row["next_run_time"] == ""


def test_out_of_range_time_and_corrupt_phase_are_safe(payload, runtime):
    runtime.update(phase=[], next_run_at="9999-12-31T23:59:59-12:00")
    row = build_task_row("hourly_fixture", payload, runtime)
    assert row["status"] == "状态未知"
    assert row["next_run"] == "—"


def test_timestamps_display_in_shanghai_time(payload, runtime):
    runtime["next_run_at"] = "2026-12-07T05:12:31Z"
    row = build_task_row("hourly_fixture", payload, runtime)
    assert row["next_run"] == "2026-12-07 13:12:31"


def test_records_show_last_run_without_claiming_active_status(payload):
    records = [
        SimpleNamespace(task="other", records=[("2099-01-01", "09:00:00")]),
        SimpleNamespace(task="ordinary", records=[("2026-12-05", "06:00:00")]),
        SimpleNamespace(task="ordinary", records=[("2026-12-06", "07:20:00")]),
    ]
    row = build_task_row("ordinary", payload, records=records)
    assert row["last_run"] == "2026-12-06 07:20:00"
    assert row["status"] == "未启动"
    assert row["next_run"] == "—"


def test_simple_record_pairs_are_supported(payload):
    row = build_task_row(
        "ordinary",
        payload,
        records=[("invalid", "oops"), ("2026-12-06", "07:20:00")],
    )
    assert row["last_run_date"] == "2026-12-06"


@pytest.mark.parametrize("rule", ["0 6 * * *", "06:00:00", "06:00"])
def test_daily_schedule_is_readable(payload, rule):
    payload["sign_at"] = rule
    row = build_task_row("ordinary", payload)
    assert row["schedule"] == "每天 06:00"


def test_complex_actions_and_all_targets_remain_searchable(payload):
    payload["chats"][0]["actions"].append({"action": 1, "text": "领取奖励"})
    payload["chats"].append(
        {"chat_id": -100123, "actions": [{"action": 5}, {"action": 4}]}
    )
    row = build_task_row("Mixed_Task", payload)
    assert row["target"] == "@fixture_bot、-100123"
    assert row["action"] == "2 个目标 · 4 个动作"
    for value in (
        "mixed_task",
        "@fixture_bot",
        "-100123",
        "立即签到",
        "领取奖励",
        "计算题回复",
        "识图选择",
    ):
        assert value in row["search_text"]
    assert "点击：立即签到 → 发送：领取奖励" in row["action_detail"]


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        {"chats": []},
        {"chats": [None]},
        {"chats": [{"chat_id": "@bot", "actions": []}]},
    ],
)
def test_bad_configuration_is_a_stable_error_row(bad):
    row = build_task_row("broken", bad)
    assert row["name"] == "broken"
    assert row["status"] == "配置异常"
    assert row["task_error"]
    assert row["status_tone"] == "negative"
    assert row["result"] != "—"


def test_explicit_load_error_overrides_saved_success(payload, runtime):
    row = build_task_row("hourly_fixture", payload, runtime, error="无法加载配置")
    assert row["status"] == "配置异常"
    assert row["result"] == "无法加载配置"


def test_invalid_interval_is_visible_instead_of_crashing(payload):
    row = build_task_row(
        "hourly_fixture", payload, interval_settings={"interval_seconds": 1}
    )
    assert row["task_error"]
    assert row["status"] == "配置异常"


def test_no_delay_and_daily_jitter_are_readable(payload):
    row = build_task_row(
        "hourly_fixture",
        payload,
        interval_settings={
            "interval_seconds": 90,
            "delay_seconds_min": 0,
            "delay_seconds_max": 0,
        },
    )
    assert row["schedule"] == "每 90 秒"
    assert row["schedule_detail"] == "无额外延迟"
    payload["random_seconds"] = 30
    assert build_task_row("ordinary", payload)["schedule_detail"] == "随机延迟 0-30 秒"


def test_multi_account_summary_does_not_show_last_accounts_result_as_everyones(payload):
    runtime = {
        "task": "hourly_fixture",
        "phase": "waiting",
        "bot_reply": "stale shared reply",
        "selected_accounts": ["first", "second"],
        "accounts": {
            "first": {
                "phase": "waiting",
                "bot_reports_success": True,
                "bot_reply": "first success",
                "completed_at": "2026-12-10T08:00:00+08:00",
                "next_run_at": "2026-12-10T09:01:00+08:00",
            },
            "second": {
                "phase": "failed",
                "last_error": "second offline",
                "next_run_at": "2026-12-10T09:02:00+08:00",
            },
        },
    }
    row = build_task_row("hourly_fixture", payload, runtime)
    assert row["result"] == "2 个账号 · 成功 1 · 失败 1"
    assert row["next_run"] == "2026-12-10 09:01:00"
    details = build_account_rows(runtime, ["first", "second"])
    assert details[0]["result"] == "first success"
    assert details[0]["completed"] == "2026-12-10 08:00:00"
    assert details[1]["result"] == "second offline"


def test_history_merges_only_requested_accounts_and_preserves_results():
    runtime = {
        "accounts": {
            "first": {
                "history": [
                    {
                        "outcome": "success",
                        "bot_reply": "first success",
                        "completed_at": "2026-12-10T08:00:00+08:00",
                        "next_run_at": "2026-12-10T09:01:00+08:00",
                    }
                ]
            },
            "second": {
                "history": [
                    {
                        "outcome": "failed",
                        "last_error": "second offline",
                        "completed_at": "2026-12-10T08:01:00+08:00",
                    }
                ]
            },
        }
    }
    before = deepcopy(runtime)
    rows = build_run_history(runtime, ["first", "second"], {"first": "甲账号"})
    assert [row["account"] for row in rows] == ["second", "first"]
    assert rows[0]["result"] == "second offline"
    assert rows[1]["label"] == "甲账号"
    assert rows[1]["next_run_time"] == "09:01:00"
    assert len(build_run_history(runtime, ["first"])) == 1
    assert runtime == before


def test_legacy_last_result_is_visible_without_inventing_success():
    runtime = {
        "accounts": {
            "first": {
                "completed_at": "2026-12-10T08:00:00+08:00",
                "callback_acknowledged": True,
                "bot_reply": "请稍后再试",
            }
        }
    }
    rows = build_run_history(runtime, ["first"])
    assert rows[0]["outcome"] == "unconfirmed"
    assert rows[0]["result"] == "请稍后再试"


def test_running_account_keeps_last_completed_result_visible():
    runtime = {
        "accounts": {
            "first": {
                "phase": "connecting",
                "bot_reply": "",
                "bot_reports_success": False,
                "last_result": {"outcome": "success", "bot_reply": "previous success"},
            }
        }
    }
    row = build_account_rows(runtime, ["first"])[0]
    assert row["status"] == "连接中"
    assert row["result"] == "previous success"
    assert row["result_label"] == "签到成功"
