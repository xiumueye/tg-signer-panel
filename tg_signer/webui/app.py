# Modified for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
import asyncio
import copy
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict

from nicegui import app, ui
from pydantic import TypeAdapter

from tg_signer.runtime_schedule import (
    ACTIVE_PHASES,
    delete_interval_settings,
    delete_task_state,
    hourly_runner_active,
    hourly_runner_lock,
    list_saved_accounts,
    load_account_settings,
    load_optional_interval_settings,
    load_runtime_status,
    request_run_now,
    run_request_path,
    save_account_settings,
    save_interval_settings,
    scheduler_active,
    set_task_paused,
    task_paused,
    validate_task_name,
)
from tg_signer.webui.data import (
    CONFIG_META,
    DEFAULT_LOG_FILE,
    DEFAULT_WORKDIR,
    LOG_DIR,
    ConfigKind,
    account_labels,
    delete_config,
    get_workdir,
    list_log_files,
    list_task_names,
    load_config,
    load_logs,
    load_sign_records,
    load_user_infos,
    save_config,
)
from tg_signer.webui.interactive import InteractiveSignerConfig
from tg_signer.webui.login import TelegramLoginDialog
from tg_signer.webui.panel_auth import PanelAuth
from tg_signer.webui.proxy import ProxyBlock
from tg_signer.webui.quick_config import QuickSignerForm
from tg_signer.webui.schema_utils import clean_schema
from tg_signer.webui.task_accounts import TaskAccountSelector
from tg_signer.webui.task_list import (
    account_summary,
    build_account_rows,
    build_run_history,
    build_task_row,
)
from tg_signer.webui.telegram_login import close_pending_logins
from tg_signer.webui.theme import apply_theme

app.on_shutdown(close_pending_logins)

SIGNER_TEMPLATE: Dict[str, object] = {
    "chats": [
        {
            "chat_id": "@channel_or_user",
            "message_thread_id": None,
            "name": "示例任务",
            "delete_after": None,
            "actions": [{"action": 1, "text": "签到"}],
            "action_interval": 1,
        }
    ],
    "sign_at": "0 6 * * *",
    "random_seconds": 0,
    "sign_interval": 1,
}

MONITOR_TEMPLATE: Dict[str, object] = {
    "match_cfgs": [
        {
            "chat_id": "@channel_or_user",
            "rule": "contains",
            "rule_value": "关键词",
            "from_user_ids": None,
            "always_ignore_me": False,
            "default_send_text": "自动回复",
            "ai_reply": False,
            "ai_prompt": None,
            "send_text_search_regex": None,
            "send_text_template": None,
            "delete_after": None,
            "ignore_case": True,
            "forward_to_chat_id": None,
            "external_forwards": None,
            "push_via_server_chan": False,
            "server_chan_send_key": None,
        }
    ]
}


AUTH_CODE_ENV = "TG_SIGNER_GUI_AUTHCODE"
AUTH_STORAGE_KEY = "tg_signer_gui_auth_code"
HOURLY_TASK = "chatuserfl_hourly"
_panel_pages: dict = {}
TASK_DELETE_TIMEOUT_SECONDS = 20


async def delete_signer_task(workdir: Path, task_name: str) -> None:
    validate_task_name(task_name)
    config_file = workdir / "signs" / task_name / "config.json"
    if not config_file.is_file():
        raise FileNotFoundError(f"配置不存在: {config_file}")
    set_task_paused(workdir, True, task_name)
    delete_config("signer", task_name, workdir=workdir)
    loop = asyncio.get_running_loop()
    deadline = loop.time() + TASK_DELETE_TIMEOUT_SECONDS
    while True:
        with hourly_runner_lock(workdir, task_name) as acquired:
            if acquired:
                delete_task_state(workdir, task_name)
                return
        if loop.time() >= deadline:
            raise TimeoutError(
                "任务已暂停并移出调度，执行器仍在退出。运行状态暂时保留，请查看后台日志。"
            )
        await asyncio.sleep(0.2)


