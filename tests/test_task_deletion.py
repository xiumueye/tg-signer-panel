# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
"""Verify atomic config writes and task deletion without contacting Telegram."""

import asyncio
import copy
import inspect
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

from tg_signer import runtime_schedule as schedule
from tg_signer.webui import data


@pytest.fixture
def dashboard(tmp_path, monkeypatch):
    monkeypatch.setenv("TG_SIGNER_WORKDIR", str(tmp_path))
    from tg_signer.webui import app as module

    monkeypatch.setattr(module.state, "workdir", tmp_path)
    return module


@pytest.fixture
def workdir(tmp_path, dashboard):
    data.save_config(
        "signer", "ordinary", copy.deepcopy(dashboard.SIGNER_TEMPLATE), tmp_path
    )
    return tmp_path


@pytest.fixture
def ui_container(dashboard):
    container = dashboard.ui.column()
    yield container
    container.delete()


def test_config_replacement_exposes_only_complete_json(workdir, dashboard, monkeypatch):
    config_file = workdir / "signs" / "ordinary" / "config.json"
    previous = config_file.read_bytes()
    replacement = data.os.replace
    observed = []

    def replace(source, target):
        assert Path(source).parent == config_file.parent
        assert Path(target) == config_file
        assert config_file.read_bytes() == previous
        observed.append(json.loads(Path(source).read_text(encoding="utf-8")))
        replacement(source, target)

    monkeypatch.setattr(data.os, "replace", replace)
    changed = copy.deepcopy(dashboard.SIGNER_TEMPLATE)
    changed["sign_at"] = "30 8 * * *"
    data.save_config("signer", "ordinary", changed, workdir)
    assert observed[0]["sign_at"] == "30 8 * * *"
    assert json.loads(config_file.read_text(encoding="utf-8")) == observed[0]
    assert not list(config_file.parent.glob(".config-*.tmp"))


def test_failed_config_replacement_preserves_old_config(
    workdir, dashboard, monkeypatch
):
    config_file = workdir / "signs" / "ordinary" / "config.json"
    previous = config_file.read_bytes()
    monkeypatch.setattr(data.os, "replace", Mock(side_effect=OSError("fixture")))
    changed = copy.deepcopy(dashboard.SIGNER_TEMPLATE)
    changed["sign_at"] = "30 8 * * *"
    with pytest.raises(OSError, match="fixture"):
        data.save_config("signer", "ordinary", changed, workdir)
    assert config_file.read_bytes() == previous
    assert not list(config_file.parent.glob(".config-*.tmp"))


@pytest.mark.asyncio
async def test_deletion_waits_for_worker_then_cleans_state_under_lock(
    workdir, dashboard, monkeypatch
):
    task_name = "ordinary"
    config_file = workdir / "signs" / task_name / "config.json"
    status_file = schedule.task_status_path(workdir, task_name)
    status_file.write_text(
        json.dumps({"task": task_name, "phase": "running"}), encoding="utf-8"
    )
    schedule.save_account_settings(
        workdir, task_name, {"mode": "selected", "accounts": ["my_account"]}
    )
    schedule.save_interval_settings(workdir, task_name, {"interval_seconds": 900})
    schedule.request_run_now(workdir, task_name)
    record = config_file.parent / "123" / "data.sqlite3"
    record.parent.mkdir()
    record.write_bytes(b"fixture record")
    cleanup = dashboard.delete_task_state
    observed = []

    def cleanup_while_locked(directory, name):
        assert schedule.hourly_runner_active(directory, name)
        observed.append(json.loads(status_file.read_text(encoding="utf-8")))
        cleanup(directory, name)

    monkeypatch.setattr(dashboard, "delete_task_state", cleanup_while_locked)
    with schedule.hourly_runner_lock(workdir, task_name) as acquired:
        assert acquired
        deletion = asyncio.create_task(dashboard.delete_signer_task(workdir, task_name))
        await asyncio.sleep(0)
        assert not deletion.done()
        assert not config_file.exists()
        assert schedule.task_paused(workdir, task_name)
        assert not schedule.run_request_path(workdir, task_name).exists()
        assert status_file.exists()
        status_file.write_text(
            json.dumps({"task": task_name, "phase": "stopped"}), encoding="utf-8"
        )
    await deletion
    assert observed == [{"task": task_name, "phase": "stopped"}]
    assert not status_file.exists()
    assert not schedule.account_settings_path(workdir, task_name).exists()
    assert not schedule.runtime_settings_path(workdir, task_name).exists()
    assert not schedule.task_control_path(workdir, task_name).exists()
    assert schedule.runner_lock_path(workdir, task_name).exists()
    assert record.read_bytes() == b"fixture record"


