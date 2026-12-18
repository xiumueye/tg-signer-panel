# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from pyrogram import errors
from pyrogram.types import User

from tg_signer import core
from tg_signer.proxy import ProxySettings, save_proxy_settings
from tg_signer.webui.telegram_login import LoginError, TelegramLogin

PHONE = "+15550000001"
CODE = "12345"
PASSWORD = "fixture-password"


class LoginClient:
    def __init__(self, workdir, name, proxy=None):
        self.workdir = Path(workdir)
        self.name = name
        self.key = str((self.workdir / name).resolve())
        self.proxy = proxy
        self.is_connected = False
        self.is_initialized = False
        self.session = None
        self.sleep_threshold = 10
        self.user = User(id=123456, first_name="Fixture", username="fixture_user")
        self.storage = SimpleNamespace(save=AsyncMock(), close=AsyncMock())
        self.connect = AsyncMock(side_effect=self._connect)
        self.disconnect = AsyncMock(side_effect=self._disconnect)
        self.send_phone_number_code = AsyncMock(
            return_value=SimpleNamespace(
                phone_code_hash="fixture-code-hash",
                type=SimpleNamespace(value="app"),
            )
        )
        self.sign_in = AsyncMock(return_value=self.user)
        self.check_password = AsyncMock(return_value=self.user)
        self.get_me = AsyncMock(return_value=self.user)
        self.save_session_string = AsyncMock()
        self.start = AsyncMock(side_effect=AssertionError("Interactive start called"))
        self.log_out = AsyncMock(side_effect=AssertionError("Logout called"))
        self.terminate = AsyncMock()

    async def _connect(self):
        self.is_connected = True
        return False

    async def _disconnect(self):
        self.is_connected = False


@pytest.fixture
def client_pool(tmp_path, monkeypatch):
    monkeypatch.delenv("TG_PROXY", raising=False)
    clients = {}
    calls = []

    def prepare(account="my_account"):
        client = LoginClient(tmp_path, account)
        clients[client.key] = client
        core._CLIENT_INSTANCES[client.key] = client
        return client

    def get_client(name="my_account", proxy=None, workdir=".", **kwargs):
        key = str((Path(workdir) / name).resolve())
        calls.append({"name": name, "proxy": proxy, "workdir": Path(workdir)})
        client = core._CLIENT_INSTANCES.get(key)
        if client is None:
            client = LoginClient(workdir, name, proxy)
            clients[key] = client
            core._CLIENT_INSTANCES[key] = client
        return client

    monkeypatch.setattr(core, "get_client", get_client)
    return SimpleNamespace(prepare=prepare, clients=clients, calls=calls)


def assert_released(client):
    assert not client.is_connected
    assert client.key not in core._CLIENT_INSTANCES
    for locks in (core._LOGIN_ASYNC_LOCKS, core._CLIENT_ASYNC_LOCKS):
        lock = locks.get(client.key)
        assert lock is None or not lock.locked()


@pytest.mark.asyncio
async def test_code_login_persists_user_and_releases_session(tmp_path, client_pool):
    client = client_pool.prepare()
    login = TelegramLogin(tmp_path)
    assert login.stage == "phone"
    client.connect.assert_not_awaited()

    await login.start(PHONE)

    assert login.stage == "code"
    client.send_phone_number_code.assert_awaited_once_with(PHONE)
    assert core._LOGIN_ASYNC_LOCKS[client.key].locked()
    assert core._CLIENT_ASYNC_LOCKS[client.key].locked()
    assert not (tmp_path / "users").exists()

    await login.submit_code(CODE)

    assert login.stage == "success"
    assert login.user.id == client.user.id
    client.sign_in.assert_awaited_once_with(PHONE, "fixture-code-hash", CODE)
    client.get_me.assert_awaited_once()
    client.save_session_string.assert_awaited_once()
    client.storage.save.assert_awaited_once()
    me = json.loads((tmp_path / "users" / "123456" / "me.json").read_text("utf-8"))
    assert me["id"] == client.user.id
    client.disconnect.assert_awaited_once()
    client.start.assert_not_awaited()
    client.log_out.assert_not_awaited()
    assert_released(client)


