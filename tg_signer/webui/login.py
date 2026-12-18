# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
from pathlib import Path
from typing import Awaitable, Callable
from urllib.parse import urlparse

from nicegui import ui

from tg_signer.core import get_proxy
from tg_signer.webui.telegram_login import LoginError, TelegramLogin


class TelegramLoginBlock:
    def __init__(
        self,
        workdir_getter: Callable[[], Path],
        on_login: Callable[[], None],
        *,
        on_success: Callable[[], None] = lambda: None,
        on_cancel: Callable[[], None] = lambda: None,
    ) -> None:
        self._workdir_getter = workdir_getter
        self._on_login = on_login
        self._on_success = on_success
        self._on_cancel = on_cancel
        self.login = TelegramLogin(workdir_getter())
        self._busy = False
        self._controls = []
        with ui.column().classes(
            "w-full gap-3 pb-5 border-b border-gray-200"
        ) as self.container:
            self.heading = ui.label("Telegram 登录").classes("text-lg font-semibold")
            self.status = ui.label("尚未登录").classes("text-sm break-all")
            self.connection = ui.label("").classes("text-sm text-gray-600 break-all")
            with ui.column().classes("w-full max-w-lg gap-3"):
                self.phone = (
                    ui.input(label="手机号（含国家区号）", placeholder="+8613800000000")
                    .props("type=tel autocomplete=tel")
                    .classes("w-full min-w-0")
                )
                with ui.expansion("登录设置", icon="settings").classes("w-full"):
                    self.account = ui.input(
                        label="账号名称", value="my_account"
                    ).classes("w-full")
                    self.proxy = (
                        ui.input(
                            label="临时代理 URL（可选）",
                            placeholder="socks5://127.0.0.1:7890",
                            password=True,
                            password_toggle_button=True,
                        )
                        .props("autocomplete=off")
                        .classes("w-full")
                    )
                self.send_button = ui.button(
                    "获取验证码", icon="sms", on_click=self.send_code
                )
                with ui.column().classes("w-full gap-3") as self.code_area:
                    self.code = (
                        ui.input(
                            label="验证码", password=True, password_toggle_button=True
                        )
                        .props("autocomplete=one-time-code inputmode=numeric")
                        .classes("w-full")
                    )
                    self.code.on("keydown.enter", self.submit_code)
                    self.verify_button = ui.button(
                        "验证并登录", icon="login", on_click=self.submit_code
                    )
                with ui.column().classes("w-full gap-3") as self.password_area:
                    self.password = (
                        ui.input(
                            label="两步验证密码",
                            password=True,
                            password_toggle_button=True,
                        )
                        .props("autocomplete=off")
                        .classes("w-full")
                    )
                    self.password.on("keydown.enter", self.submit_password)
                    self.password_button = ui.button(
                        "确认登录", icon="lock_open", on_click=self.submit_password
                    )
                self.cancel_button = ui.button(
                    "取消登录", icon="close", on_click=self.cancel
                ).props("outline")
        self._controls = [
            self.phone,
            self.account,
            self.proxy,
            self.send_button,
            self.code,
            self.verify_button,
            self.password,
            self.password_button,
            self.cancel_button,
        ]
        ui.context.client.on_delete(self.login.cancel)
        ui.timer(15, self._expire)
        self()

    def __call__(self, *args, **kwargs) -> None:
        if self._busy:
            return
        if self.login.workdir != self._workdir_getter():
            self.status.text = "工作目录已变更，下次登录使用新目录"
        proxy = get_proxy(workdir=self._workdir_getter())
        self.connection.text = (
            f"当前代理：{proxy['hostname']}:{proxy['port']}"
            if proxy
            else "当前连接：直连"
        )
        self._sync_controls()

    def _sync_controls(self) -> None:
        stage = self.login.stage
        self.code_area.set_visibility(stage == "code")
        self.password_area.set_visibility(stage == "password")
        self.cancel_button.set_visibility(stage in {"code", "password"})
        self.send_button.set_visibility(stage not in {"code", "password"})
        for control in self._controls:
            control.set_enabled(not self._busy)
        for control in (self.phone, self.account, self.proxy):
            control.set_enabled(not self._busy and stage not in {"code", "password"})

    async def _run(
        self, operation: Callable[[], Awaitable[None]], progress: str
    ) -> bool:
        if self._busy:
            return False
        self._busy = True
        self.status.text = progress
        self._sync_controls()
        completed = False
        try:
            await operation()
            completed = True
            self.status.text = self.login.message
            if self.login.stage == "success":
                self.phone.set_value("")
                self.proxy.set_value("")
                try:
                    self._on_login()
                finally:
                    self._on_success()
        except LoginError as exc:
            self.status.text = str(exc)
        finally:
            self.code.set_value("")
            self.password.set_value("")
            self._busy = False
            self._sync_controls()
        return completed

    async def send_code(self) -> None:
        async def operation() -> None:
            self.login.workdir = self._workdir_getter()
            proxy = (self.proxy.value or "").strip() or None
            if proxy:
                try:
                    parsed = urlparse(proxy)
                    valid = (
                        parsed.scheme in {"socks5", "socks4", "http"}
                        and bool(parsed.hostname)
                        and parsed.port is not None
                    )
                except ValueError:
                    valid = False
                if not valid:
                    raise LoginError("请填写有效的 SOCKS 或 HTTP 代理 URL")
            await self.login.start(
                self.phone.value,
                self.account.value,
                proxy=proxy,
            )

        await self._run(operation, "正在连接 Telegram…")

    async def submit_code(self) -> None:
        await self._run(
            lambda: self.login.submit_code(self.code.value), "正在验证验证码…"
        )

    async def submit_password(self) -> None:
        await self._run(
            lambda: self.login.submit_password(self.password.value), "正在验证密码…"
        )

    async def cancel(self) -> None:
        if await self._run(self.login.cancel, "正在取消登录…"):
            self._on_cancel()

    async def _expire(self) -> None:
        if not self._busy and self.login.expired:
            await self.login.cancel()
            self.status.text = "登录已超时，请重新获取验证码"
            self.code.set_value("")
            self.password.set_value("")
            self._sync_controls()


