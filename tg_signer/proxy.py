# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
"""Subscription and selector management for a dedicated Mihomo instance."""

import argparse
import hashlib
import json
import os
import secrets
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx
from pydantic import BaseModel, Field, ValidationError, field_validator

GROUP = "TG-SIGNER"
PROVIDER = "tg-subscription"


class ProxyError(RuntimeError):
    pass


def _http_url(value: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("需要有效的 HTTP 或 HTTPS 地址")
    if parsed.username or parsed.password or parsed.fragment:
        raise ValueError("地址不支持用户名、密码或片段")
    return value


class ProxySettings(BaseModel):
    subscription_url: str = ""
    controller_url: str = "http://127.0.0.1:9090"
    controller_secret: str = Field(default_factory=lambda: secrets.token_urlsafe(32))
    socks_host: str = "127.0.0.1"
    socks_port: int = Field(default=7893, ge=1, le=65535)
    allow_lan: bool = False
    enabled: bool = False
    selected_node: str = ""

    @field_validator("subscription_url")
    @classmethod
    def valid_subscription(cls, value: str) -> str:
        return _http_url(value) if value else ""

    @field_validator("controller_url")
    @classmethod
    def valid_controller(cls, value: str) -> str:
        value = _http_url(value).rstrip("/")
        parsed = urlsplit(value)
        if parsed.path or parsed.query:
            raise ValueError("控制地址只能包含协议、主机和端口")
        return value

    @field_validator("socks_host")
    @classmethod
    def valid_host(cls, value: str) -> str:
        if not value or any(c in value for c in "/@?# \t\n"):
            raise ValueError("SOCKS 主机格式无效")
        return value.strip("[]")


def load_proxy_settings(workdir: str | Path) -> ProxySettings:
    path = Path(workdir) / "proxy.json"
    if path.is_file():
        try:
            return ProxySettings.model_validate_json(path.read_text(encoding="utf-8"))
        except (ValueError, OSError) as exc:
            raise ProxyError("无法读取代理设置，请检查 proxy.json") from exc
    values = {
        field: os.environ[env]
        for field, env in {
            "controller_url": "TG_SIGNER_MIHOMO_API",
            "controller_secret": "TG_SIGNER_MIHOMO_SECRET",
            "socks_host": "TG_SIGNER_SOCKS_HOST",
            "socks_port": "TG_SIGNER_SOCKS_PORT",
            "allow_lan": "TG_SIGNER_PROXY_ALLOW_LAN",
        }.items()
        if env in os.environ
    }
    try:
        return ProxySettings(**values)
    except ValidationError as exc:
        raise ProxyError("代理环境配置无效，请检查地址和端口") from exc


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    temporary.chmod(0o600)
    temporary.replace(path)


def make_mihomo_config(settings: ProxySettings) -> dict:
    parsed = urlsplit(settings.controller_url)
    controller_host = "0.0.0.0" if settings.allow_lan else "127.0.0.1"
    config = {
        "mixed-port": settings.socks_port,
        "allow-lan": settings.allow_lan,
        "bind-address": "*" if settings.allow_lan else "127.0.0.1",
        "mode": "rule",
        "log-level": "warning",
        "external-controller": f"{controller_host}:{parsed.port or 9090}",
        "secret": settings.controller_secret,
        "profile": {"store-selected": True},
        "rules": [f"MATCH,{GROUP}"],
    }
    if settings.subscription_url:
        config["proxy-providers"] = {
            PROVIDER: {
                "type": "http",
                "url": settings.subscription_url,
                "path": f"./providers/{hashlib.sha256(settings.subscription_url.encode()).hexdigest()[:24]}.yaml",
                "interval": 3600,
                "health-check": {"enable": False},
            }
        }
        config["proxy-groups"] = [{"name": GROUP, "type": "select", "use": [PROVIDER]}]
    else:
        config["proxy-groups"] = [
            {"name": GROUP, "type": "select", "proxies": ["REJECT"]}
        ]
    return config


def save_proxy_settings(workdir: str | Path, settings: ProxySettings) -> None:
    _write_json(Path(workdir) / "proxy.json", settings.model_dump())


def initialize_proxy(workdir: str | Path) -> ProxySettings:
    settings = load_proxy_settings(workdir)
    config_path = Path(workdir) / "mihomo" / "config.yaml"
    if not config_path.is_file():
        _write_json(config_path, make_mihomo_config(settings))
    if not (Path(workdir) / "proxy.json").is_file():
        save_proxy_settings(workdir, settings)
    return settings


def get_saved_proxy_url(workdir: str | Path) -> str | None:
    settings = load_proxy_settings(workdir)
    if not settings.enabled:
        return None
    host = (
        f"[{settings.socks_host}]"
        if ":" in settings.socks_host
        else settings.socks_host
    )
    return f"socks5://{host}:{settings.socks_port}"


class MihomoProxyManager:
    def __init__(self, workdir: str | Path, settings: ProxySettings | None = None):
        self.workdir = Path(workdir)
        self.settings = settings or load_proxy_settings(workdir)

    def _require_saved_connection(self) -> None:
        if not (self.workdir / "proxy.json").is_file():
            return
        excluded = {"enabled", "selected_node"}
        saved = load_proxy_settings(self.workdir)
        if self.settings.model_dump(exclude=excluded) != saved.model_dump(
            exclude=excluded
        ):
            raise ProxyError("订阅或连接设置已更改，请先导入订阅以更新核心配置")

    async def _request(self, method: str, path: str, **kwargs):
        headers = {"Authorization": f"Bearer {self.settings.controller_secret}"}
        try:
            async with httpx.AsyncClient(
                base_url=self.settings.controller_url,
                headers=headers,
                timeout=45,
                trust_env=False,
            ) as client:
                response = await client.request(method, path, **kwargs)
                response.raise_for_status()
                return response.json() if response.content else {}
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise ProxyError(
                "无法连接代理核心，请先启动 Mihomo，并检查控制地址和端口"
            ) from exc
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in {401, 403}:
                raise ProxyError("代理核心控制密钥不正确，请检查高级连接设置") from exc
            raise ProxyError(
                "代理核心请求失败，请检查核心运行状态、控制地址和密钥"
            ) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise ProxyError(
                "代理核心请求失败，请检查核心运行状态、控制地址和密钥"
            ) from exc

    async def snapshot(self) -> dict:
        result = await self._request("GET", f"/proxies/{GROUP}")
        nodes = [
            name for name in result.get("all", []) if name not in {"DIRECT", "REJECT"}
        ]
        if not nodes:
            raise ProxyError("订阅没有可用节点，请检查订阅内容")
        return {"nodes": nodes, "selected": result.get("now", "")}

    async def import_subscription(self, url: str) -> dict:
        _http_url(url)
        candidate = ProxySettings(
            **(self.settings.model_dump() | {"subscription_url": url})
        )
        old_settings = load_proxy_settings(self.workdir)
        config_path = self.workdir / "mihomo" / "config.yaml"
        old_config = (
            json.loads(config_path.read_text(encoding="utf-8"))
            if config_path.is_file()
            else make_mihomo_config(old_settings)
        )
        new_config = make_mihomo_config(candidate)
        # Check reachability and authentication before changing core configuration.
        await self._request("GET", "/configs")
        try:
            await self._request(
                "PUT",
                "/configs",
                params={"force": "true"},
                json={"payload": json.dumps(new_config)},
            )
            await self._request("PUT", f"/providers/proxies/{PROVIDER}")
            result = await self.snapshot()
            if candidate.selected_node in result["nodes"]:
                await self._request(
                    "PUT", f"/proxies/{GROUP}", json={"name": candidate.selected_node}
                )
                result["selected"] = candidate.selected_node
            elif candidate.enabled:
                candidate.enabled = False
                candidate.selected_node = ""
            _write_json(config_path, new_config)
            save_proxy_settings(self.workdir, candidate)
        except Exception as exc:
            try:
                await self._request(
                    "PUT",
                    "/configs",
                    params={"force": "true"},
                    json={"payload": json.dumps(old_config)},
                )
                _write_json(config_path, old_config)
                save_proxy_settings(self.workdir, old_settings)
            except (ProxyError, OSError, ValueError):
                raise ProxyError(
                    "订阅导入失败，核心恢复也失败，请检查核心配置后重启"
                ) from exc
            raise ProxyError("订阅导入失败，已恢复原代理配置") from exc
        self.settings = candidate
        return result

    async def refresh_subscription(self) -> dict:
        self._require_saved_connection()
        if not self.settings.subscription_url:
            raise ProxyError("请先导入订阅")
        await self._request("PUT", f"/providers/proxies/{PROVIDER}")
        result = await self.snapshot()
        if self.settings.selected_node in result["nodes"]:
            await self._request(
                "PUT", f"/proxies/{GROUP}", json={"name": self.settings.selected_node}
            )
            result["selected"] = self.settings.selected_node
        elif self.settings.enabled:
            self.settings = self.settings.model_copy(
                update={"enabled": False, "selected_node": ""}
            )
            save_proxy_settings(self.workdir, self.settings)
        return result

    async def select_node(self, name: str) -> str:
        self._require_saved_connection()
        result = await self.snapshot()
        if name not in result["nodes"]:
            raise ProxyError("节点已失效，请刷新后重新选择")
        await self._request("PUT", f"/proxies/{GROUP}", json={"name": name})
        candidate = self.settings.model_copy(
            update={"selected_node": name, "enabled": True}
        )
        try:
            save_proxy_settings(self.workdir, candidate)
        except OSError as exc:
            await self._request(
                "PUT", f"/proxies/{GROUP}", json={"name": result["selected"]}
            )
            raise ProxyError("无法保存代理设置，已恢复原节点") from exc
        self.settings = candidate
        return name

    async def measure_delay(self, name: str) -> int:
        self._require_saved_connection()
        if not name:
            raise ProxyError("请先选择测速节点")
        encoded = quote(name, safe="")
        paths = (
            f"/providers/proxies/{PROVIDER}/{encoded}/healthcheck",
            f"/proxies/{encoded}/delay",
        )
        for index, path in enumerate(paths):
            try:
                result = await self._request(
                    "GET",
                    path,
                    params={
                        "url": "https://www.gstatic.com/generate_204",
                        "timeout": 8000,
                    },
                )
                break
            except ProxyError as exc:
                cause = exc.__cause__
                if isinstance(cause, httpx.HTTPStatusError):
                    status = cause.response.status_code
                    if status == 404:
                        if index == 0:
                            continue
                        raise ProxyError("测速节点已失效，请刷新节点后重试") from None
                    if status in {408, 500, 502, 503, 504}:
                        raise ProxyError(
                            "节点测速失败或超时，请稍后重试或更换节点"
                        ) from None
                if isinstance(cause, httpx.ReadTimeout):
                    raise ProxyError("节点测速超时，请稍后重试或更换节点") from None
                raise
        delay = result.get("delay") if isinstance(result, dict) else None
        if type(delay) is not int or delay <= 0:
            raise ProxyError("节点测速失败或超时")
        return delay

    def disable(self) -> None:
        self.settings.enabled = False
        save_proxy_settings(self.workdir, self.settings)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Initialize a dedicated Mihomo config")
    parser.add_argument("--workdir", type=Path, default=Path(".signer"))
    args = parser.parse_args()
    initialize_proxy(args.workdir)
    print(args.workdir / "mihomo" / "config.yaml")