@pytest.mark.asyncio
async def test_existing_authorized_session_skips_code(tmp_path, client_pool):
    client = client_pool.prepare()
    client.user.phone_number = PHONE.lstrip("+")

    async def authorized():
        client.is_connected = True
        return True

    client.connect.side_effect = authorized
    login = TelegramLogin(tmp_path)

    await login.start(PHONE)

    assert login.stage == "success"
    client.send_phone_number_code.assert_not_awaited()
    client.sign_in.assert_not_awaited()
    assert_released(client)


@pytest.mark.asyncio
async def test_existing_phone_mismatch_can_retry_with_another_account(
    tmp_path, client_pool
):
    client = client_pool.prepare()
    client.user.phone_number = "15550000002"

    async def authorized():
        client.is_connected = True
        return True

    client.connect.side_effect = authorized
    login = TelegramLogin(tmp_path)

    with pytest.raises(LoginError):
        await login.start(PHONE)

    assert login.stage == "phone"
    client.save_session_string.assert_not_awaited()
    client.storage.save.assert_not_awaited()
    client.log_out.assert_not_awaited()
    assert not (tmp_path / "users").exists()
    assert_released(client)

    matching_client = client_pool.prepare("correct_account")
    matching_client.user.phone_number = PHONE.lstrip("+")

    async def matching_authorized():
        matching_client.is_connected = True
        return True

    matching_client.connect.side_effect = matching_authorized
    await login.start(PHONE, account="correct_account")

    assert login.stage == "success"
    matching_client.save_session_string.assert_awaited_once()
    assert (tmp_path / "users" / "123456" / "me.json").exists()
    assert_released(matching_client)


@pytest.mark.asyncio
async def test_two_factor_password_can_retry(tmp_path, client_pool):
    client = client_pool.prepare()
    client.sign_in.side_effect = errors.SessionPasswordNeeded()
    client.check_password.side_effect = [errors.PasswordHashInvalid(), client.user]
    login = TelegramLogin(tmp_path)
    await login.start(PHONE)

    await login.submit_code(CODE)

    assert login.stage == "password"
    client.save_session_string.assert_not_awaited()
    with pytest.raises(LoginError):
        await login.submit_password("wrong-password")
    assert login.stage == "password"
    assert client.is_connected
    client.disconnect.assert_not_awaited()

    await login.submit_password(PASSWORD)

    assert login.stage == "success"
    assert client.check_password.await_args.args == (PASSWORD,)
    assert_released(client)


@pytest.mark.asyncio
async def test_wrong_code_keeps_session_for_retry(tmp_path, client_pool):
    client = client_pool.prepare()
    client.sign_in.side_effect = [errors.PhoneCodeInvalid(), client.user]
    login = TelegramLogin(tmp_path)
    await login.start(PHONE)

    with pytest.raises(LoginError):
        await login.submit_code("00000")

    assert login.stage == "code"
    assert client.is_connected
    client.disconnect.assert_not_awaited()
    await login.submit_code(CODE)
    assert login.stage == "success"
    assert_released(client)


@pytest.mark.asyncio
async def test_expired_code_requires_new_login(tmp_path, client_pool):
    client = client_pool.prepare()
    client.sign_in.side_effect = errors.PhoneCodeExpired()
    login = TelegramLogin(tmp_path)
    await login.start(PHONE)

    with pytest.raises(LoginError):
        await login.submit_code(CODE)

    assert login.stage == "phone"
    assert not (tmp_path / "users").exists()
    client.log_out.assert_not_awaited()
    assert_released(client)


@pytest.mark.parametrize(
    "exception",
    [errors.PhoneNumberInvalid(), errors.PhoneNumberBanned(), errors.FloodWait(60)],
)
@pytest.mark.asyncio
async def test_send_code_errors_cleanup(tmp_path, client_pool, exception):
    client = client_pool.prepare()
    client.send_phone_number_code.side_effect = exception
    login = TelegramLogin(tmp_path)

    with pytest.raises(LoginError):
        await login.start(PHONE)

    assert login.stage == "phone"
    client.log_out.assert_not_awaited()
    assert_released(client)


@pytest.mark.asyncio
async def test_connection_timeout_releases_locks(tmp_path, client_pool):
    client = client_pool.prepare()
    client.connect.side_effect = asyncio.TimeoutError()
    login = TelegramLogin(tmp_path)

    with pytest.raises(LoginError):
        await login.start(PHONE)

    assert login.stage == "phone"
    client.send_phone_number_code.assert_not_awaited()
    client.log_out.assert_not_awaited()
    assert_released(client)