class TelegramLoginDialog:
    def __init__(
        self,
        workdir_getter: Callable[[], Path],
        on_login: Callable[[], None],
    ) -> None:
        self._workdir_getter = workdir_getter
        self._closing = False
        self.open_button = ui.button(
            "登录账号", icon="login", on_click=self.open
        ).props("unelevated")
        with ui.dialog().props("persistent") as self.dialog:
            with ui.card().classes("login-dialog-card"):
                with ui.row().classes("login-dialog-header"):
                    ui.label("登录新账号").classes("text-lg font-semibold")
                    ui.space()
                    self.close_button = (
                        ui.button(icon="close", on_click=self.close)
                        .props("flat round aria-label=关闭账号登录")
                        .tooltip("关闭")
                    )
                with ui.column().classes("login-dialog-body"):
                    self.block = TelegramLoginBlock(
                        workdir_getter,
                        on_login,
                        on_success=self._finished,
                        on_cancel=self._finished,
                    )
                    self.block.heading.set_visibility(False)
                    self.block.container.classes(remove="pb-5 border-b border-gray-200")
                with ui.row().classes("login-dialog-footer"):
                    self.dismiss_button = ui.button("取消", on_click=self.close).props(
                        "flat color=grey-7"
                    )
        self.block._controls.extend(
            [self.open_button, self.close_button, self.dismiss_button]
        )
        self.block._sync_controls()

    def _reset_fields(self) -> None:
        for field in (
            self.block.phone,
            self.block.proxy,
            self.block.code,
            self.block.password,
        ):
            field.set_value("")
        workdir = self._workdir_getter()
        account = "my_account"
        index = 2
        while any(
            (workdir / f"{account}{suffix}").exists()
            for suffix in (".session", ".session_string")
        ):
            account = f"account_{index}"
            index += 1
        self.block.account.set_value(account)

    async def open(self) -> None:
        if self.block._busy or self._closing:
            return
        self._closing = True
        try:
            await self.block.login.cancel()
            self.block.login.workdir = self._workdir_getter()
            self._reset_fields()
            self.block()
            self.block.status.text = "请输入手机号登录新账号"
            self.dialog.open()
        finally:
            self._closing = False

    def _finished(self) -> None:
        self._reset_fields()
        self.dialog.close()

    async def close(self) -> None:
        if self.block._busy or self._closing:
            return
        self._closing = True
        try:
            await self.block.cancel()
        finally:
            self._closing = False

    def __call__(self, *args, **kwargs) -> None:
        self.block(*args, **kwargs)