@pytest.mark.asyncio
async def test_deletion_timeout_retains_paused_state_for_active_worker(
    workdir, dashboard, monkeypatch
):
    task_name = "ordinary"
    status_file = schedule.task_status_path(workdir, task_name)
    status_file.write_text(
        json.dumps({"task": task_name, "phase": "running"}), encoding="utf-8"
    )
    monkeypatch.setattr(dashboard, "TASK_DELETE_TIMEOUT_SECONDS", 0)
    with schedule.hourly_runner_lock(workdir, task_name) as acquired:
        assert acquired
        with pytest.raises(TimeoutError, match="运行状态暂时保留"):
            await dashboard.delete_signer_task(workdir, task_name)
    assert not (workdir / "signs" / task_name / "config.json").exists()
    assert status_file.exists()
    assert schedule.task_paused(workdir, task_name)


@pytest.mark.asyncio
async def test_missing_task_deletion_creates_no_new_state(workdir, dashboard):
    with pytest.raises(FileNotFoundError):
        await dashboard.delete_signer_task(workdir, "missing")
    assert not (workdir / "signs" / "missing").exists()


@pytest.mark.asyncio
async def test_task_list_delete_callback_awaits_operation(dashboard, ui_container):
    block = object.__new__(dashboard.TaskListBlock)
    block.delete_task = AsyncMock()
    original_button = dashboard.ui.button
    with ui_container:
        with patch.object(dashboard.ui, "button", wraps=original_button) as buttons:
            block.confirm_delete("ordinary")
        handler = next(
            call.kwargs["on_click"]
            for call in buttons.call_args_list
            if call.args == ("删除",)
        )
        assert inspect.iscoroutinefunction(handler)
        await handler()
    block.delete_task.assert_awaited_once()
    assert block.delete_task.await_args.args[0] == "ordinary"


@pytest.mark.asyncio
async def test_base_delete_callback_awaits_operation(dashboard, ui_container):
    block = object.__new__(dashboard.BaseConfigBlock)
    block.select = SimpleNamespace(value="ordinary")
    block.name_input = SimpleNamespace(value="ordinary")
    block.delete_current = AsyncMock(return_value=True)
    original_button = dashboard.ui.button
    with ui_container:
        with patch.object(dashboard.ui, "button", wraps=original_button) as buttons:
            block.confirm_delete()
        handler = next(
            call.kwargs["on_click"]
            for call in buttons.call_args_list
            if call.args == ("删除",)
        )
        assert inspect.iscoroutinefunction(handler)
        await handler()
    block.delete_current.assert_awaited_once()


@pytest.mark.asyncio
async def test_task_list_reports_timeout_without_success(
    workdir, dashboard, monkeypatch
):
    block = object.__new__(dashboard.TaskListBlock)
    block.refresh = Mock()
    dialog = SimpleNamespace(close=Mock())
    failure = TimeoutError("fixture timeout")
    monkeypatch.setattr(dashboard, "delete_signer_task", AsyncMock(side_effect=failure))
    notify = Mock()
    monkeypatch.setattr(dashboard.ui, "notify", notify)
    await block.delete_task("ordinary", dialog)
    dialog.close.assert_not_called()
    assert not any(
        call.kwargs.get("type") == "positive" for call in notify.call_args_list
    )
    assert any("fixture timeout" in call.args[0] for call in notify.call_args_list)


def test_new_task_publishes_config_after_account_and_interval_settings(
    dashboard, monkeypatch, tmp_path
):
    original_save = dashboard.save_config
    published = []

    def publish(kind, name, payload, workdir):
        assert not (workdir / "signs" / name / "config.json").exists()
        assert schedule.load_account_settings(workdir, name) == {
            "mode": "selected",
            "accounts": ["second"],
        }
        assert schedule.load_optional_interval_settings(workdir, name) == {
            "interval_seconds": 900,
            "delay_seconds_min": 0,
            "delay_seconds_max": 30,
        }
        published.append(name)
        return original_save(kind, name, payload, workdir)

    monkeypatch.setattr(dashboard, "save_config", publish)
    with patch.object(dashboard.ui, "timer"), patch.object(dashboard.ui, "notify"):
        block = dashboard.TaskListBlock()
        block.open_new()
        editor = block.editor_block
        editor.name_input.value = "new_interval"
        editor.account_selector.accounts.set_options(["second"], value=["second"])
        editor.quick.schedule.set_value("interval")
        editor.quick.interval.set_value(900)
        editor.quick.minimum.set_value(0)
        editor.quick.maximum.set_value(30)
        assert editor.save_current()
    assert published == ["new_interval"]
    assert (tmp_path / "signs" / "new_interval" / "config.json").exists()


def test_invalid_new_task_does_not_write_sidecars(dashboard, tmp_path):
    with patch.object(dashboard.ui, "timer"), patch.object(dashboard.ui, "notify"):
        block = dashboard.TaskListBlock()
        block.open_new()
        editor = block.editor_block
        editor.name_input.value = "invalid_new"
        editor.mode.set_value("advanced")
        dashboard.BaseConfigBlock.set_payload(editor, {"chats": "invalid"})
        assert not editor.save_current()
    assert not (tmp_path / "signs" / "invalid_new").exists()
