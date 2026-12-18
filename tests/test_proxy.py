# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
import json
from urllib.parse import unquote

import httpx
import pytest

from tg_signer.core import BaseUserWorker, get_proxy
from tg_signer.proxy import (
    MihomoProxyManager,
    ProxyError,
    ProxySettings,
    get_saved_proxy_url,
    initialize_proxy,
    load_proxy_settings,
    save_proxy_settings,
)


@pytest.fixture(autouse=True)
def isolated_proxy_environment(monkeypatch):
    for name in (
        "TG_PROXY",
        "TG_SIGNER_MIHOMO_API",
        "TG_SIGNER_MIHOMO_SECRET",
        "TG_SIGNER_SOCKS_HOST",
        "TG_SIGNER_SOCKS_PORT",
        "TG_SIGNER_PROXY_ALLOW_LAN",
    ):
        monkeypatch.delenv(name, raising=False)


def settings(**changes):
    return ProxySettings(
        **{
            "controller_url": "http://127.0.0.1:19090",
            "controller_secret": "test-controller-secret",
            "socks_host": "127.0.0.1",
            "socks_port": 17893,
            **changes,
        }
    )


@pytest.fixture
def controller(monkeypatch):
    class Controller:
        nodes = ["Hong Kong / 01", "JP-02"]
        selected = "Hong Kong / 01"
        config = None
        fail = None
        preflight_error = None
        preflight_status = 200

        def __init__(self):
            self.requests = []
            self.provider_delay_status = 200
            self.global_delay_status = 200
            self.delay_payload = {"delay": 47}
            self.delay_exception = None

        async def request(self, client, method, url, **kwargs):
            request = client.build_request(
                method,
                url,
                params=kwargs.get("params"),
                json=kwargs.get("json"),
            )
            path = unquote(request.url.path)
            self.requests.append((method, path, kwargs, request))
            if self.fail == (method, path):
                return httpx.Response(
                    503,
                    request=request,
                    json={"message": "fixture unavailable"},
                )
            if path == "/configs" and method == "GET":
                if self.preflight_error is not None:
                    raise self.preflight_error
                return httpx.Response(
                    self.preflight_status,
                    request=request,
                    json=self.config or {"mode": "rule", "mixed-port": 17893},
                )
            if path == "/configs" and method == "PUT":
                payload = kwargs["json"]["payload"]
                self.config = (
                    json.loads(payload) if isinstance(payload, str) else payload
                )
                return httpx.Response(204, request=request)
            if path == "/proxies/TG-SIGNER" and method == "GET":
                return httpx.Response(
                    200,
                    request=request,
                    json={"all": self.nodes, "now": self.selected},
                )
            if path == "/proxies/TG-SIGNER" and method == "PUT":
                selected = kwargs["json"]["name"]
                assert selected in self.nodes
                self.selected = selected
                return httpx.Response(204, request=request)
            if path == "/providers/proxies/tg-subscription" and method == "GET":
                return httpx.Response(
                    200,
                    request=request,
                    json={"proxies": [{"name": node} for node in self.nodes]},
                )
            if path == "/providers/proxies/tg-subscription" and method == "PUT":
                return httpx.Response(204, request=request)
            if method == "GET" and path.endswith(("/healthcheck", "/delay")):
                if self.delay_exception:
                    raise self.delay_exception
                status = (
                    self.provider_delay_status
                    if path.endswith("/healthcheck")
                    else self.global_delay_status
                )
                return httpx.Response(status, request=request, json=self.delay_payload)
            raise AssertionError(f"Unexpected controller request: {method} {path}")

    fixture = Controller()

    async def request(client, method, url, **kwargs):
        return await fixture.request(client, method, url, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "request", request)
    return fixture


def test_proxy_disabled_until_node_is_applied(tmp_path):
    initialize_proxy(tmp_path)

    assert get_saved_proxy_url(tmp_path) is None
    assert get_proxy(workdir=tmp_path) is None

    saved = settings(enabled=True, selected_node="JP-02")
    save_proxy_settings(tmp_path, saved)

    assert load_proxy_settings(tmp_path).selected_node == "JP-02"
    assert get_saved_proxy_url(tmp_path) == "socks5://127.0.0.1:17893"
    assert get_proxy(workdir=tmp_path)["port"] == 17893


