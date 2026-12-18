# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
"""Non-interactive Telegram authorization for the WebUI."""

import asyncio
import re
import time
from contextlib import suppress
from pathlib import Path

from pyrogram import errors
from pyrogram.types import User

from tg_signer import core

REQUEST_TIMEOUT = 30
LOGIN_TTL = 300
_pending_logins: set["TelegramLogin"] = set()


class LoginError(ValueError):
    """A login failure that can be displayed without exposing credentials."""


def _error_message(exc: Exception) -> str:
    if isinstance(exc, LoginError):
        return str(exc)
    if isinstance(exc, errors.FloodWait):
        return f"请求过于频繁，请等待 {exc.value} 秒后重试"
    if isinstance(exc, errors.PhoneNumberInvalid):
        return "手机号无效，请填写带国家区号的 Telegram 手机号"
    if isinstance(exc, errors.PhoneNumberBanned):
        return "该手机号已被 Telegram 禁用"
    if isinstance(exc, errors.PhoneCodeExpired):
        return "验证码已过期，请重新获取验证码"
    if isinstance(exc, errors.PhoneCodeInvalid):
        return "验证码错误，请重新输入"
    if isinstance(exc, errors.PasswordHashInvalid):
        return "两步验证密码错误，请重新输入"
    if isinstance(exc, (TimeoutError, ConnectionError)):
        return "连接 Telegram 超时或失败，请检查代理设置后重试"
    if isinstance(exc, OSError):
        return "连接或保存会话失败，请检查代理和工作目录后重试"
    if isinstance(exc, errors.RPCError):
        return "Telegram 未能完成登录，请稍后重试或使用官方客户端检查账号"
    return "登录未完成，请检查连接和工作目录后重试"


