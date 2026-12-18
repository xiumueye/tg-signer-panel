# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
"""Account scope controls shared by both task editor modes."""

from nicegui import ui

from tg_signer.runtime_schedule import (
    default_account_settings,
    list_saved_accounts,
    load_account_settings,
    validate_account_settings,
)
from tg_signer.webui.data import account_labels


class TaskAccountSelector:
    def __init__(self):
        self.available = []
        with ui.column().classes(
            "task-account-selector w-full gap-3"
        ) as self.container:
            ui.label("执行账号").classes("text-sm font-semibold")
            self.mode = ui.toggle(
                {"selected": "指定账号", "all": "全部已登录账号"},
                value="selected",
                on_change=self.sync_visibility,
            ).props("no-caps unelevated")
            self.accounts = (
                ui.select([], label="选择账号", multiple=True, value=[])
                .props("outlined dense use-chips")
                .classes("w-full min-w-0")
            )
            self.summary = ui.label("").classes("text-sm text-gray-500 break-all")
        self.sync_visibility()

    def sync_visibility(self):
        self.accounts.set_visibility(self.mode.value == "selected")
        self.summary.set_text(
            f"当前 {len(self.available)} 个已登录账号"
            if self.mode.value == "all"
            else ""
        )

    def _apply(self, workdir, settings):
        self.available = list_saved_accounts(workdir)
        labels = account_labels(workdir)
        options = {name: labels.get(name, name) for name in self.available}
        for name in settings["accounts"]:
            options.setdefault(name, f"{labels.get(name, name)}（需登录）")
        self.accounts.set_options(options, value=settings["accounts"])
        self.mode.set_value(settings["mode"])
        self.sync_visibility()

    def load(self, workdir, task_name=None):
        if not task_name:
            self.reset(workdir)
            return
        self._apply(workdir, load_account_settings(workdir, task_name))

    def reset(self, workdir):
        self._apply(workdir, default_account_settings())

    def settings(self):
        try:
            return validate_account_settings(
                {"mode": self.mode.value, "accounts": self.accounts.value or []}
            )
        except ValueError as exc:
            raise ValueError("请至少选择一个执行账号。") from exc