@pytest.mark.asyncio
async def test_import_delegates_subscription_to_core_then_apply_persists_node(
    tmp_path, controller
):
    manager = MihomoProxyManager(tmp_path, settings=settings())
    url = "https://subscription.example/clash?token=fixture-token"

    result = await manager.import_subscription(url)

    assert result["nodes"] == controller.nodes
    assert load_proxy_settings(tmp_path).subscription_url == url
    assert get_saved_proxy_url(tmp_path) is None
    providers = controller.config["proxy-providers"]
    assert providers["tg-subscription"]["url"] == url
    assert controller.config["proxy-groups"][0]["use"] == ["tg-subscription"]

    await manager.select_node("JP-02")

    saved = load_proxy_settings(tmp_path)
    assert saved.enabled is True
    assert saved.selected_node == controller.selected == "JP-02"
    assert get_saved_proxy_url(tmp_path) == "socks5://127.0.0.1:17893"
    assert all(
        request.headers["Authorization"] == "Bearer test-controller-secret"
        for _, _, _, request in controller.requests
    )


@pytest.mark.asyncio
async def test_refresh_keeps_applied_node_and_proxy_enabled(tmp_path, controller):
    saved = settings(
        subscription_url="https://subscription.example/clash",
        selected_node="JP-02",
        enabled=True,
    )
    save_proxy_settings(tmp_path, saved)
    controller.selected = "JP-02"
    manager = MihomoProxyManager(tmp_path)

    result = await manager.refresh_subscription()

    assert result["selected"] == "JP-02"
    assert result["nodes"] == controller.nodes
    assert load_proxy_settings(tmp_path).enabled is True
    assert load_proxy_settings(tmp_path).selected_node == "JP-02"


@pytest.mark.asyncio
async def test_selection_failure_preserves_previous_persisted_choice(
    tmp_path, controller
):
    saved = settings(
        subscription_url="https://subscription.example/clash",
        enabled=True,
        selected_node="Hong Kong / 01",
    )
    save_proxy_settings(tmp_path, saved)
    controller.fail = ("PUT", "/proxies/TG-SIGNER")
    manager = MihomoProxyManager(tmp_path)

    with pytest.raises(ProxyError):
        await manager.select_node("JP-02")

    assert load_proxy_settings(tmp_path) == saved
    assert controller.selected == "Hong Kong / 01"


@pytest.mark.asyncio
async def test_import_failure_preserves_saved_subscription_and_choice(
    tmp_path, controller
):
    saved = settings(
        subscription_url="https://subscription.example/old?token=old-token",
        selected_node="JP-02",
        enabled=True,
    )
    save_proxy_settings(tmp_path, saved)
    controller.fail = ("PUT", "/configs")
    manager = MihomoProxyManager(tmp_path)

    with pytest.raises(ProxyError) as error:
        await manager.import_subscription(
            "https://subscription.example/new?token=private-token"
        )

    assert load_proxy_settings(tmp_path) == saved
    assert "private-token" not in str(error.value)
    assert "test-controller-secret" not in str(error.value)


@pytest.mark.asyncio
async def test_unavailable_core_does_not_attempt_import_or_rollback(
    tmp_path, controller
):
    saved = settings(
        subscription_url="https://subscription.example/old?token=old-token",
        selected_node="JP-02",
        enabled=True,
    )
    save_proxy_settings(tmp_path, saved)
    initialize_proxy(tmp_path)
    config_file = tmp_path / "mihomo" / "config.yaml"
    previous_config = config_file.read_bytes()
    previous_settings = (tmp_path / "proxy.json").read_bytes()
    controller.preflight_error = httpx.ConnectError(
        "fixture unavailable: private-token test-controller-secret"
    )

    with pytest.raises(ProxyError) as error:
        await MihomoProxyManager(tmp_path).import_subscription(
            "https://subscription.example/new?token=private-token"
        )

    assert "无法连接代理核心" in str(error.value)
    assert "恢复" not in str(error.value)
    assert "private-token" not in str(error.value)
    assert "test-controller-secret" not in str(error.value)
    assert (tmp_path / "proxy.json").read_bytes() == previous_settings
    assert config_file.read_bytes() == previous_config
    assert [(method, path) for method, path, _, _ in controller.requests] == [
        ("GET", "/configs")
    ]


