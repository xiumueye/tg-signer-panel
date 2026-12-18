# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
"""Persistent panel credentials, independent of Telegram account credentials."""

import hashlib
import hmac
import json
import os
import secrets
import tempfile
from pathlib import Path


class PanelAuth:
    ITERATIONS = 600_000

    def __init__(self, workdir: Path | str, bootstrap_password: str = ""):
        self.path = Path(workdir).resolve() / "panel-auth.json"
        self.bootstrap_password = bootstrap_password

    def _load(self):
        if not self.path.exists():
            return None
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if (
                not isinstance(data, dict)
                or data.get("algorithm") != "pbkdf2_sha256"
                or data.get("iterations") != self.ITERATIONS
                or len(bytes.fromhex(data["salt"])) != 32
                or len(bytes.fromhex(data["digest"])) != 32
                or len(bytes.fromhex(data["session_token"])) != 32
            ):
                raise ValueError
            return data
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("面板密码文件无效，请从备份恢复 panel-auth.json") from exc

    @property
    def enabled(self) -> bool:
        return self._load() is not None or bool(self.bootstrap_password)

    @property
    def session_token(self) -> str:
        saved = self._load()
        if saved:
            return saved["session_token"]
        if not self.bootstrap_password:
            return ""
        return hashlib.sha256(
            ("tg-signer-panel-session:" + self.bootstrap_password).encode("utf-8")
        ).hexdigest()

    def verify(self, password: str) -> bool:
        saved = self._load()
        if saved:
            digest = hashlib.pbkdf2_hmac(
                "sha256",
                password.encode("utf-8"),
                bytes.fromhex(saved["salt"]),
                saved["iterations"],
            ).hex()
            return hmac.compare_digest(digest, saved["digest"])
        return hmac.compare_digest(
            password.encode("utf-8"), self.bootstrap_password.encode("utf-8")
        )

    def change_password(self, current: str, new: str, confirmation: str) -> None:
        if not self.verify(current):
            raise ValueError("当前密码错误")
        if new != confirmation:
            raise ValueError("两次输入的新密码不一致")
        if len(new) < 8 or not new.strip():
            raise ValueError("新密码至少需要 8 个字符")
        if len(new) > 256:
            raise ValueError("新密码不能超过 256 个字符")
        if self.verify(new):
            raise ValueError("新密码不能与当前密码相同")
        salt = secrets.token_bytes(32)
        saved = {
            "algorithm": "pbkdf2_sha256",
            "iterations": self.ITERATIONS,
            "salt": salt.hex(),
            "digest": hashlib.pbkdf2_hmac(
                "sha256", new.encode("utf-8"), salt, self.ITERATIONS
            ).hex(),
            "session_token": secrets.token_hex(32),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.path.parent,
                suffix=".tmp",
                delete=False,
            ) as handle:
                temporary = Path(handle.name)
                os.chmod(temporary, 0o600)
                json.dump(saved, handle, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
