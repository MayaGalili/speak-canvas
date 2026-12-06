import json
import logging
import os
import stat
from pathlib import Path

import pytest
from mcp.shared.auth import OAuthToken

from speak_canvas import RedactingFilter
from speak_canvas.canva_client import CanvaAuth, FileTokenStorage, LoopbackOAuthFlow


async def test_token_storage_round_trip_and_permissions(tmp_path: Path) -> None:
    path = tmp_path / "tokens.json"
    storage = FileTokenStorage(path)
    assert await storage.get_tokens() is None
    await storage.set_tokens(OAuthToken(access_token="abc", token_type="Bearer"))
    loaded = await storage.get_tokens()
    assert loaded is not None and loaded.access_token == "abc"
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_status_not_connected_without_tokens(tmp_path: Path) -> None:
    assert CanvaAuth(tmp_path / "none.json").status().state == "not_connected"


def test_corrupt_token_file_is_not_connected(tmp_path: Path) -> None:
    path = tmp_path / "tokens.json"
    path.write_text("{not json", encoding="utf-8")
    assert CanvaAuth(path).status().state == "not_connected"


def test_status_connected_then_expired(tmp_path: Path) -> None:
    path = tmp_path / "tokens.json"
    path.write_text(json.dumps({"tokens": {"access_token": "x", "token_type": "Bearer"}}))
    auth = CanvaAuth(path)
    assert auth.status().state == "connected"
    auth.mark_expired()
    assert auth.status().state == "expired"


def test_callback_validation() -> None:
    flow = LoopbackOAuthFlow()
    flow._expected_state = "s1"
    ok = flow.validate_callback({"code": "c", "state": "s1", "error": None})
    assert ok.code == "c"
    with pytest.raises(RuntimeError, match="unexpected state"):
        flow.validate_callback({"code": "c", "state": "other", "error": None})
    with pytest.raises(RuntimeError, match="denied"):
        flow.validate_callback({"code": None, "state": None, "error": "access_denied"})
    with pytest.raises(RuntimeError, match="code"):
        flow.validate_callback({"code": None, "state": "s1", "error": None})


async def test_callback_times_out() -> None:
    flow = LoopbackOAuthFlow(timeout=0.4, port=0)
    with pytest.raises(TimeoutError):
        await flow.handle_callback()


def test_logs_never_contain_secrets(caplog: pytest.LogCaptureFixture) -> None:
    logger = logging.getLogger("speak_canvas.test_redaction")
    logger.addFilter(RedactingFilter())
    with caplog.at_level(logging.INFO, logger="speak_canvas.test_redaction"):
        logger.info("redirect https://www.canva.com/oauth/authorize?client_id=1&state=SECRET123")
        logger.info("got access_token=TOPSECRET and Bearer abc.def.ghi")
        logger.info("upload to https://upload.canva.example/upload/xyz?sig=ZZZ")
    text = caplog.text
    for secret in ("SECRET123", "TOPSECRET", "abc.def.ghi", "sig=ZZZ", "client_id=1"):
        assert secret not in text