@pytest.mark.parametrize("status", [401, 403])
@pytest.mark.asyncio
async def test_wrong_controller_secret_does_not_attempt_import_or_rollback(
    tmp_path, controller, status
):
    saved = settings(
        subscription_url="https://subscription.example/old?token=old-token",
        selected_node="JP-02",
        enabled=True,
    )
    save_proxy_settings(tmp_path, saved)
    initialize_proxy(tmp_path)
    config_file = tmp_path / "mihomo" / "config.yaml"
    previous_config = config_file.read_bytes()
    previous_settings = (tmp_path / "proxy.json").read_bytes()
    controller.preflight_status = status

    with pytest.raises(ProxyError) as error:
        await MihomoProxyManager(tmp_path).import_subscription(
            "https://subscription.example/new?token=private-token"
        )

    assert "控制密钥不正确" in str(error.value)
    assert "恢复" not in str(error.value)
    assert "private-token" not in str(error.value)
    assert "test-controller-secret" not in str(error.value)
    assert (tmp_path / "proxy.json").read_bytes() == previous_settings
    assert config_file.read_bytes() == previous_config
    assert [(method, path) for method, path, _, _ in controller.requests] == [
        ("GET", "/configs")
    ]


@pytest.mark.asyncio
async def test_provider_update_failure_after_preflight_restores_previous_config(
    tmp_path, controller
):
    saved = settings(
        subscription_url="https://subscription.example/old?token=old-token",
        selected_node="JP-02",
        enabled=True,
    )
    save_proxy_settings(tmp_path, saved)
    initialize_proxy(tmp_path)
    config_file = tmp_path / "mihomo" / "config.yaml"
    previous_config = config_file.read_bytes()
    previous_settings = (tmp_path / "proxy.json").read_bytes()
    controller.config = json.loads(previous_config)
    controller.fail = ("PUT", "/providers/proxies/tg-subscription")

    with pytest.raises(ProxyError) as error:
        await MihomoProxyManager(tmp_path).import_subscription(
            "https://subscription.example/new?token=private-token"
        )

    assert "已恢复原代理配置" in str(error.value)
    assert "private-token" not in str(error.value)
    assert "test-controller-secret" not in str(error.value)
    assert (tmp_path / "proxy.json").read_bytes() == previous_settings
    assert config_file.read_bytes() == previous_config
    assert controller.config == json.loads(previous_config)
    assert [(method, path) for method, path, _, _ in controller.requests] == [
        ("GET", "/configs"),
        ("PUT", "/configs"),
        ("PUT", "/providers/proxies/tg-subscription"),
        ("PUT", "/configs"),
    ]


@pytest.mark.asyncio
async def test_empty_import_restores_core_config_and_saved_state(tmp_path, controller):
    saved = settings(
        subscription_url="https://subscription.example/old",
        selected_node="JP-02",
        enabled=True,
    )
    save_proxy_settings(tmp_path, saved)
    initialize_proxy(tmp_path)
    config_file = tmp_path / "mihomo" / "config.yaml"
    previous_config = config_file.read_bytes()
    previous_settings = (tmp_path / "proxy.json").read_bytes()
    controller.nodes = []
    manager = MihomoProxyManager(tmp_path)

    with pytest.raises(ProxyError):
        await manager.import_subscription("https://subscription.example/empty")

    assert (tmp_path / "proxy.json").read_bytes() == previous_settings
    assert config_file.read_bytes() == previous_config
    assert controller.config == json.loads(previous_config)
    assert (
        sum(
            method == "PUT" and path == "/configs"
            for method, path, _, _ in controller.requests
        )
        == 2
    )


@pytest.mark.asyncio
async def test_import_disables_proxy_if_applied_node_was_removed(tmp_path, controller):
    save_proxy_settings(
        tmp_path,
        settings(
            subscription_url="https://subscription.example/old",
            selected_node="removed-node",
            enabled=True,
        ),
    )
    manager = MihomoProxyManager(tmp_path)

    result = await manager.import_subscription("https://subscription.example/new")

    assert result["nodes"] == controller.nodes
    saved = load_proxy_settings(tmp_path)
    assert saved.subscription_url == "https://subscription.example/new"
    assert saved.enabled is False
    assert saved.selected_node == ""
    assert get_saved_proxy_url(tmp_path) is None


@pytest.mark.asyncio
async def test_refresh_disables_proxy_if_applied_node_was_removed(tmp_path, controller):
    save_proxy_settings(
        tmp_path,
        settings(
            subscription_url="https://subscription.example/clash",
            selected_node="removed-node",
            enabled=True,
        ),
    )
    manager = MihomoProxyManager(tmp_path)

    result = await manager.refresh_subscription()

    assert result["nodes"] == controller.nodes
    saved = load_proxy_settings(tmp_path)
    assert saved.enabled is False
    assert saved.selected_node == ""
    assert get_saved_proxy_url(tmp_path) is None