@pytest.mark.asyncio
async def test_partial_connection_is_closed_and_factory_restored(tmp_path, client_pool):
    client = client_pool.prepare()
    connection = SimpleNamespace(close=AsyncMock())
    factory_calls = []

    def original_factory(*args, **kwargs):
        factory_calls.append((args, kwargs))
        return connection

    client.connection_factory = original_factory

    async def partial_connect():
        assert client.connection_factory is not original_factory
        allocated = client.connection_factory("fixture-address", port=443)
        assert allocated is connection
        raise asyncio.TimeoutError()

    client.connect.side_effect = partial_connect
    login = TelegramLogin(tmp_path)

    with pytest.raises(LoginError):
        await login.start(PHONE)

    assert factory_calls == [(("fixture-address",), {"port": 443})]
    connection.close.assert_awaited_once()
    assert client.connection_factory is original_factory
    assert login.stage == "phone"
    client.disconnect.assert_not_awaited()
    client.send_phone_number_code.assert_not_awaited()
    client.log_out.assert_not_awaited()
    assert_released(client)


@pytest.mark.asyncio
async def test_saved_proxy_and_workdir_are_used(tmp_path, client_pool):
    save_proxy_settings(
        tmp_path,
        ProxySettings(
            enabled=True,
            selected_node="Fixture node",
            socks_host="127.0.0.1",
            socks_port=17893,
        ),
    )
    login = TelegramLogin(tmp_path)
    try:
        await login.start(PHONE, account="hourly_account")
        call = client_pool.calls[-1]
        assert call["name"] == "hourly_account"
        assert call["workdir"].resolve() == tmp_path.resolve()
        assert call["proxy"]["scheme"] == "socks5"
        assert call["proxy"]["hostname"] == "127.0.0.1"
        assert call["proxy"]["port"] == 17893
    finally:
        await login.cancel()


@pytest.mark.asyncio
async def test_temporary_proxy_overrides_saved_selection(tmp_path, client_pool):
    save_proxy_settings(
        tmp_path,
        ProxySettings(
            enabled=True,
            selected_node="Saved fixture node",
            socks_host="127.0.0.1",
            socks_port=17893,
        ),
    )
    login = TelegramLogin(tmp_path)
    try:
        await login.start(PHONE, proxy="socks5://127.0.0.1:17894")
        call = client_pool.calls[-1]
        assert call["proxy"]["port"] == 17894
        client = client_pool.clients[str((tmp_path / "my_account").resolve())]
        assert client.proxy["port"] == 17894
    finally:
        await login.cancel()


@pytest.mark.asyncio
async def test_expired_login_does_not_attempt_authentication(tmp_path, client_pool):
    client = client_pool.prepare()
    login = TelegramLogin(tmp_path)
    await login.start(PHONE)
    login.expires_at = 0.0
    assert login.expired

    with pytest.raises(LoginError):
        await login.submit_code(CODE)

    assert login.stage == "phone"
    client.sign_in.assert_not_awaited()
    assert_released(client)


@pytest.mark.asyncio
async def test_cancelled_request_releases_owned_client(tmp_path, client_pool):
    client = client_pool.prepare()
    connected = asyncio.Event()

    async def blocked_connect():
        client.is_connected = True
        connected.set()
        await asyncio.Future()

    client.connect.side_effect = blocked_connect
    login = TelegramLogin(tmp_path)
    request = asyncio.create_task(login.start(PHONE))
    await asyncio.wait_for(connected.wait(), timeout=1)

    request.cancel()
    with pytest.raises(asyncio.CancelledError):
        await request

    assert login.stage == "phone"
    client.disconnect.assert_awaited_once()
    client.send_phone_number_code.assert_not_awaited()
    assert_released(client)


@pytest.mark.asyncio
async def test_second_pending_login_cannot_take_over_account(tmp_path, client_pool):
    client = client_pool.prepare()
    first = TelegramLogin(tmp_path)
    second = TelegramLogin(tmp_path)
    await first.start(PHONE)
    try:
        with pytest.raises(LoginError):
            await second.start(PHONE)
        assert first.stage == "code"
        assert client.is_connected
        client.disconnect.assert_not_awaited()
        assert core._LOGIN_ASYNC_LOCKS[client.key].locked()
        assert core._CLIENT_ASYNC_LOCKS[client.key].locked()
    finally:
        await first.cancel()
        await second.cancel()
    assert_released(client)


