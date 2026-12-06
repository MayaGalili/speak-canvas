"""SpeakCanvas: local photo curation and Canva album builder."""

from __future__ import annotations

import logging
import re

_SECRET_PATTERNS = (
    re.compile(r"(access_token|refresh_token|id_token|client_secret|code|state)=[^&\s\"']+", re.I),
    re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=-]+", re.I),
    re.compile(r"https?://\S*(?:upload|oauth|authorize)\S*", re.I),
)


class RedactingFilter(logging.Filter):
    """Mask token-like values, authorization URLs, and upload URLs in log messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        for pattern in _SECRET_PATTERNS:
            message = pattern.sub(_mask, message)
        record.msg = message
        record.args = None
        return True


def _mask(match: re.Match[str]) -> str:
    text = match.group(0)
    if "=" in text and not text.lower().startswith("http"):
        return text.split("=", 1)[0] + "=[redacted]"
    if text.lower().startswith("bearer"):
        return match.group(1) + "[redacted]"
    return "[redacted-url]"


def configure_logging(level: int = logging.INFO) -> None:
    """Configure English, secret-redacting logging for the whole package."""
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handler.addFilter(RedactingFilter())
    package_logger = logging.getLogger("speak_canvas")
    package_logger.handlers = [handler]
    package_logger.setLevel(level)
    package_logger.propagate = False


def main() -> None:
    """Entry point for the `speak-canvas` command."""
    configure_logging()
    from speak_canvas.app import main as run_app

    run_app()