@pytest.mark.asyncio
async def test_removed_node_cannot_be_applied(tmp_path, controller):
    manager = MihomoProxyManager(tmp_path, settings=settings())

    with pytest.raises((ValueError, RuntimeError)):
        await manager.select_node("missing-node")

    assert get_saved_proxy_url(tmp_path) is None
    assert not any(method == "PUT" for method, _, _, _ in controller.requests)


@pytest.mark.parametrize(
    "url",
    ["", "file:///tmp/subscription.yaml", "ftp://example.com/a", "not-a-url"],
)
@pytest.mark.asyncio
async def test_invalid_subscription_is_rejected_before_network(
    tmp_path, controller, url
):
    manager = MihomoProxyManager(tmp_path, settings=settings())

    with pytest.raises(ValueError):
        await manager.import_subscription(url)

    assert controller.requests == []
    assert get_saved_proxy_url(tmp_path) is None


@pytest.mark.asyncio
async def test_delay_measurement_works_for_node_with_slash(tmp_path, controller):
    manager = MihomoProxyManager(tmp_path, settings=settings())

    assert await manager.measure_delay("Hong Kong / 01") == 47
    assert controller.requests[0][1] == (
        "/providers/proxies/tg-subscription/Hong Kong / 01/healthcheck"
    )
    assert len(controller.requests) == 1


@pytest.mark.asyncio
async def test_provider_only_node_uses_provider_healthcheck_without_changing_selection(
    tmp_path, controller
):
    saved = settings(enabled=True, selected_node="SG 中文 / 01 | 低倍率")
    save_proxy_settings(tmp_path, saved)
    previous = (tmp_path / "proxy.json").read_bytes()
    controller.global_delay_status = 404

    assert await MihomoProxyManager(tmp_path).measure_delay(saved.selected_node) == 47

    method, path, kwargs, request = controller.requests[0]
    assert method == "GET" and path.endswith("/healthcheck")
    assert "/SG%20" in request.url.raw_path.decode()
    assert "%2F" in request.url.raw_path.decode()
    assert kwargs["params"]["timeout"] == 8000
    assert (tmp_path / "proxy.json").read_bytes() == previous
    assert len(controller.requests) == 1


@pytest.mark.asyncio
async def test_delay_falls_back_to_global_node_only_when_provider_is_missing(
    tmp_path, controller
):
    controller.provider_delay_status = 404
    manager = MihomoProxyManager(tmp_path, settings=settings())

    assert await manager.measure_delay("JP-02") == 47
    assert [path for _, path, _, _ in controller.requests] == [
        "/providers/proxies/tg-subscription/JP-02/healthcheck",
        "/proxies/JP-02/delay",
    ]


@pytest.mark.parametrize("status", [408, 500, 502, 503, 504])
@pytest.mark.asyncio
async def test_delay_failure_is_reported_as_node_failure(tmp_path, controller, status):
    controller.provider_delay_status = status
    manager = MihomoProxyManager(tmp_path, settings=settings())

    with pytest.raises(ProxyError, match="节点测速失败或超时"):
        await manager.measure_delay("JP-02")
    assert len(controller.requests) == 1


@pytest.mark.parametrize("status", [401, 403])
@pytest.mark.asyncio
async def test_delay_auth_failure_is_not_retried_or_reported_as_timeout(
    tmp_path, controller, status
):
    controller.provider_delay_status = status

    with pytest.raises(ProxyError, match="控制密钥不正确"):
        await MihomoProxyManager(tmp_path, settings=settings()).measure_delay("JP-02")
    assert len(controller.requests) == 1


@pytest.mark.asyncio
async def test_removed_delay_node_gets_actionable_error(tmp_path, controller):
    controller.provider_delay_status = controller.global_delay_status = 404

    with pytest.raises(ProxyError, match="测速节点已失效"):
        await MihomoProxyManager(tmp_path, settings=settings()).measure_delay("missing")


@pytest.mark.parametrize(
    "payload", [{"delay": 0}, {"delay": -1}, {"delay": True}, {"delay": "47"}, {}, []]
)
@pytest.mark.asyncio
async def test_delay_rejects_invalid_measurements(tmp_path, controller, payload):
    controller.delay_payload = payload

    with pytest.raises(ProxyError, match="节点测速失败或超时"):
        await MihomoProxyManager(tmp_path, settings=settings()).measure_delay("JP-02")