@pytest.mark.parametrize("busy_state", ["connected", "referenced"])
@pytest.mark.asyncio
async def test_running_worker_client_is_untouched(tmp_path, client_pool, busy_state):
    client = client_pool.prepare()
    if busy_state == "connected":
        client.is_connected = True
    else:
        core._CLIENT_REFS[client.key] = 1
    login = TelegramLogin(tmp_path)

    with pytest.raises(LoginError):
        await login.start(PHONE)
    await login.cancel()

    assert core._CLIENT_INSTANCES[client.key] is client
    client.connect.assert_not_awaited()
    client.disconnect.assert_not_awaited()
    client.storage.close.assert_not_awaited()
    client.log_out.assert_not_awaited()
    if busy_state == "connected":
        assert client.is_connected
    else:
        assert core._CLIENT_REFS[client.key] == 1


@pytest.mark.parametrize("phone", ["", "13800138000", "@chatuserfl_bot", "+123abc"])
@pytest.mark.asyncio
async def test_invalid_phone_never_connects(tmp_path, client_pool, phone):
    login = TelegramLogin(tmp_path)

    with pytest.raises(LoginError):
        await login.start(phone)

    assert login.stage == "phone"
    assert not client_pool.calls


@pytest.mark.parametrize("account", ["../acct", "..\\acct", "a/b", "a b", "C:\\acct"])
@pytest.mark.asyncio
async def test_account_cannot_escape_workdir(tmp_path, client_pool, account):
    login = TelegramLogin(tmp_path)

    with pytest.raises(LoginError):
        await login.start(PHONE, account=account)

    assert login.stage == "phone"
    assert not client_pool.calls


@pytest.mark.asyncio
async def test_cancel_does_not_logout_or_persist_user(tmp_path, client_pool):
    client = client_pool.prepare()
    login = TelegramLogin(tmp_path)
    await login.start(PHONE)

    await login.cancel()
    await login.cancel()

    assert login.stage == "phone"
    assert not (tmp_path / "users").exists()
    client.save_session_string.assert_not_awaited()
    client.disconnect.assert_awaited_once()
    client.log_out.assert_not_awaited()
    assert_released(client)


@pytest.mark.parametrize("operation", ["submit_code", "submit_password"])
@pytest.mark.asyncio
async def test_out_of_order_steps_do_not_connect(tmp_path, client_pool, operation):
    login = TelegramLogin(tmp_path)

    with pytest.raises(LoginError):
        await getattr(login, operation)(CODE)

    assert login.stage == "phone"
    assert not client_pool.calls


@pytest.mark.asyncio
async def test_unregistered_number_is_not_reported_as_logged_in(tmp_path, client_pool):
    client = client_pool.prepare()
    client.sign_in.return_value = False
    login = TelegramLogin(tmp_path)
    await login.start(PHONE)

    with pytest.raises(LoginError):
        await login.submit_code(CODE)

    assert login.stage == "phone"
    client.get_me.assert_not_awaited()
    client.save_session_string.assert_not_awaited()
    assert not (tmp_path / "users").exists()
    assert_released(client)


@pytest.mark.asyncio
async def test_unexpected_error_does_not_expose_credentials(
    tmp_path, client_pool, caplog
):
    client = client_pool.prepare()
    secret = "fixture-phone-code-hash-and-password"
    client.send_phone_number_code.side_effect = RuntimeError(secret)
    login = TelegramLogin(tmp_path)

    with pytest.raises(LoginError) as raised:
        await login.start(PHONE)

    assert secret not in str(raised.value)
    assert secret not in login.message
    assert secret not in caplog.text
    assert login.stage == "phone"
    assert_released(client)


@pytest.mark.asyncio
async def test_failed_persistence_is_not_success(tmp_path, client_pool):
    client = client_pool.prepare()
    client.save_session_string.side_effect = OSError("fixture-storage-failure")
    login = TelegramLogin(tmp_path)
    await login.start(PHONE)

    with pytest.raises(LoginError):
        await login.submit_code(CODE)

    assert login.stage == "phone"
    client.log_out.assert_not_awaited()
    assert_released(client)
