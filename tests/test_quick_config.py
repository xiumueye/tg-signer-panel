# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
import copy

import pytest

from tg_signer.webui.quick_config import (
    build_simple,
    decode_simple,
    validate_interval_settings,
)


@pytest.fixture
def payload():
    return {
        "chats": [
            {
                "chat_id": "@fixture_bot",
                "name": "Keep this chat name",
                "message_thread_id": 17,
                "delete_after": 25,
                "action_interval": 3,
                "actions": [{"action": 3, "text": "立即签到"}],
            }
        ],
        "sign_at": "0 * * * *",
        "random_seconds": 10,
        "sign_interval": 2,
    }


def test_button_config_has_no_implicit_start(payload):
    fields = decode_simple(payload)
    assert fields["action_mode"] == "button"
    assert fields["message_text"] == ""
    assert build_simple(payload, fields) == payload


def test_preserves_unedited_fields_and_original(payload):
    before = copy.deepcopy(payload)
    fields = decode_simple(payload)
    fields.update(chat_id=" -100123 ", button_text="签到", schedule_mode="interval")
    modified = build_simple(payload, fields)
    assert payload == before
    assert modified["chats"][0]["chat_id"] == -100123
    assert modified["chats"][0]["name"] == before["chats"][0]["name"]
    for key in ("message_thread_id", "delete_after", "action_interval"):
        assert modified["chats"][0][key] == before["chats"][0][key]
    for key in ("sign_at", "random_seconds", "sign_interval"):
        assert modified[key] == before[key]


@pytest.mark.parametrize(
    "actions",
    [
        [{"action": 1, "text": "签到"}],
        [{"action": 1, "text": "/start"}, {"action": 3, "text": "立即签到"}],
    ],
)
def test_supported_action_modes_roundtrip(payload, actions):
    payload["chats"][0]["actions"] = actions
    assert build_simple(payload, decode_simple(payload)) == payload


@pytest.mark.parametrize(
    "actions",
    [
        [],
        [{"action": 2, "dice": "🎲"}],
        [{"action": 3, "text": "签到"}, {"action": 1, "text": "/start"}],
        [{"action": 3, "text": "签到", "unexpected_behavior": True}],
    ],
)
def test_complex_actions_rejected_without_conversion(payload, actions):
    payload["chats"][0]["actions"] = actions
    before = copy.deepcopy(payload)
    assert decode_simple(payload) is None
    with pytest.raises(ValueError, match="高级配置"):
        build_simple(payload, {})
    assert payload == before


def test_multiple_targets_are_not_silently_dropped(payload):
    payload["chats"].append(copy.deepcopy(payload["chats"][0]))
    assert decode_simple(payload) is None


def test_daily_time_conversion(payload):
    fields = decode_simple(payload)
    fields.update(schedule_mode="daily", daily_time="07:05")
    changed = build_simple(payload, fields)
    assert changed["sign_at"] == "5 7 * * *"
    assert decode_simple(changed)["daily_time"] == "07:05"


def test_native_time_string_is_loaded_as_daily_time(payload):
    payload["sign_at"] = "06:30:00"
    fields = decode_simple(payload)
    assert fields["schedule_mode"] == "daily"
    assert fields["daily_time"] == "06:30"
    assert build_simple(payload, fields)["sign_at"] == "30 6 * * *"


@pytest.mark.parametrize("action_mode", ["text", "text_button"])
def test_interval_task_supports_all_quick_actions(payload, action_mode):
    fields = decode_simple(payload)
    fields.update(
        schedule_mode="interval", action_mode=action_mode, message_text="/start"
    )
    changed = build_simple(payload, fields)
    assert changed["sign_at"] == payload["sign_at"]
    assert decode_simple(changed)["action_mode"] == action_mode


@pytest.mark.parametrize(
    "updates,error",
    [
        ({"chat_id": ""}, "机器人"),
        ({"button_text": " "}, "按钮"),
        ({"action_mode": "text", "message_text": " "}, "消息"),
        ({"schedule_mode": "daily", "daily_time": "99:99"}, "每日时间"),
        ({"schedule_mode": "cron", "cron": "invalid"}, "定时表达式"),
    ],
)
def test_invalid_form_values_raise_actionable_errors(payload, updates, error):
    fields = decode_simple(payload)
    fields.update(updates)
    with pytest.raises(ValueError, match=error):
        build_simple(payload, fields)


