# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
from pathlib import Path
from typing import Awaitable, Callable

from nicegui import ui
from pydantic import ValidationError

from tg_signer.proxy import (
    MihomoProxyManager,
    ProxySettings,
    load_proxy_settings,
)


class ProxyBlock:
    def __init__(self, workdir_getter: Callable[[], Path]) -> None:
        self._workdir_getter = workdir_getter
        self._busy = False
        self._loaded_workdir: Path | None = None
        self._nodes: list[str] = []
        self._controls = []

        with ui.column().classes("w-full gap-3"):
            ui.label("订阅与代理").classes("text-lg font-semibold")
            self.status = ui.label("").classes("text-sm font-medium break-all")
            self.subscription_url = ui.input(
                label="订阅 URL",
                placeholder="https://",
                password=True,
                password_toggle_button=True,
            ).classes("w-full min-w-0")
            with ui.row().classes("proxy-actions w-full gap-2 flex-wrap"):
                self._button("导入订阅", "cloud_download", self.import_subscription)
                self._button("更新订阅", "sync", self.update_subscription)

            with ui.row().classes("proxy-node-row w-full gap-2 items-end flex-wrap"):
                self.node = ui.select(
                    options=[], label="选择节点", with_input=True
                ).classes("w-full sm:flex-1 min-w-0")
                self._button("刷新节点", "refresh", self.refresh_nodes)
                self._button("测速", "speed", self.measure_delay)
                self._button("应用节点", "check", self.apply_node)
                self._button("停用代理", "power_settings_new", self.disable_proxy)
            self.feedback = ui.label("").classes("text-sm break-all")

            with ui.expansion("高级连接设置", icon="settings").classes("w-full"):
                with ui.element("div").classes(
                    "grid grid-cols-1 md:grid-cols-2 gap-3 w-full"
                ):
                    self.controller_url = ui.input(
                        label="Mihomo 控制地址", placeholder="http://127.0.0.1:9090"
                    ).classes("w-full min-w-0")
                    self.controller_secret = ui.input(
                        label="控制密钥", password=True, password_toggle_button=True
                    ).classes("w-full min-w-0")
                    self.socks_host = ui.input(
                        label="SOCKS 主机", placeholder="127.0.0.1"
                    ).classes("w-full min-w-0")
                    self.socks_port = ui.number(
                        label="SOCKS 端口", min=1, max=65535, step=1, format="%d"
                    ).classes("w-full min-w-0")
                self.allow_lan = ui.switch("允许局域网连接")
            ui.label("已运行任务重启后读取代理配置；节点切换对新连接生效。").classes(
                "text-sm text-gray-500"
            )

        self._controls.extend(
            [
                self.subscription_url,
                self.node,
                self.controller_url,
                self.controller_secret,
                self.socks_host,
                self.socks_port,
                self.allow_lan,
            ]
        )
        self()

    def _button(self, label: str, icon: str, handler) -> None:
        button = ui.button(label, icon=icon, on_click=handler)
        self._controls.append(button)

    def __call__(self, *args, **kwargs) -> None:
        if self._busy:
            return
        try:
            workdir = self._workdir_getter()
            settings = load_proxy_settings(workdir)
            if workdir != self._loaded_workdir:
                self._nodes = []
            self._loaded_workdir = workdir
            self.subscription_url.value = settings.subscription_url
            self.controller_url.value = settings.controller_url
            self.controller_secret.value = settings.controller_secret
            self.socks_host.value = settings.socks_host
            self.socks_port.value = settings.socks_port
            self.allow_lan.value = settings.allow_lan
            if settings.selected_node and settings.selected_node not in self._nodes:
                self._nodes.append(settings.selected_node)
            self.node.options = self._nodes
            self.node.value = settings.selected_node or None
            self.node.update()
            self._show_status(settings)
            self.feedback.text = ""
        except Exception:
            self.status.text = "无法读取代理设置"
            ui.notify("无法读取代理设置，请检查配置文件", type="negative")

    def _settings(self) -> ProxySettings:
        saved = load_proxy_settings(self._workdir_getter())
        return ProxySettings(
            **(
                saved.model_dump()
                | {
                    "subscription_url": (self.subscription_url.value or "").strip(),
                    "controller_url": (self.controller_url.value or "").strip(),
                    "controller_secret": self.controller_secret.value or "",
                    "socks_host": (self.socks_host.value or "").strip(),
                    "socks_port": self.socks_port.value,
                    "allow_lan": bool(self.allow_lan.value),
                }
            )
        )

    def _manager(self) -> MihomoProxyManager:
        return MihomoProxyManager(self._workdir_getter(), settings=self._settings())

    def _show_status(self, settings: ProxySettings) -> None:
        if settings.enabled:
            self.status.text = f"当前使用：{settings.selected_node or '尚未选择节点'}"
        else:
            self.status.text = "代理状态：已停用"

    def _show_snapshot(self, snapshot: dict) -> None:
        self._nodes = list(dict.fromkeys(snapshot["nodes"]))
        selected = snapshot.get("selected")
        self.node.options = self._nodes
        self.node.value = (
            selected if selected in self._nodes else next(iter(self._nodes), None)
        )
        self.node.update()

    def _selected_node(self) -> str:
        selected = self.node.value
        if not selected or selected not in self._nodes:
            raise ValueError("请先加载节点并从列表中选择")
        return selected

    async def _run(
        self, progress: str, operation: Callable[[], Awaitable[str]]
    ) -> None:
        if self._busy:
            return
        self._busy = True
        for control in self._controls:
            control.disable()
        self.feedback.text = progress
        try:
            message = await operation()
            self._show_status(load_proxy_settings(self._workdir_getter()))
            self.feedback.text = message
            ui.notify(message, type="positive")
        except ValidationError:
            self.feedback.text = "代理设置无效，请检查网址和端口"
            ui.notify(self.feedback.text, type="negative")
        except Exception as exc:
            self.feedback.text = str(exc)
            ui.notify(self.feedback.text, type="negative")
        finally:
            self._busy = False
            for control in self._controls:
                control.enable()

    async def import_subscription(self) -> None:
        async def operation() -> str:
            url = (self.subscription_url.value or "").strip()
            if not url:
                raise ValueError("请先填写订阅 URL")
            self._show_snapshot(await self._manager().import_subscription(url))
            return f"订阅已导入，共 {len(self._nodes)} 个节点，请选择并应用节点"

        await self._run("正在导入订阅…", operation)

    async def update_subscription(self) -> None:
        async def operation() -> str:
            self._show_snapshot(await self._manager().refresh_subscription())
            return f"订阅已更新，共 {len(self._nodes)} 个节点"

        await self._run("正在更新订阅…", operation)

    async def refresh_nodes(self) -> None:
        async def operation() -> str:
            self._show_snapshot(await self._manager().snapshot())
            return f"已刷新，共 {len(self._nodes)} 个节点"

        await self._run("正在刷新节点…", operation)

    async def measure_delay(self) -> None:
        async def operation() -> str:
            node = self._selected_node()
            delay = await self._manager().measure_delay(node)
            return f"{node}：{delay} ms"

        await self._run("正在测速…", operation)

    async def apply_node(self) -> None:
        async def operation() -> str:
            node = await self._manager().select_node(self._selected_node())
            return f"已应用节点：{node}"

        await self._run("正在应用节点…", operation)

    async def disable_proxy(self) -> None:
        async def operation() -> str:
            MihomoProxyManager(self._workdir_getter()).disable()
            return "代理设置已停用"

        await self._run("正在停用代理…", operation)
