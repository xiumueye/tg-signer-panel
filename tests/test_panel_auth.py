# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
"""Panel password lifecycle and readable account identities using offline data."""

import json
import sqlite3
from contextlib import closing
from unittest.mock import patch

import pytest

from tg_signer.webui.data import account_labels
from tg_signer.webui.panel_auth import PanelAuth
from tg_signer.webui.task_list import build_account_rows


def test_password_change_persists_and_revokes_old_password_and_token(tmp_path):
    auth = PanelAuth(tmp_path, "fixture-initial")
    old_token = auth.session_token
    assert auth.enabled and auth.verify("fixture-initial")
    auth.change_password("fixture-initial", "fixture-new-密码", "fixture-new-密码")
    restarted = PanelAuth(tmp_path, "fixture-initial")
    assert restarted.verify("fixture-new-密码")
    assert not restarted.verify("fixture-initial")
    assert restarted.session_token != old_token
    assert PanelAuth(tmp_path).enabled
    saved = auth.path.read_text(encoding="utf-8")
    assert "fixture-initial" not in saved and "fixture-new" not in saved
    assert json.loads(saved)["algorithm"] == "pbkdf2_sha256"
    assert not list(tmp_path.glob("*.tmp"))


@pytest.mark.parametrize(
    "current,new,confirmation,error",
    [
        ("wrong", "fixture-new", "fixture-new", "当前密码错误"),
        ("fixture-initial", "fixture-new", "different", "不一致"),
        ("fixture-initial", "short", "short", "8 个字符"),
        ("fixture-initial", "fixture-initial", "fixture-initial", "相同"),
    ],
)
def test_invalid_change_preserves_password(tmp_path, current, new, confirmation, error):
    auth = PanelAuth(tmp_path, "fixture-initial")
    with pytest.raises(ValueError, match=error):
        auth.change_password(current, new, confirmation)
    assert not auth.path.exists()
    assert auth.verify("fixture-initial")


def test_failed_atomic_replace_preserves_current_password(tmp_path):
    auth = PanelAuth(tmp_path, "fixture-initial")
    auth.change_password("fixture-initial", "fixture-current", "fixture-current")
    before = auth.path.read_bytes()
    with patch("tg_signer.webui.panel_auth.os.replace", side_effect=OSError):
        with pytest.raises(OSError):
            auth.change_password("fixture-current", "fixture-next", "fixture-next")
    assert auth.path.read_bytes() == before
    assert auth.verify("fixture-current")
    assert not list(tmp_path.glob("*.tmp"))


def test_corrupt_password_file_does_not_fall_back_to_bootstrap(tmp_path):
    auth = PanelAuth(tmp_path, "fixture-initial")
    auth.path.write_text("{}")
    with pytest.raises(ValueError, match="密码文件无效"):
        auth.verify("fixture-initial")


def test_first_password_can_enable_previously_open_panel(tmp_path):
    auth = PanelAuth(tmp_path)
    assert not auth.enabled
    auth.change_password("", "fixture-initial", "fixture-initial")
    assert auth.enabled and auth.verify("fixture-initial")


def test_labels_use_session_identity_and_keep_selected_alias(tmp_path):
    for name, user_id in (
        ("my_account", 1001),
        ("account_2", 1002),
        ("account_3", 1003),
    ):
        with closing(sqlite3.connect(tmp_path / f"{name}.session")) as db:
            db.execute("CREATE TABLE sessions (user_id INTEGER, is_bot INTEGER)")
            db.execute("INSERT INTO sessions VALUES (?, 0)", (user_id,))
            db.commit()
    profile = tmp_path / "users/1001/me.json"
    profile.parent.mkdir(parents=True)
    profile.write_text(
        json.dumps({"first_name": "枫", "last_name": "测试", "id": 9999})
    )
    second = tmp_path / "users/1002/me.json"
    second.parent.mkdir(parents=True)
    second.write_text("broken json")
    before = {p.name: p.read_bytes() for p in tmp_path.glob("*.session")}
    labels = account_labels(tmp_path)
    assert labels == {
        "my_account": "枫 测试 · 1001",
        "account_2": "Telegram账号 · 1002",
        "account_3": "Telegram账号 · 1003",
    }
    row = build_account_rows({}, ["my_account"], labels)[0]
    assert row["account"] == "my_account" and row["label"] == "枫 测试 · 1001"
    assert {p.name: p.read_bytes() for p in tmp_path.glob("*.session")} == before
    from tg_signer.webui.task_accounts import TaskAccountSelector

    selector = TaskAccountSelector()
    selector.load(tmp_path, "chatuserfl_hourly")
    assert selector.accounts.options["my_account"] == "枫 测试 · 1001"
    assert selector.settings()["accounts"] == ["my_account"]