def test_interval_defaults_are_exact_integer_seconds():
    assert validate_interval_settings(
        {
            "interval_seconds": 3600.0,
            "delay_seconds_min": 60,
            "delay_seconds_max": 120,
        }
    ) == {"interval_seconds": 3600, "delay_seconds_min": 60, "delay_seconds_max": 120}


@pytest.mark.parametrize(
    "updates",
    [
        {"interval_seconds": 59},
        {"interval_seconds": 3600.5},
        {"interval_seconds": True},
        {"interval_seconds": None},
        {"delay_seconds_min": -1},
        {"delay_seconds_max": 59},
        {"delay_seconds_max": "120.5"},
    ],
)
def test_invalid_interval_settings_rejected(updates):
    values = {
        "interval_seconds": 3600,
        "delay_seconds_min": 60,
        "delay_seconds_max": 120,
    }
    values.update(updates)
    with pytest.raises(ValueError):
        validate_interval_settings(values)


def test_quick_form_switches_between_all_schedule_modes(payload):
    from tg_signer.webui.quick_config import QuickSignerForm

    payload["sign_at"] = "5 6 * * *"
    form = QuickSignerForm()
    assert form.load(payload)
    assert form.schedule_mode() == "daily"
    form.schedule.set_value("interval")
    form.interval.set_value(7200)
    form.minimum.set_value(30)
    form.maximum.set_value(60)
    assert form.interval_settings() == {
        "interval_seconds": 7200,
        "delay_seconds_min": 30,
        "delay_seconds_max": 60,
    }
    assert form.payload()["sign_at"] == "5 6 * * *"
    form.schedule.set_value("cron")
    form.cron.set_value("15 8 * * 1")
    assert form.interval_settings() is None
    assert form.payload()["sign_at"] == "15 8 * * 1"


def test_quick_form_can_leave_interval_mode_without_losing_other_fields(payload):
    from tg_signer.webui.quick_config import QuickSignerForm

    form = QuickSignerForm()
    assert form.load(
        payload,
        interval_settings={
            "interval_seconds": 1800,
            "delay_seconds_min": 0,
            "delay_seconds_max": 30,
        },
    )
    assert form.schedule_mode() == "interval"
    assert form.interval_settings()["interval_seconds"] == 1800
    form.schedule.set_value("daily")
    form.daily.set_value("07:20")
    assert form.interval_settings() is None
    changed = form.payload()
    assert changed["sign_at"] == "20 7 * * *"
    assert changed["chats"][0]["actions"] == payload["chats"][0]["actions"]


def test_complex_schedule_controls_preserve_advanced_json_when_selected(payload):
    from tg_signer.webui.quick_config import QuickSignerForm

    payload["chats"].append(copy.deepcopy(payload["chats"][0]))
    form = QuickSignerForm()
    assert not form.load(payload)
    form.set_advanced_mode(True)
    assert form.schedule_mode() == "config"
    assert form.schedule_container.visible
    assert not form.fields_container.visible
    edited = copy.deepcopy(payload)
    edited["sign_at"] = "15 8 * * 1-5"
    assert form.apply_schedule(edited) == edited
    assert form.interval_settings() is None

    form.schedule.set_value("daily")
    form.daily.set_value("09:20")
    changed = form.apply_schedule(edited)
    assert changed["sign_at"] == "20 9 * * *"
    assert changed["chats"] == payload["chats"]
    assert edited["sign_at"] == "15 8 * * 1-5"

    form.schedule.set_value("interval")
    form.interval.set_value(1800)
    form.minimum.set_value(0)
    form.maximum.set_value(0)
    assert form.apply_schedule(edited) == edited
    assert form.interval_settings()["interval_seconds"] == 1800


@pytest.mark.parametrize(
    "mode,value,error",
    [("daily", "99:99", "每日时间"), ("cron", "invalid", "定时表达式")],
)
def test_advanced_schedule_controls_validate_changed_times(payload, mode, value, error):
    from tg_signer.webui.quick_config import QuickSignerForm

    form = QuickSignerForm()
    form.load(payload)
    form.set_advanced_mode(True)
    form.schedule.set_value(mode)
    if mode == "daily":
        form.daily.set_value(value)
    else:
        form.cron.set_value(value)
    with pytest.raises(ValueError, match=error):
        form.apply_schedule(payload)