async def launch_hourly_runner(workdir: Path):
    runner = Path(
        os.environ.get(
            "TG_SIGNER_RUNNER",
            Path(__file__).resolve().parents[2] / "runtime-config" / "run_hourly.py",
        )
    )
    if not runner.is_file():
        raise FileNotFoundError(f"未找到后台执行器: {runner}")
    environment = os.environ.copy()
    environment["TG_SIGNER_WORKDIR"] = str(workdir.resolve())
    environment["TG_SIGNER_LOG_DIR"] = str(LOG_DIR.resolve())
    options = {
        "cwd": runner.parents[1],
        "env": environment,
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if os.name == "nt":
        options["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
    else:
        options["start_new_session"] = True
    # The shared request already exists. A second --run-now could enqueue it twice.
    process = await asyncio.create_subprocess_exec(
        sys.executable, str(runner), **options
    )
    await asyncio.sleep(0.2)
    if process.returncode not in (None, 0):
        raise OSError("后台执行器启动失败，请查看任务日志")
    return process


class UIState:
    def __init__(self) -> None:
        self.workdir: Path = get_workdir(DEFAULT_WORKDIR)
        self.log_path: Path = DEFAULT_LOG_FILE
        self.log_limit: int = 200
        self.record_filter: str = ""

    def set_workdir(self, path_str: str) -> None:
        self.workdir = get_workdir(Path(path_str).expanduser())

    def set_log_path(self, path_str: str) -> None:
        self.log_path = Path(path_str).expanduser()


state = UIState()


def pretty_json(data: Dict[str, object]) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)


def notify_error(exc: Exception) -> None:
    ui.notify(f"{exc}", type="negative")


class BaseConfigBlock:
    def __init__(
        self,
        kind: ConfigKind,
        template: Dict[str, object],
    ):
        self.kind = kind
        self.template = template
        self.title = "签到任务" if kind == "signer" else "消息监控"
        self.root_dir, self.cfg_cls = CONFIG_META[kind]
        self.selected_name: dict[str, str] = {"value": ""}
        with ui.column().classes("config-surface w-full"):
            with ui.row().classes("config-toolbar") as self.config_toolbar:
                self.select = (
                    ui.select(
                        label="当前任务",
                        options=[],
                        on_change=self.load_current,
                    )
                    .props("outlined dense")
                    .classes("min-w-[240px]")
                )
                self.name_input = (
                    ui.input(
                        label="任务名称",
                        placeholder="my_task",
                    )
                    .props("outlined dense")
                    .classes("min-w-[200px]")
                )
                self.new_button = (
                    ui.button(icon="add", on_click=self.clear_selection)
                    .props("outline round aria-label=新建任务")
                    .tooltip("新建任务")
                )
                self.refresh_button = (
                    ui.button(icon="refresh", on_click=self.refresh_options)
                    .props("flat round aria-label=刷新任务")
                    .tooltip("刷新任务列表")
                )

            schema = TypeAdapter(self.cfg_cls | None).json_schema()
            if self.kind == "monitor":
                schema = clean_schema(schema)
            self.build_editor(schema)

            with ui.row().classes("config-actions") as self.config_actions:
                ui.button("保存配置", icon="save", on_click=self.save_current)
                self.setup_toolbar()
                ui.space()
                self.delete_button = (
                    ui.button(icon="delete_outline", on_click=self.confirm_delete)
                    .props("flat round color=negative aria-label=删除任务")
                    .tooltip("删除任务")
                )
            self.setup_footer()

    def build_editor(self, schema):
        def on_change(e):
            self.editor.properties["content"] = e.content

        self.editor = ui.json_editor(
            {"content": {"json": None}}, schema=schema, on_change=on_change
        ).classes("w-full")

    def get_payload(self):
        content = self.editor.properties.get("content", {})
        if "text" in content:
            return json.loads(content["text"])
        return content.get("json") or {}

    def set_payload(self, payload):
        self.editor.properties["content"] = {"json": copy.deepcopy(payload)}
        self.editor.update()

    def clear_selection(self) -> None:
        self.select.value = None
        self.name_input.value = ""
        self.selected_name["value"] = ""
        self.name_input.enable()
        self.name_input.set_visibility(True)
        self.fill_template()

    def setup_toolbar(self):
        """Override to add more buttons to the top toolbar"""
        pass

    def setup_footer(self):
        """Override to add more buttons to the bottom footer"""
        pass

    def __call__(self, *args, **kwargs):
        self.refresh_options()
        if self.select.options:
            target = self.select.value
            if target not in self.select.options:
                target = self.select.options[0]
                self.select.value = target
            if self.selected_name["value"] != target:
                self.load_current()
        else:
            self.fill_template()

    def refresh_options(self) -> None:
        options = list_task_names(self.kind, state.workdir)
        self.select.options = options
        self.select.update()

    def load_current(self) -> None:
        target = self.select.value
        if not target:
            return
        try:
            entry = load_config(self.kind, target, workdir=state.workdir)
            self.selected_name["value"] = target
            self.name_input.value = entry.name
            self.name_input.update()
            self.set_payload(entry.payload)
            self.on_loaded(target)
        except Exception as exc:  # noqa: BLE001
            notify_error(exc)

    def on_loaded(self, target: str):
        """Hook called after config is loaded"""
        pass

    def save_current(self) -> bool:
        target = (
            self.selected_name["value"]
            or (self.name_input.value or self.select.value or "").strip()
        )
        if not target:
            ui.notify("请先填写配置名称", type="warning")
            return False
        try:
            if self.kind == "signer":
                validate_task_name(target)
            payload = self.get_payload()
            interval = (
                self.quick.interval_settings()
                if self.kind == "signer" and hasattr(self, "quick")
                else None
            )
            accounts = (
                self.account_selector.settings()
                if self.kind == "signer" and hasattr(self, "account_selector")
                else None
            )
            new_signer = (
                self.kind == "signer"
                and not (
                    state.workdir / self.root_dir / target / "config.json"
                ).is_file()
            )
            if new_signer:
                loaded = self.cfg_cls.load(payload)
                if loaded is None:
                    raise ValueError("配置校验失败")
                payload, _ = loaded
                if interval is not None:
                    save_interval_settings(state.workdir, target, interval)
                else:
                    delete_interval_settings(state.workdir, target)
                save_account_settings(state.workdir, target, accounts)
            save_config(
                self.kind,
                target,
                payload,
                workdir=state.workdir,
            )
            if self.kind == "signer" and not new_signer:
                if interval is not None:
                    save_interval_settings(state.workdir, target, interval)
                else:
                    delete_interval_settings(state.workdir, target)
                save_account_settings(state.workdir, target, accounts)
            self.refresh_options()
            self.select.value = target
            self.select.update()
            self.load_current()
            ui.notify("配置已保存", type="positive")
            return True
        except Exception as exc:  # noqa: BLE001
            notify_error(exc)
            return False

    def fill_template(self) -> None:
        self.set_payload(copy.deepcopy(self.template))

    def confirm_delete(self):
        target = self.select.value or self.name_input.value
        if not target:
            return

        async def confirm():
            if await self.delete_current():
                dialog.close()

        with ui.dialog() as dialog, ui.card():
            ui.label(f"删除任务「{target}」？").classes("text-lg font-semibold")
            with ui.row().classes("gap-2"):
                ui.button("取消", on_click=dialog.close).props("flat")
                ui.button(
                    "删除",
                    color="negative",
                    on_click=confirm,
                )
        dialog.open()

    async def delete_current(self) -> bool:
        target = (self.select.value or "").strip() or (
            self.name_input.value or ""
        ).strip()
        if not target:
            ui.notify("请选择要删除的配置", type="warning")
            return False
        try:
            if self.kind == "signer":
                await delete_signer_task(state.workdir, target)
            else:
                delete_config(self.kind, target, workdir=state.workdir)
            self.refresh_options()
            if self.select.value == target:
                self.select.value = None
                self.select.update()
            self.selected_name["value"] = ""
            self.__call__()
            ui.notify("已删除配置", type="positive")
            return True
        except Exception as exc:  # noqa: BLE001
            notify_error(exc)
            return False


class SignerBlock(BaseConfigBlock):
    def __init__(
        self,
        template: Dict[str, object],
        *,
        goto_records: Callable[[str], None] = lambda _task: None,
        on_saved: Callable[[], None] = lambda: None,
    ):
        self.record_btn = None
        self.record_hint = None
        self._goto_records = goto_records
        self._on_saved = on_saved
        self._syncing_mode = False
        super().__init__("signer", template)

    def save_current(self) -> bool:
        saved = super().save_current()
        if saved:
            self._on_saved()
        return saved

    def build_editor(self, schema):
        self.account_selector = TaskAccountSelector()
        self.account_selector.container.set_visibility(False)
        self.runtime_container = ui.column().classes("w-full gap-2 pt-4")
        self.mode = (
            ui.toggle(
                {"simple": "简洁配置", "advanced": "高级配置"},
                value="simple",
                on_change=self.switch_mode,
            )
            .props("no-caps unelevated")
            .classes("mt-3")
        )
        self.quick = QuickSignerForm()
        with ui.column().classes("advanced-editor w-full gap-3") as self.advanced:
            super().build_editor(schema)
            self.interactive_button = ui.button(
                "交互配置向导", icon="auto_fix_high", on_click=self.open_interactive
            ).props("outline")
        self.advanced.set_visibility(False)
        ui.timer(10, self.refresh_runtime)

    def set_payload(self, payload):
        super().set_payload(payload)
        target = self.selected_name["value"]
        self.account_selector.container.set_visibility(True)
        if target:
            self.account_selector.load(state.workdir, target)
        else:
            self.account_selector.reset(state.workdir)
        settings = (
            load_optional_interval_settings(state.workdir, target) if target else None
        )
        supported = self.quick.load(payload, interval_settings=settings)
        self._set_mode("simple" if supported else "advanced")
        self.refresh_runtime()

    def get_payload(self):
        if self.mode.value == "simple":
            payload = self.quick.payload()
        else:
            payload = self.quick.apply_schedule(super().get_payload())
        return payload

    def _set_mode(self, value):
        self._syncing_mode = True
        self.mode.value = value
        self.quick.container.set_visibility(True)
        self.quick.set_advanced_mode(value == "advanced")
        self.advanced.set_visibility(value == "advanced")
        self._syncing_mode = False

    def switch_mode(self):
        if self._syncing_mode:
            return
        try:
            if self.mode.value == "advanced":
                super().set_payload(self.quick.payload())
            else:
                settings = self.quick.interval_settings()
                if not self.quick.load(
                    self.quick.apply_schedule(super().get_payload()),
                    interval_settings=settings,
                ):
                    raise ValueError("这个任务包含多目标或复杂动作，请使用高级配置。")
            self._set_mode(self.mode.value)
        except Exception as exc:  # noqa: BLE001
            self._set_mode("simple" if self.mode.value == "advanced" else "advanced")
            notify_error(exc)

    def refresh_runtime(self):
        self.runtime_container.clear()
        target = self.selected_name["value"]
        if not target:
            return
        try:
            status = load_runtime_status(state.workdir, target)
        except (OSError, ValueError):
            status = {}
        with self.runtime_container:
            if not status:
                ui.label("未检测到此任务的后台运行状态").classes(
                    "text-sm text-gray-500"
                )
                return
            phase = {
                "waiting": "等待下次签到",
                "running": "正在签到",
                "connecting": "正在连接",
                "waiting_account": "等待账号空闲",
                "failed": "执行失败",
                "partial": "部分账号失败",
                "no_accounts": "等待账号登录",
                "stopped": "已停止",
                "paused": "已暂停",
                "pausing": "暂停中，当前账号正在收尾",
            }.get(status.get("phase"), status.get("phase") or "状态未知")

            def local_time(value):
                if not value:
                    return "—"
                try:
                    return datetime.fromisoformat(value).strftime("%m-%d %H:%M:%S")
                except (TypeError, ValueError):
                    return "—"

            with ui.row().classes("runtime-strip"):
                for label, value in (
                    ("后台状态", phase),
                    ("上次执行", local_time(status.get("last_callback_at"))),
                    ("下次计划", local_time(status.get("next_run_at"))),
                    ("执行账号", str(len(status.get("selected_accounts", [])))),
                ):
                    with ui.column().classes("runtime-item gap-1"):
                        ui.label(label).classes("text-xs")
                        ui.label(value).classes("font-semibold")
            labels = account_labels(state.workdir)
            for row in build_account_rows(
                status, status.get("selected_accounts", []), labels
            ):
                with ui.expansion(
                    f"{row['label']} · {row['status']}", icon="account_circle"
                ).classes("w-full min-w-0"):
                    ui.label(f"下次运行：{row['next_run']}").classes("text-sm")
                    ui.label(f"上次运行：{row['last_run']}").classes("text-sm")
                    ui.label(row["result_label"]).classes("text-sm font-semibold")
                    ui.label(row["result"]).classes("text-sm break-all")

    def setup_toolbar(self):
        self.saved_status = ui.label("").classes("text-sm text-gray-500")

    def setup_footer(self):
        self.record_hint = ui.label("").classes("hidden")
        self.record_btn = ui.button(
            "签到记录",
            icon="history",
            on_click=self.goto_records,
        ).props("flat")
        self.record_btn.disable()

    def on_loaded(self, target: str):
        self.name_input.set_visibility(True)
        self.name_input.disable()
        self.saved_status.text = "已载入"
        self.refresh_runtime()
        records = load_sign_records(state.workdir)
        has_record = any(r.task == target for r in records)
        if has_record:
            self.record_btn.enable()
            self.record_hint.text = f"发现签到记录: {target}"
        else:
            self.record_btn.disable()
            self.record_hint.text = "无签到记录"
        self.record_hint.update()
        self.record_btn.update()

    def goto_records(self):
        self._goto_records(self.selected_name["value"])

    def open_interactive(self):
        def on_complete():
            self.refresh_options()
            # If the user saved a config with the same name as currently selected, reload it
            if self.select.value:
                self.load_current()

        try:
            initial_config = self.get_payload()
        except (ValueError, TypeError) as exc:
            notify_error(exc)
            return
        initial_name = self.name_input.value or self.select.value or ""

        wizard = InteractiveSignerConfig(
            state.workdir,
            on_complete=on_complete,
            initial_config=initial_config,
            initial_name=initial_name,
        )
        wizard.open()


class TaskListBlock:
    def __init__(self, *, goto_records: Callable[[str], None] = lambda _task: None):
        self._goto_records = goto_records
        self._rows: list[dict] = []
        self._workdir = state.workdir
        self.summary_values: dict[str, ui.label] = {}
        with ui.column().classes("w-full gap-0"):
            with ui.row().classes("task-heading"):
                with ui.row().classes("items-center gap-3"):
                    ui.label("签到任务").classes("text-xl font-semibold")
                    self.total_label = ui.label("").classes("text-sm text-gray-500")
                with ui.element("div").classes("task-update-hint"):
                    ui.icon("sync", size="15px")
                    ui.label("3 秒自动刷新")
            with ui.element("div").classes("task-summary"):
                for key, label, icon in (
                    ("total", "任务总数", "task_alt"),
                    ("running", "执行中", "play_circle_outline"),
                    ("errors", "异常任务", "error_outline"),
                ):
                    with ui.element("div").classes("task-summary-item"):
                        with ui.element("div"):
                            ui.label(label).classes("summary-label")
                            self.summary_values[key] = ui.label("0").classes(
                                "summary-value"
                            )
                        with ui.element("div").classes("summary-icon"):
                            ui.icon(icon, size="23px")
            with ui.row().classes("task-toolbar"):
                self.search = (
                    ui.input(
                        placeholder="搜索名称、机器人或按钮",
                        on_change=self.apply_filters,
                    )
                    .props("outlined dense clearable debounce=200 aria-label=搜索任务")
                    .classes("task-search")
                )
                with self.search.add_slot("prepend"):
                    ui.icon("search", size="19px")
                self.status_filter = (
                    ui.select(
                        ["全部状态"], value="全部状态", on_change=self.apply_filters
                    )
                    .props("outlined dense aria-label=筛选状态")
                    .classes("task-status-filter")
                )
                ui.space()
                ui.button("新增任务", icon="add", on_click=self.open_new).props(
                    "unelevated"
                ).classes("task-add-button")
                ui.button(icon="refresh", on_click=self.refresh).props(
                    "outline aria-label=刷新任务列表"
                ).classes("task-refresh-button").tooltip("刷新任务列表")
            columns = [
                {
                    "name": name,
                    "label": label,
                    "field": field,
                    "align": "left",
                    "sortable": sortable,
                }
                for name, label, field, sortable in (
                    ("name", "名称", "name", True),
                    ("action", "签到动作", "target", False),
                    ("status", "状态", "status", True),
                    ("schedule", "签到规则", "schedule", False),
                    ("last_run", "上次运行时间", "last_run", True),
                    ("next_run", "下次运行时间", "next_run", True),
                    ("actions", "操作", "name", False),
                )
            ]
            self.table = (
                ui.table(columns=columns, rows=[], row_key="name", pagination=10)
                .classes("task-table w-full")
                .props(
                    'flat separator=horizontal rows-per-page-label="每页条数" no-data-label="暂无匹配的任务"'
                )
            )
            self.table.add_slot(
                "body-cell-name",
                r"""
                <q-td :props="props">
                    <div class="task-name-cell">
                        <span class="task-name-icon"><q-icon name="task_alt" size="18px" /></span>
                        <span class="task-name-text">
                            <button class="task-name-link" @click="$parent.$emit('task_edit', props.row.name)">
                                {{ props.row.name }}
                            </button>
                            <div v-if="props.row.account_scope" class="task-cell-secondary">{{ props.row.account_scope }}</div>
                        </span>
                    </div>
                </q-td>
            """,
            )
            self.table.add_slot(
                "body-cell-action",
                r"""
                <q-td :props="props">
                    <div class="task-cell-target">{{ props.row.target }}</div>
                    <div class="task-cell-secondary">{{ props.row.action }}</div>
                    <q-tooltip max-width="420px">{{ props.row.action_detail || props.row.action }}</q-tooltip>
                </q-td>
            """,
            )
            self.table.add_slot(
                "body-cell-status",
                r"""
                <q-td :props="props">
                    <span :class="'task-status task-status-' + props.row.status_tone">
                        <q-icon :name="props.row.status_icon" size="14px" />
                        {{ props.row.status }}
                    </span>
                    <q-tooltip v-if="props.row.result" max-width="420px">{{ props.row.result }}</q-tooltip>
                </q-td>
            """,
            )
            self.table.add_slot(
                "body-cell-schedule",
                r"""
                <q-td :props="props">
                    <div>{{ props.row.schedule }}</div>
                    <div class="task-cell-secondary">{{ props.row.schedule_detail }}</div>
                </q-td>
            """,
            )
            for field in ("last_run", "next_run"):
                self.table.add_slot(
                    "body-cell-" + field,
                    """
                    <q-td :props="props">
                        <div>{{ props.row.FIELD_date }}</div>
                        <div class="task-cell-secondary">{{ props.row.FIELD_time }}</div>
                    </q-td>
                """.replace("FIELD", field),
                )
            self.table.add_slot(
                "body-cell-actions",
                r"""
                <q-td :props="props">
                    <div class="row items-center no-wrap gap-1">
                        <q-btn v-if="!props.row.paused" flat dense round
                            icon="bolt" color="primary"
                            :disable="props.row.run_busy || props.row.task_error"
                            :loading="props.row.run_busy"
                            :aria-label="'立即运行 ' + props.row.name"
                            @click="$parent.$emit('task_run', props.row.name)">
                            <q-tooltip>运行到期账号 / 重试失败账号</q-tooltip>
                        </q-btn>
                        <q-btn flat dense round
                            :icon="props.row.paused ? 'play_arrow' : 'pause'"
                            :color="props.row.paused ? 'positive' : 'warning'"
                            :aria-label="(props.row.paused ? '恢复任务 ' : '暂停任务 ') + props.row.name"
                            @click="$parent.$emit(props.row.paused ? 'task_resume' : 'task_pause', props.row.name)">
                            <q-tooltip>{{ props.row.paused ? '恢复自动签到，保留原计划' : '暂停任务，当前账号执行完后停止' }}</q-tooltip>
                        </q-btn>
                        <q-btn flat dense no-caps color="primary" label="编辑"
                            @click="$parent.$emit('task_edit', props.row.name)" />
                        <q-btn flat dense no-caps color="grey-7" label="记录"
                            @click="$parent.$emit('task_records', props.row.name)" />
                        <q-btn flat dense round icon="more_horiz" :aria-label="'更多操作 ' + props.row.name">
                            <q-tooltip>更多操作</q-tooltip>
                            <q-menu><q-list style="min-width: 130px">
                                <q-item clickable v-close-popup
                                    @click="$parent.$emit('task_delete', props.row.name)">
                                    <q-item-section avatar><q-icon name="delete_outline" color="negative" /></q-item-section>
                                    <q-item-section>删除任务</q-item-section>
                                </q-item>
                            </q-list></q-menu>
                        </q-btn>
                    </div>
                </q-td>
            """,
            )
            self.mobile_table = (
                ui.table(columns=columns, rows=[], row_key="name")
                .classes("task-mobile-list w-full")
                .props('grid flat no-data-label="暂无匹配的任务"')
            )
            self.mobile_table.add_slot(
                "item",
                r"""
                <article class="task-mobile-card">
                    <div class="task-card-header">
                        <button class="task-card-toggle" :aria-expanded="props.expand"
                            :aria-label="'任务详情 ' + props.row.name"
                            @click="props.expand = !props.expand">
                            <span class="task-card-title-group">
                                <span class="task-card-name">{{ props.row.name }}</span>
                                <span class="task-card-target">{{ props.row.target }} · {{ props.row.action }}</span>
                            </span>
                            <q-icon name="expand_more" class="task-card-chevron"
                                :class="{'is-expanded': props.expand}" size="20px" />
                        </button>
                        <div class="task-card-controls">
                            <q-btn v-if="!props.row.paused" flat round
                                icon="bolt" color="primary" class="task-card-run"
                                :disable="props.row.run_busy || props.row.task_error"
                                :loading="props.row.run_busy"
                                :aria-label="'立即运行 ' + props.row.name"
                                @click="$parent.$emit('task_run', props.row.name)">
                                <q-tooltip>运行到期账号 / 重试失败账号</q-tooltip>
                            </q-btn>
                            <q-btn flat round class="task-card-control"
                                :icon="props.row.paused ? 'play_arrow' : 'pause'"
                                :color="props.row.paused ? 'positive' : 'warning'"
                                :aria-label="(props.row.paused ? '恢复任务 ' : '暂停任务 ') + props.row.name"
                                @click="$parent.$emit(props.row.paused ? 'task_resume' : 'task_pause', props.row.name)">
                                <q-tooltip>{{ props.row.paused ? '恢复自动签到，保留原计划' : '暂停任务，当前账号执行完后停止' }}</q-tooltip>
                            </q-btn>
                        </div>
                    </div>
                    <div class="task-card-meta">
                        <span :class="'task-status task-status-' + props.row.status_tone">
                            <q-icon :name="props.row.status_icon" size="14px" />
                            {{ props.row.status }}
                        </span>
                        <span class="task-card-next">
                            <q-icon name="schedule" size="14px" />
                            下次 {{ props.row.next_run_date }} {{ props.row.next_run_time || '未安排' }}
                        </span>
                    </div>
                    <div v-if="props.expand" class="task-card-details">
                        <dl>
                            <div v-if="props.row.account_scope"><dt>执行账号</dt><dd>{{ props.row.account_scope }}</dd></div>
                            <div><dt>签到规则</dt><dd>{{ props.row.schedule }}
                                <span v-if="props.row.schedule_detail" class="task-card-detail-note">{{ props.row.schedule_detail }}</span>
                            </dd></div>
                            <div><dt>最早下次</dt><dd>{{ props.row.next_run }}</dd></div>
                            <div><dt>账号概况</dt><dd>{{ props.row.result }}</dd></div>
                        </dl>
                        <div v-if="props.row.account_details" class="task-account-results">
                          <section v-for="account in props.row.account_details" :key="account.account" class="task-account-result">
                            <div class="account-result-header">
                                <span class="account-result-name">{{ account.label }}</span>
                                <span :class="'task-status task-status-' + account.status_tone">{{ account.status }}</span>
                            </div>
                            <dl class="account-result-times">
                                <div><dt>完成时间</dt><dd>{{ account.completed }}</dd></div>
                                <div><dt>下次签到</dt><dd>{{ account.next_run }}</dd></div>
                            </dl>
                            <div :class="'account-result-reply outcome-' + account.outcome">
                                <span class="account-result-label">{{ account.result_label }}</span>
                                <span>{{ account.result }}</span>
                            </div>
                          </section>
                        </div>
                        <div class="task-card-actions">
                            <q-btn flat dense no-caps icon="edit" color="primary" label="编辑"
                                @click="$parent.$emit('task_edit', props.row.name)" />
                            <q-btn flat dense no-caps icon="history" color="grey-7" label="记录"
                                @click="$parent.$emit('task_records', props.row.name)" />
                            <q-btn flat dense round icon="delete_outline" color="negative"
                                :aria-label="'删除任务 ' + props.row.name"
                                @click="$parent.$emit('task_delete', props.row.name)">
                                <q-tooltip>删除任务</q-tooltip>
                            </q-btn>
                        </div>
                    </div>
                </article>
                """,
            )
            for table in (self.table, self.mobile_table):
                table.on("task_edit", lambda e: self.open_editor(str(e.args)))
                table.on("task_records", lambda e: self._goto_records(str(e.args)))
                table.on("task_run", lambda e: self.run_task(str(e.args)))
                table.on("task_pause", lambda e: self.pause_task(str(e.args)))
                table.on("task_resume", lambda e: self.resume_task(str(e.args)))
                table.on("task_delete", lambda e: self.confirm_delete(str(e.args)))
        with (
            ui.dialog() as self.editor_dialog,
            ui.card().classes("task-editor-card") as editor_card,
        ):
            with ui.row().classes("task-editor-header"):
                self.editor_title = ui.label("编辑任务").classes(
                    "text-lg font-semibold"
                )
                ui.space()
                ui.button(icon="close", on_click=self.editor_dialog.close).props(
                    "flat round aria-label=关闭任务编辑"
                ).tooltip("关闭")
            with ui.column().classes("task-editor-body"):
                self.editor_block = SignerBlock(
                    SIGNER_TEMPLATE,
                    goto_records=self.show_records,
                    on_saved=self.editor_saved,
                )
                self.editor_block.select.set_visibility(False)
                self.editor_block.new_button.set_visibility(False)
                self.editor_block.refresh_button.set_visibility(False)
                self.editor_block.delete_button.set_visibility(False)
                self.editor_block.record_btn.set_visibility(False)
                self.editor_block.interactive_button.set_visibility(False)
                with self.editor_block.config_actions:
                    ui.button("取消", on_click=self.editor_dialog.close).props(
                        "flat color=grey-7"
                    )
            self.editor_block.config_actions.move(editor_card).classes(
                remove="config-actions", add="task-editor-footer"
            )
        ui.timer(3, self.refresh)

    def refresh(self, *_args):
        if self._workdir != state.workdir:
            self.editor_dialog.close()
            self._workdir = state.workdir
        rows = []
        try:
            records = load_sign_records(state.workdir)
        except (OSError, ValueError):
            records = []
        for name in list_task_names("signer", state.workdir):
            if not (state.workdir / "signs" / name / "config.json").is_file():
                continue
            try:
                entry = load_config("signer", name, workdir=state.workdir)
                runtime = load_runtime_status(state.workdir, name)
                interval = load_optional_interval_settings(state.workdir, name)
                row = build_task_row(name, entry.payload, runtime, interval, records)
                selection = load_account_settings(state.workdir, name)
                accounts = (
                    list_saved_accounts(state.workdir)
                    if selection["mode"] == "all"
                    else selection["accounts"]
                )
                labels = account_labels(state.workdir)
                row["account_scope"] = (
                    f"全部已登录账号（{len(accounts)}）"
                    if selection["mode"] == "all"
                    else "、".join(labels.get(account, account) for account in accounts)
                )
                row["account_details"] = build_account_rows(runtime, accounts, labels)
                row["search_text"] += " " + row["account_scope"].casefold()
                active = hourly_runner_active(state.workdir, name)
                scheduler_running = scheduler_active(state.workdir)
                pending = run_request_path(state.workdir, name).exists()
                row["run_busy"] = (active or scheduler_running) and (
                    runtime.get("phase") in ACTIVE_PHASES or pending
                )
                if pending and (active or scheduler_running) and not row["paused"]:
                    row.update(
                        status="等待执行", status_tone="info", status_icon="pending"
                    )
            except Exception as exc:  # noqa: BLE001
                row = build_task_row(name, {}, error=str(exc))
                row["run_busy"] = False
            rows.append(row)
        self._rows = rows
        self.summary_values["total"].set_text(str(len(rows)))
        self.summary_values["running"].set_text(
            str(sum(row["status_key"] in ACTIVE_PHASES for row in rows))
        )
        self.summary_values["errors"].set_text(
            str(
                sum(
                    row["task_error"] or row["status_key"] in {"failed", "partial"}
                    for row in rows
                )
            )
        )
        options = ["全部状态", *sorted({row["status"] for row in rows})]
        self.status_filter.options = options
        if self.status_filter.value not in options:
            self.status_filter.value = "全部状态"
        self.status_filter.update()
        self.apply_filters()

    def apply_filters(self, *_args):
        keyword = (self.search.value or "").strip().casefold()
        status = self.status_filter.value
        self.table.rows = [
            row
            for row in self._rows
            if (not keyword or keyword in row["search_text"].casefold())
            and (status == "全部状态" or row["status"] == status)
        ]
        self.table.update()
        self.mobile_table.rows = self.table.rows
        self.mobile_table.update()
        shown, total = len(self.table.rows), len(self._rows)
        self.total_label.set_text(
            f"{total} 个任务" if shown == total else f"{shown} / {total} 个任务"
        )

    def open_editor(self, name: str):
        try:
            load_config("signer", name, workdir=state.workdir)
        except Exception as exc:  # noqa: BLE001
            notify_error(exc)
            return
        self.editor_block.refresh_options()
        self.editor_block.select.set_value(name)
        self.editor_block.load_current()
        self.editor_block.config_toolbar.set_visibility(True)
        self.editor_title.set_text(f"编辑任务 · {name}")
        self.editor_dialog.open()

    def open_new(self):
        self.editor_block.clear_selection()
        self.editor_block.config_toolbar.set_visibility(True)
        self.editor_title.set_text("新增签到任务")
        self.editor_dialog.open()

    def editor_saved(self):
        self.editor_dialog.close()
        self.refresh()

    def show_records(self, name: str):
        self.editor_dialog.close()
        self._goto_records(name)

    async def run_task(self, name: str):
        try:
            if task_paused(state.workdir, name):
                ui.notify("任务已暂停，请先恢复。", type="warning")
                return
            load_config("signer", name, workdir=state.workdir)
            selection = load_account_settings(state.workdir, name)
            if selection["mode"] == "all" and not list_saved_accounts(state.workdir):
                ui.notify("请先登录至少一个 Telegram 账号。", type="warning")
                return
            runtime = load_runtime_status(state.workdir, name)
            active = hourly_runner_active(state.workdir, name)
            if active and runtime.get("phase") in ACTIVE_PHASES:
                ui.notify("任务正在执行，不会重复启动。", type="warning")
                return
            if not run_request_path(state.workdir, name).exists():
                request_run_now(state.workdir, name)
            if not active and not scheduler_active(state.workdir):
                await launch_hourly_runner(state.workdir)
        except (OSError, ValueError) as exc:
            notify_error(exc)
            return
        self.refresh()
        ui.notify(
            "已检查运行计划：执行到期账号、重试失败账号，未到期账号保留原计划。",
            type="positive",
        )

    async def pause_task(self, name: str):
        try:
            set_task_paused(state.workdir, True, name)
            runtime = load_runtime_status(state.workdir, name)
        except (OSError, ValueError) as exc:
            notify_error(exc)
            return
        self.refresh()
        ui.notify(
            "已请求暂停，当前账号执行完后停止，后续账号不会启动。"
            if runtime.get("phase") == "pausing"
            else "任务已暂停，账号结果和下次时间已保留。",
            type="positive",
        )

    async def resume_task(self, name: str):
        try:
            if not task_paused(state.workdir, name):
                return
            load_config("signer", name, workdir=state.workdir)
            active = hourly_runner_active(state.workdir, name)
            set_task_paused(state.workdir, False, name)
            if not active and not scheduler_active(state.workdir):
                try:
                    await launch_hourly_runner(state.workdir)
                except (OSError, ValueError):
                    set_task_paused(state.workdir, True, name)
                    raise
        except (OSError, ValueError) as exc:
            notify_error(exc)
            self.refresh()
            return
        self.refresh()
        ui.notify(
            "已恢复：按各账号原计划继续，未到期账号不会重跑。",
            type="positive",
        )

    def confirm_delete(self, name: str):
        async def confirm():
            await self.delete_task(name, dialog)

        with ui.dialog() as dialog, ui.card():
            ui.label(f"删除任务「{name}」？").classes("text-lg font-semibold")
            with ui.row().classes("gap-2"):
                ui.button("取消", on_click=dialog.close).props("flat")
                ui.button(
                    "删除",
                    color="negative",
                    on_click=confirm,
                )
        dialog.open()

    async def delete_task(self, name: str, dialog):
        try:
            await delete_signer_task(state.workdir, name)
            dialog.close()
            self.refresh()
            ui.notify("已删除配置", type="positive")
        except Exception as exc:  # noqa: BLE001
            self.refresh()
            notify_error(exc)

    def __call__(self, *_args, **_kwargs):
        self.refresh()


class MonitorBlock(BaseConfigBlock):
    def __init__(self, template: Dict[str, object]):
        super().__init__("monitor", template)


def user_info_block() -> Callable[[], None]:
    container = ui.column().classes("w-full gap-2")

    def refresh() -> None:
        container.clear()
        entries = load_user_infos(state.workdir)
        with container:
            if not entries:
                ui.label("未找到用户信息").classes("text-gray-500")
                return
            for entry in entries:
                name = entry.data.get("first_name") or ""
                header = f"{name or 'Telegram 账号'} · {entry.user_id}"
                with ui.expansion(header, icon="account_circle").classes("w-full"):
                    if entry.latest_chats:
                        ui.separator().classes("my-2")
                        ui.label(f"最近聊天 ({len(entry.latest_chats)})").classes(
                            "font-semibold"
                        )

                        chat_rows = []
                        for chat in entry.latest_chats:
                            chat_rows.append(
                                {
                                    "id": chat.get("id"),
                                    "title": chat.get("title")
                                    or chat.get("first_name")
                                    or "N/A",
                                    "type": chat.get("type"),
                                    "username": chat.get("username") or "",
                                }
                            )

                        ui.table(
                            columns=[
                                {
                                    "name": "id",
                                    "label": "ID",
                                    "field": "id",
                                    "align": "left",
                                },
                                {
                                    "name": "title",
                                    "label": "名称",
                                    "field": "title",
                                    "align": "left",
                                },
                                {
                                    "name": "type",
                                    "label": "类型",
                                    "field": "type",
                                    "align": "left",
                                },
                                {
                                    "name": "username",
                                    "label": "用户名",
                                    "field": "username",
                                    "align": "left",
                                },
                            ],
                            rows=chat_rows,
                            pagination=10,
                        ).classes("w-full").props("flat dense")
                    else:
                        ui.label("未找到最近聊天记录").classes(
                            "text-gray-500 text-sm mt-2"
                        )
                    with ui.expansion("账号详细信息", icon="data_object"):
                        ui.code(pretty_json(entry.data), language="json").classes(
                            "w-full"
                        )

    return refresh


class SignRecordBlock:
    def __init__(self):
        with ui.row().classes("record-toolbar"):
            self.filter_input = (
                ui.input(
                    label="筛选任务/用户",
                    placeholder="输入任务名或用户ID过滤",
                    value=state.record_filter,
                    on_change=lambda e: self._update_filter(e.value),
                )
                .props("outlined dense clearable")
                .classes("record-search")
            )
            ui.button(
                icon="filter_alt_off", on_click=lambda: self._update_filter("")
            ).props("outline aria-label=清除筛选").tooltip("清除筛选")
        self.status = ui.label("").classes("text-sm text-gray-500")
        self.container = ui.column().classes("w-full gap-3")

    def _update_filter(self, value: str) -> None:
        state.record_filter = value or ""
        if self.filter_input.value != state.record_filter:
            self.filter_input.set_value(state.record_filter)
        self.refresh()

    def refresh(
        self,
    ) -> None:
        self.container.clear()
        records = load_sign_records(state.workdir)
        keyword = (state.record_filter or "").lower().strip()
        if keyword:
            records = [
                r
                for r in records
                if keyword in r.task.lower()
                or (r.user_id and keyword in str(r.user_id).lower())
            ]
        with self.container:
            if not records:
                self.status.text = "未找到匹配的签到记录" if keyword else "尚无签到记录"
                self.status.update()
                return
            self.status.text = f"共 {len(records)} 组记录"
            self.status.update()
            for record in records:
                user_text = record.user_id or "默认"
                header = f"{record.task} / {user_text}（{len(record.records)}条）"
                with ui.expansion(header, icon="event").classes("shadow-sm"):
                    ui.label(f"来源: {record.path}").classes("text-gray-500")
                    if not record.records:
                        ui.label("暂无记录").classes("text-gray-500")
                        continue
                    rows = [{"日期": k, "时间": v} for k, v in record.records]
                    ui.table(
                        columns=[
                            {"name": "日期", "label": "日期", "field": "日期"},
                            {"name": "时间", "label": "时间", "field": "时间"},
                        ],
                        rows=rows,
                    ).classes("w-full").props("flat dense")

    def __call__(self, *args, **kwargs):
        return self.refresh()


class RunLogBlock:
    def __init__(self):
        self._signature = None
        with ui.column().classes("run-log w-full gap-4"):
            with ui.row().classes("page-heading w-full items-center justify-between"):
                ui.label("运行日志").classes("text-xl font-semibold")
                ui.button(icon="refresh", on_click=self.refresh).props(
                    "outline aria-label=刷新运行日志"
                ).tooltip("刷新运行日志")
            with ui.row().classes("run-log-filters w-full"):
                self.task = (
                    ui.select(
                        label="任务",
                        options=[HOURLY_TASK],
                        value=HOURLY_TASK,
                        on_change=self.refresh,
                    )
                    .props("outlined dense")
                    .classes("run-log-task")
                )
                self.account = (
                    ui.select(
                        label="账号",
                        options={"": "全部账号"},
                        value="",
                        on_change=self.refresh,
                    )
                    .props("outlined dense")
                    .classes("run-log-account")
                )
                self.outcome = (
                    ui.select(
                        label="结果",
                        options={
                            "": "全部结果",
                            "success": "签到成功",
                            "failed": "执行失败",
                            "unconfirmed": "未确认成功",
                        },
                        value="",
                        on_change=self.refresh,
                    )
                    .props("outlined dense")
                    .classes("run-log-outcome")
                )
            self.summary = ui.label("").classes("run-log-summary")
            self.container = ui.column().classes("run-log-content w-full gap-0")
        ui.timer(3, self.refresh)

    def refresh(self, *_args):
        try:
            tasks = list_task_names("signer", state.workdir)
            if self.task.value not in tasks:
                self.task.value = tasks[0] if tasks else None
            self.task.options = tasks
            self.task.update()
            runtime = (
                load_runtime_status(state.workdir, self.task.value)
                if self.task.value
                else {}
            )
            selected = runtime.get("selected_accounts", [])
            accounts = list(dict.fromkeys([*selected, *runtime.get("accounts", {})]))
            labels = account_labels(state.workdir)
            if self.account.value not in accounts:
                self.account.value = ""
            self.account.options = {
                "": "全部账号",
                **{name: labels.get(name, name) for name in accounts},
            }
            self.account.update()
            visible = [self.account.value] if self.account.value else accounts
            details = build_account_rows(runtime, visible, labels)
            history = build_run_history(runtime, visible, labels)
            if self.outcome.value:
                history = [
                    entry for entry in history if entry["outcome"] == self.outcome.value
                ]
            signature = json.dumps(
                [details, history, self.task.value], ensure_ascii=False
            )
            if signature == self._signature:
                return
            self._signature = signature
            self.summary.set_text(account_summary(details))
            self.container.clear()
            with self.container:
                if not details:
                    ui.label("暂无账号运行记录").classes("run-log-empty")
                    return
                ui.label("账号当前状态").classes("run-log-section-title")
                for row in details:
                    with ui.element("section").classes("account-state-row"):
                        with ui.row().classes("account-result-header"):
                            ui.label(row["label"]).classes("account-result-name")
                            ui.label(row["status"]).classes(
                                "task-status task-status-" + row["status_tone"]
                            )
                        with ui.element("div").classes("account-state-times"):
                            ui.label("最近完成  " + row["completed"])
                            ui.label("下次签到  " + row["next_run"])
                        ui.label(
                            row["result"]
                            if row["result"] != "—"
                            else row["result_label"]
                        ).classes("account-state-reply")
                ui.label("执行历史").classes("run-log-section-title history-heading")
                if not history:
                    ui.label("暂无匹配的执行记录").classes("run-log-empty")
                for entry in history[:100]:
                    with ui.element("article").classes("run-log-entry"):
                        ui.icon(entry["status_icon"], size="19px").classes(
                            "text-" + entry["status_tone"]
                        )
                        with ui.column().classes("run-log-entry-body gap-1"):
                            with ui.row().classes("account-result-header"):
                                ui.label(entry["label"]).classes("account-result-name")
                                ui.label(entry["status"]).classes(
                                    "task-status task-status-" + entry["status_tone"]
                                )
                            ui.label(entry["completed"]).classes("run-log-time")
                            ui.label(entry["result"]).classes("run-log-reply")
                            ui.label("下次签到  " + entry["next_run"]).classes(
                                "run-log-time"
                            )
        except (OSError, ValueError) as exc:
            self.summary.set_text("读取运行日志失败：" + str(exc))

    def __call__(self, *_args):
        self.refresh()


def log_block() -> Callable[[], None]:
    run_logs = RunLogBlock()
    with ui.expansion("系统日志", icon="terminal").classes("log-surface w-full mt-5"):
        with ui.row().classes("log-controls items-end w-full gap-3 flex-wrap"):
            limit_input = ui.number(
                label="日志行数",
                value=state.log_limit,
                min=10,
                max=2000,
                format="%d",
            ).classes("log-limit w-32")
            log_select = ui.select(
                label="日志文件",
                options=[],
                on_change=lambda e: select_log_file(e.value),
            ).classes("log-select min-w-[220px]")
            log_path_input = ui.input(
                label="日志路径（可自定义）", value=str(state.log_path)
            ).classes("log-path w-full")
        log_area = ui.scroll_area().classes(
            "log-output w-full bg-gray-50 rounded-lg border border-gray-200"
        )
        log_area.style("max-height: 420px")
        with log_area:
            log_list = (
                ui.column()
                .classes("w-full gap-0 p-3 font-mono text-sm")
                .style("white-space: pre;")
            )

        def classify_line(line: str) -> str:
            upper = line.upper()
            if "ERROR" in upper:
                return "text-red-700"
            if "WARN" in upper:
                return "text-amber-700"
            if "INFO" in upper:
                return "text-blue-700"
            return "text-gray-800"

        def refresh_log_options() -> None:
            options = [str(p) for p in list_log_files(LOG_DIR)]
            current_path = str(log_path_input.value or state.log_path)
            if current_path and current_path not in options:
                options.insert(0, current_path)
            log_select.options = options
            log_select.value = current_path
            log_select.update()

        def select_log_file(path_value: str | None) -> None:
            if not path_value:
                return
            log_path_input.value = path_value
            log_path_input.update()
            refresh()

        def refresh() -> None:
            refresh_log_options()
            try:
                state.log_limit = int(limit_input.value or state.log_limit)
            except ValueError:
                state.log_limit = 200
            state.set_log_path(log_path_input.value or str(DEFAULT_LOG_FILE))
            path, lines = load_logs(state.log_limit, log_path_input.value)
            log_list.clear()
            if not lines:
                with log_list:
                    ui.label(f"未找到日志文件: {path}").classes(
                        "log-line text-gray-500 text-sm"
                    )
                log_list.update()
                refresh_status(f"未找到日志文件: {path}")
                return

            with log_list:
                for line in lines:
                    color = classify_line(line)
                    ui.label(line).classes(f"log-line w-full {color}").style(
                        "white-space: pre;"
                    )
            log_list.update()
            refresh_status(f"文件: {path} | 显示最新 {len(lines)} 行")

        with ui.row().classes("log-footer w-full gap-2 mt-2 items-center"):
            ui.button("刷新日志", icon="refresh", on_click=refresh)
            log_status = ui.label("").classes("log-status text-xs text-gray-500")

        def refresh_status(text: str) -> None:
            log_status.text = text
            log_status.update()

        refresh_log_options()

    def refresh_all():
        run_logs.refresh()
        refresh()

    return refresh_all


def top_controls(on_refresh: Callable[[], None]) -> None:
    with ui.column().classes("config-surface w-full gap-4"):
        ui.label("工作目录").classes("text-lg font-semibold")
        with ui.row().classes("items-end w-full"):
            workdir_input = (
                ui.input(
                    label="工作目录",
                    value=str(state.workdir),
                    placeholder=".signer",
                )
                .props("outlined dense")
                .classes("w-full")
            )
            ui.button(
                "应用并刷新",
                icon="check",
                color="primary",
                on_click=lambda: _apply_paths(workdir_input, on_refresh),
            )


def _apply_paths(workdir_input, on_refresh: Callable[[], None]) -> None:
    try:
        state.set_workdir(workdir_input.value or str(DEFAULT_WORKDIR))
        ui.notify(f"已切换工作目录: {state.workdir}", type="positive")
    except Exception as exc:  # noqa: BLE001
        notify_error(exc)
        return
    on_refresh()


def password_settings(auth: PanelAuth, on_changed: Callable[[], None]) -> None:
    with ui.column().classes(
        "config-surface panel-password-settings w-full gap-3 mt-5"
    ):
        with ui.row().classes("items-center gap-2"):
            ui.icon("lock_outline", size="21px")
            ui.label("面板登录密码").classes("text-lg font-semibold")
        with ui.dialog() as dialog, ui.card().classes("w-full max-w-md gap-4"):
            with ui.row().classes("w-full items-center justify-between"):
                ui.label("修改面板密码").classes("text-lg font-semibold")
                ui.button(icon="close", on_click=dialog.close).props(
                    "flat round aria-label=关闭修改密码"
                ).tooltip("关闭")
            current = (
                ui.input("当前密码", password=True, password_toggle_button=True)
                .props("outlined autocomplete=current-password")
                .classes("w-full")
            )
            current.set_visibility(auth.enabled)
            new = (
                ui.input("新密码", password=True, password_toggle_button=True)
                .props("outlined autocomplete=new-password")
                .classes("w-full")
            )
            confirmation = (
                ui.input("确认新密码", password=True, password_toggle_button=True)
                .props("outlined autocomplete=new-password")
                .classes("w-full")
            )
            feedback = ui.label("").classes("text-sm text-negative break-all")

            def save():
                try:
                    auth.change_password(
                        current.value or "", new.value or "", confirmation.value or ""
                    )
                except ValueError as exc:
                    feedback.set_text(str(exc))
                    return
                except OSError:
                    feedback.set_text("密码保存失败，请检查数据目录权限")
                    return
                current.set_value("")
                new.set_value("")
                confirmation.set_value("")
                dialog.close()
                ui.notify("密码已修改，请使用新密码重新登录", type="positive")
                on_changed()

            confirmation.on("keydown.enter", save)
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("取消", on_click=dialog.close).props("flat color=grey-7")
                ui.button("保存密码", icon="check", on_click=save)

        def open_dialog():
            for field in (current, new, confirmation):
                field.set_value("")
            feedback.set_text("")
            dialog.open()

        ui.button("修改密码", icon="password", on_click=open_dialog).props("outline")


def _build_dashboard(container, auth=None, on_password_changed=None) -> None:
    with container:
        with ui.row().classes("app-header"):
            with ui.row().classes("app-brand items-center gap-3"):
                ui.button(icon="menu", on_click=lambda: mobile_menu.open()).props(
                    "flat round aria-label=打开导航菜单"
                ).classes("mobile-menu-toggle").tooltip("打开导航菜单")
                with ui.element("div").classes("app-mark"):
                    ui.icon("task_alt", size="25px")
                with ui.column().classes("gap-0"):
                    ui.label("TG 签到助手").classes("app-title")
                    ui.label("任务 · 账号 · 代理").classes("app-subtitle")
            with ui.row().classes("app-header-status items-center gap-2"):
                ui.icon("computer", color="grey-6", size="17px")
                ui.label("本地控制台").classes("text-sm text-gray-500")
        refreshers: list[Callable[[], None]] = []
        refresh_records: "SignRecordBlock"

        def refresh_all() -> None:
            for refresh in refreshers:
                refresh()

        workspace = ui.element("div").classes("app-workspace")
        with workspace:
            with (
                ui.element("nav").classes("app-sidebar-frame"),
                ui.tabs()
                .classes("app-nav app-sidebar")
                .props("vertical align=left inline-label") as tabs,
            ):
                tab_configs = ui.tab("签到任务", icon="task_alt")
                tab_users = ui.tab("账号", icon="account_circle")
                tab_proxy = ui.tab("代理", icon="public")
                tab_records = ui.tab("记录", icon="history")
                tab_logs = ui.tab("日志", icon="subject")
                tab_settings = ui.tab("设置", icon="settings")
        with (
            ui.dialog()
            .classes("mobile-drawer-dialog")
            .props("position=left") as mobile_menu,
            ui.card().classes("mobile-drawer-card"),
        ):
            with ui.row().classes("mobile-drawer-brand"):
                with ui.row().classes("items-center gap-2"):
                    with ui.element("div").classes("app-mark"):
                        ui.icon("task_alt", size="24px")
                    ui.label("TG 签到助手").classes("mobile-drawer-title")
                ui.button(icon="close", on_click=mobile_menu.close).props(
                    "flat round aria-label=关闭导航菜单"
                ).tooltip("关闭导航菜单")
            with (
                ui.tabs()
                .classes("app-nav app-mobile-nav")
                .props("vertical align=left inline-label")
                .bind_value(tabs) as mobile_tabs
            ):
                for name, icon in (
                    ("签到任务", "task_alt"),
                    ("账号", "account_circle"),
                    ("代理", "public"),
                    ("记录", "history"),
                    ("日志", "subject"),
                    ("设置", "settings"),
                ):
                    ui.tab(name, icon=icon).on("click", mobile_menu.close)
            mobile_tabs.on_value_change(mobile_menu.close)

        def goto_records(task_name: str) -> None:
            tabs.value = tab_records
            tabs.update()
            if refresh_records.filter_input.value == task_name:
                refresh_records.refresh()
            else:
                refresh_records.filter_input.set_value(task_name)

        initial_tab = tab_configs if load_user_infos(state.workdir) else tab_users
        with workspace, ui.tab_panels(tabs, value=initial_tab).classes("app-main"):
            with ui.tab_panel(tab_configs):
                refreshers.append(TaskListBlock(goto_records=goto_records))

            with ui.tab_panel(tab_proxy):
                refreshers.append(ProxyBlock(lambda: state.workdir))

            with ui.tab_panel(tab_users):
                with ui.row().classes(
                    "page-heading w-full items-center justify-between"
                ):
                    ui.label("账号管理").classes("text-xl")
                    account_actions = ui.row().classes("items-center gap-2")
                ui.label("已保存账号").classes("text-sm font-semibold")
                refresh_users = user_info_block()
                with account_actions:
                    login_dialog = TelegramLoginDialog(
                        lambda: state.workdir, refresh_users
                    )
                    ui.button("刷新账号", icon="refresh", on_click=refresh_users).props(
                        "outline"
                    )
                refreshers.append(login_dialog)
                tabs.on_value_change(login_dialog)
                refreshers.append(refresh_users)

            with ui.tab_panel(tab_records):
                ui.label("签到记录").classes("text-xl font-semibold mb-4")
                refresh_records = SignRecordBlock()
                refreshers.append(refresh_records)

            with ui.tab_panel(tab_logs):
                refreshers.append(log_block())

            with ui.tab_panel(tab_settings):
                ui.label("设置").classes("text-xl font-semibold mb-4")
                if auth is not None:
                    password_settings(auth, on_password_changed)
                top_controls(refresh_all)
                with ui.expansion("消息监控", icon="visibility").classes("mt-5"):
                    refreshers.append(MonitorBlock(MONITOR_TEMPLATE))

        refresh_all()


def _auth_gate(container, auth: PanelAuth, on_success: Callable[[], None]) -> None:
    with container:
        ui.label("TG Signer Web 控制台").classes(
            "auth-heading text-2xl font-semibold tracking-wide mb-2"
        )
        ui.label("请输入面板登录密码").classes("auth-intro text-gray-600")
        with ui.column().classes("auth-container w-full items-center"):
            with ui.card().classes("auth-card w-full max-w-xl"):
                ui.label("登录面板").classes("text-lg font-semibold")
                code_input = (
                    ui.input(
                        label="面板密码",
                        password=True,
                        password_toggle_button=True,
                    )
                    .props("outlined autocomplete=current-password")
                    .classes("w-full")
                )
                status = ui.label("").classes("text-sm text-negative")

                def verify() -> None:
                    code = code_input.value or ""
                    if not code:
                        ui.notify("请输入面板密码", type="warning")
                        return
                    if not auth.verify(code):
                        status.text = "密码错误，请重试"
                        status.update()
                        code_input.set_value("")
                        ui.notify("认证失败", type="negative")
                        return
                    app.storage.user[AUTH_STORAGE_KEY] = auth.session_token
                    code_input.set_value("")
                    ui.notify("认证成功", type="positive")
                    container.clear()
                    on_success()

                code_input.on("keydown.enter", verify)
                ui.button(
                    "登录", icon="login", color="primary", on_click=verify
                ).classes("w-full mt-2")


def build_ui(auth_code: str = None) -> None:
    apply_theme()
    ui.page_title("TG 签到助手")
    root = ui.column().classes("app-shell")
    auth = PanelAuth(
        get_workdir(DEFAULT_WORKDIR),
        auth_code or (os.environ.get(AUTH_CODE_ENV) or "").strip(),
    )
    client = ui.context.client
    storage = app.storage.user

    def show_login():
        storage.pop(AUTH_STORAGE_KEY, None)
        root.clear()
        _auth_gate(root, auth, render_dashboard)

    def invalidate_sessions():
        for page_client, page_auth, logout in list(_panel_pages.values()):
            if page_auth.path == auth.path:
                with page_client:
                    logout()

    _panel_pages[client.id] = (client, auth, show_login)
    client.on_delete(lambda: _panel_pages.pop(client.id, None))

    def render_dashboard() -> None:
        root.clear()
        _build_dashboard(root, auth, invalidate_sessions)

    if not auth.enabled:
        render_dashboard()
        return

    if storage.get(AUTH_STORAGE_KEY) == auth.session_token:
        render_dashboard()
        return

    root.clear()
    _auth_gate(root, auth, render_dashboard)


def main(host: str = None, port: int = None, storage_secret: str = None) -> None:
    ui.run(
        build_ui,
        title="TG 签到助手",
        favicon="✓",
        reload=False,
        host=host,
        port=port,
        show=False,
        storage_secret=storage_secret or os.urandom(10).hex(),
    )