@pytest.mark.asyncio
async def test_delay_read_timeout_is_actionable(tmp_path, controller):
    controller.delay_exception = httpx.ReadTimeout("fixture-controller-secret")

    with pytest.raises(ProxyError, match="节点测速超时") as error:
        await MihomoProxyManager(tmp_path, settings=settings()).measure_delay("JP-02")
    assert "fixture-controller-secret" not in str(error.value)


@pytest.mark.asyncio
async def test_delay_does_not_use_unsaved_connection_edits(tmp_path, controller):
    saved = settings(enabled=True, selected_node="JP-02")
    save_proxy_settings(tmp_path, saved)
    edited = saved.model_copy(update={"socks_port": 17894})

    with pytest.raises(ProxyError, match="请先导入订阅"):
        await MihomoProxyManager(tmp_path, settings=edited).measure_delay("JP-02")
    assert controller.requests == []


def test_explicit_and_environment_proxy_override_saved_selection(tmp_path, monkeypatch):
    save_proxy_settings(tmp_path, settings(enabled=True, selected_node="JP-02"))
    monkeypatch.setenv("TG_PROXY", "http://env-proxy.example:8090")

    assert get_proxy(workdir=tmp_path)["hostname"] == "env-proxy.example"
    assert (
        get_proxy("socks5://explicit.example:1081", workdir=tmp_path)["hostname"]
        == "explicit.example"
    )


def test_disable_returns_to_direct_without_discarding_subscription(tmp_path):
    saved = settings(
        subscription_url="https://subscription.example/clash",
        enabled=True,
        selected_node="JP-02",
    )
    save_proxy_settings(tmp_path, saved)

    MihomoProxyManager(tmp_path).disable()

    assert get_saved_proxy_url(tmp_path) is None
    assert get_proxy(workdir=tmp_path) is None
    assert load_proxy_settings(tmp_path).subscription_url == saved.subscription_url
    assert load_proxy_settings(tmp_path).selected_node == "JP-02"


@pytest.mark.parametrize("operation", ["select", "refresh"])
@pytest.mark.parametrize(
    "changes",
    [
        {"subscription_url": "https://subscription.example/not-imported"},
        {"socks_port": 17894},
    ],
)
@pytest.mark.asyncio
async def test_unimported_connection_edits_cannot_apply_or_refresh_nodes(
    tmp_path, controller, operation, changes
):
    saved = settings(
        subscription_url="https://subscription.example/imported",
        selected_node="Hong Kong / 01",
        enabled=True,
    )
    save_proxy_settings(tmp_path, saved)
    proxy_file = tmp_path / "proxy.json"
    previous_bytes = proxy_file.read_bytes()
    edited = saved.model_copy(update=changes)
    manager = MihomoProxyManager(tmp_path, settings=edited)

    with pytest.raises(ProxyError):
        if operation == "select":
            await manager.select_node("JP-02")
        else:
            await manager.refresh_subscription()

    assert proxy_file.read_bytes() == previous_bytes
    assert load_proxy_settings(tmp_path) == saved
    assert controller.selected == "Hong Kong / 01"
    assert controller.requests == []


@pytest.mark.parametrize(("host", "port"), [("127.0.0.1", 17893), ("mihomo", 7893)])
def test_direct_worker_reads_applied_proxy_from_its_workdir(
    tmp_path, signer_factory, host, port
):
    save_proxy_settings(
        tmp_path,
        settings(
            socks_host=host,
            socks_port=port,
            enabled=True,
            selected_node="JP-02",
        ),
    )

    worker = signer_factory(cls=BaseUserWorker, workdir=tmp_path)

    assert worker.app.proxy.hostname == host
    assert worker.app.proxy.port == port


@pytest.mark.asyncio
async def test_new_subscription_uses_fresh_cache_before_listing_nodes(
    tmp_path, controller
):
    manager = MihomoProxyManager(tmp_path, settings=settings())
    await manager.import_subscription("https://subscription.example/first")
    first_cache = controller.config["proxy-providers"]["tg-subscription"]["path"]
    first_request_count = len(controller.requests)

    await manager.import_subscription("https://subscription.example/second")

    second_cache = controller.config["proxy-providers"]["tg-subscription"]["path"]
    assert first_cache != second_cache
    new_requests = [
        (method, path)
        for method, path, _, _ in controller.requests[first_request_count:]
    ]
    update_index = new_requests.index(("PUT", "/providers/proxies/tg-subscription"))
    listing_index = new_requests.index(("GET", "/proxies/TG-SIGNER"))
    assert update_index < listing_index