class TelegramLogin:
    def __init__(self, workdir: Path):
        self.workdir = Path(workdir)
        self.stage = "phone"
        self.message = "尚未登录"
        self.user: User | None = None
        self.expires_at = 0.0
        self._phone = ""
        self._phone_code_hash = ""
        self._worker: core.BaseUserWorker | None = None
        self._held_locks: list[asyncio.Lock] = []
        self._operation_lock = asyncio.Lock()
        self._connection_factory = None
        self._connections: list = []

    @property
    def expired(self) -> bool:
        return (
            self.stage in {"code", "password"} and time.monotonic() >= self.expires_at
        )

    def _touch(self) -> None:
        self.expires_at = time.monotonic() + LOGIN_TTL

    async def _request(self, coroutine):
        return await asyncio.wait_for(coroutine, timeout=REQUEST_TIMEOUT)

    def _track_connection(self, *args, **kwargs):
        connection = self._connection_factory(*args, **kwargs)
        self._connections.append(connection)
        return connection

    async def start(
        self, phone: str, account: str = "my_account", *, proxy: str | None = None
    ) -> None:
        async with self._operation_lock:
            phone = re.sub(r"[\s()-]", "", phone or "")
            account = (account or "").strip()
            if not re.fullmatch(r"\+[1-9][0-9]{5,14}", phone):
                raise LoginError("请填写带国家区号的手机号，例如 +8613800000000")
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", account):
                raise LoginError("账号名称只能包含字母、数字、下划线和短横线")
            await self._cleanup()
            self.stage = "phone"
            self.user = None
            try:
                self.workdir.mkdir(parents=True, exist_ok=True)
                worker = core.BaseUserWorker(
                    account=account,
                    session_dir=self.workdir,
                    workdir=self.workdir,
                    proxy=core.get_proxy(proxy, workdir=self.workdir),
                    loop=asyncio.get_running_loop(),
                )
                client = worker.app
                # Match core.login's lock order while waiting between form steps.
                locks = [
                    core._LOGIN_ASYNC_LOCKS.setdefault(client.key, asyncio.Lock()),
                    core._CLIENT_ASYNC_LOCKS.setdefault(client.key, asyncio.Lock()),
                ]
                if (
                    client.is_connected
                    or core._CLIENT_REFS.get(client.key, 0)
                    or any(lock.locked() for lock in locks)
                ):
                    raise LoginError("此账号正在登录或运行任务，请稍后重试")
                for lock in locks:
                    await lock.acquire()
                    self._held_locks.append(lock)
                self._worker = worker
                client.proxy = worker._proxy
                self._connection_factory = getattr(client, "connection_factory", None)
                if self._connection_factory is not None:
                    client.connection_factory = self._track_connection
                _pending_logins.add(self)
                self._phone = phone
                authorized = await self._request(client.connect())
                if authorized:
                    await self._finish(existing_session=True)
                    return
                sent = await self._request(client.send_phone_number_code(phone))
                if not sent.phone_code_hash:
                    raise LoginError("Telegram 未返回验证码信息，请重新尝试")
                self._phone_code_hash = sent.phone_code_hash
                self.stage = "code"
                self.message = "验证码已发送，请查看 Telegram 或短信"
                self._touch()
            except asyncio.CancelledError:
                await self._cleanup()
                self.stage = "phone"
                raise
            except Exception as exc:
                await self._fail(exc)

    async def _require_stage(self, expected: str) -> None:
        if self.expired:
            await self._cleanup()
            self.stage = "phone"
            self.message = "登录已超时，请重新获取验证码"
            raise LoginError(self.message)
        if self.stage != expected or self._worker is None:
            raise LoginError("请先获取验证码，再按步骤登录")

    async def submit_code(self, code: str) -> None:
        async with self._operation_lock:
            await self._require_stage("code")
            code = re.sub(r"\s", "", code or "")
            if not code:
                raise LoginError("请输入验证码")
            try:
                user = await self._request(
                    self._worker.app.sign_in(self._phone, self._phone_code_hash, code)
                )
                if not isinstance(user, User):
                    raise LoginError("该手机号尚未注册 Telegram，请先在官方客户端注册")
                await self._finish()
            except errors.SessionPasswordNeeded:
                self.stage = "password"
                self.message = "此账号已开启两步验证，请输入密码"
                self._touch()
            except errors.PhoneCodeInvalid as exc:
                self.message = _error_message(exc)
                raise LoginError(self.message) from None
            except asyncio.CancelledError:
                await self._cleanup()
                self.stage = "phone"
                raise
            except Exception as exc:
                await self._fail(exc)

    async def submit_password(self, password: str) -> None:
        async with self._operation_lock:
            await self._require_stage("password")
            if not password:
                raise LoginError("请输入两步验证密码")
            try:
                await self._request(self._worker.app.check_password(password))
                await self._finish()
            except errors.PasswordHashInvalid as exc:
                self.message = _error_message(exc)
                raise LoginError(self.message) from None
            except asyncio.CancelledError:
                await self._cleanup()
                self.stage = "phone"
                raise
            except Exception as exc:
                await self._fail(exc)

    async def _finish(self, *, existing_session: bool = False) -> None:
        worker = self._worker
        user = await self._request(worker.app.get_me())
        if (
            existing_session
            and user.phone_number
            and re.sub(r"\D", "", user.phone_number) != re.sub(r"\D", "", self._phone)
        ):
            raise LoginError("此账号名称已保存其他手机号，请在登录设置中更换账号名称")
        await self._request(worker.app.save_session_string())
        await self._request(worker.app.storage.save())
        worker.set_me(user)
        core._LOGIN_USERS.pop(worker.app.key, None)
        await self._cleanup()
        self.user = user
        self.stage = "success"
        self.message = f"已登录：{user.first_name or user.username or user.id}"

    async def _fail(self, exc: Exception) -> None:
        self.message = _error_message(exc)
        self.stage = "phone"
        await self._cleanup()
        raise LoginError(self.message) from None

    async def _cleanup(self) -> None:
        worker, self._worker = self._worker, None
        try:
            if worker is not None:
                client = worker.app
                if client.is_connected:
                    with suppress(Exception):
                        await asyncio.wait_for(client.disconnect(), timeout=5)
                # connect() can open SQLite and then fail before is_connected is set.
                if client.is_connected and client.session is not None:
                    with suppress(Exception):
                        await asyncio.wait_for(client.session.stop(), timeout=5)
                    client.is_connected = False
                # Kurigram can allocate a temporary connection before assigning session.
                for connection in self._connections:
                    with suppress(Exception):
                        await asyncio.wait_for(connection.close(), timeout=5)
                if self._connection_factory is not None:
                    client.connection_factory = self._connection_factory
                with suppress(Exception):
                    await client.storage.close()
                if core._CLIENT_INSTANCES.get(
                    client.key
                ) is client and not core._CLIENT_REFS.get(client.key, 0):
                    core._CLIENT_INSTANCES.pop(client.key, None)
        finally:
            for lock in reversed(self._held_locks):
                lock.release()
            self._held_locks.clear()
            self._connections.clear()
            self._connection_factory = None
            self._phone = ""
            self._phone_code_hash = ""
            self.expires_at = 0.0
            _pending_logins.discard(self)

    async def cancel(self) -> None:
        async with self._operation_lock:
            await self._cleanup()
            self.stage = "phone"
            self.user = None
            self.message = "登录已取消"


async def close_pending_logins() -> None:
    await asyncio.gather(*(login.cancel() for login in list(_pending_logins)))
