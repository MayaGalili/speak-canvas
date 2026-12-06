import asyncio
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from mcp.client.auth import AuthorizationCodeResult, OAuthClientProvider, TokenStorage
from mcp.shared.auth import OAuthClientInformationFull, OAuthClientMetadata, OAuthToken

CANVA_MCP_URL = "https://mcp.canva.com/mcp"
CALLBACK_PORT = 8765
REDIRECT_URI = f"http://127.0.0.1:{CALLBACK_PORT}/callback"
TOKEN_CACHE_PATH = Path(".canva_mcp_tokens.json")


class FileTokenStorage(TokenStorage):
    """Persist MCP OAuth tokens and dynamic client registration locally."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def _read(self) -> dict:
        if not self.path.exists():
            return {}
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}

    def _write(self, data: dict) -> None:
        self.path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    async def get_tokens(self) -> OAuthToken | None:
        raw = self._read().get("tokens")
        return OAuthToken.model_validate(raw) if raw else None

    async def set_tokens(self, tokens: OAuthToken) -> None:
        data = self._read()
        data["tokens"] = tokens.model_dump(mode="json")
        self._write(data)

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        raw = self._read().get("client_info")
        return OAuthClientInformationFull.model_validate(raw) if raw else None

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        data = self._read()
        data["client_info"] = client_info.model_dump(mode="json")
        self._write(data)


async def handle_redirect(authorization_url: str) -> None:
    """Open the Canva OAuth consent URL in the default browser."""
    print(f"Opening browser for Canva authorization:\n{authorization_url}")
    webbrowser.open(authorization_url)


async def handle_callback() -> AuthorizationCodeResult:
    """Listen on localhost for the OAuth authorization code redirect."""
    result: dict[str, str | None] = {"code": None, "state": None}
    done_event = threading.Event()

    class CallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path != "/callback":
                self.send_response(404)
                self.end_headers()
                return

            params = parse_qs(parsed.query)
            result["code"] = params.get("code", [None])[0]
            result["state"] = params.get("state", [None])[0]

            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(
                b"<html><body><h3>SpeakCanvas connected to Canva. You may close this tab.</h3></body></html>"
            )
            done_event.set()

        def log_message(self, format: str, *args) -> None:
            return

    server = HTTPServer(("127.0.0.1", CALLBACK_PORT), CallbackHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        while not done_event.is_set():
            await asyncio.sleep(0.2)
    finally:
        server.shutdown()
        server.server_close()

    if not result["code"]:
        raise RuntimeError("OAuth callback did not return an authorization code.")
    return AuthorizationCodeResult(code=result["code"], state=result["state"])


def create_oauth_provider() -> OAuthClientProvider:
    """Build an OAuthClientProvider configured for Canva Remote MCP."""
    storage = FileTokenStorage(TOKEN_CACHE_PATH)
    client_metadata = OAuthClientMetadata(
        client_name="SpeakCanvas",
        redirect_uris=[REDIRECT_URI],
        grant_types=["authorization_code", "refresh_token"],
        response_types=["code"],
        token_endpoint_auth_method="none",
    )
    return OAuthClientProvider(
        server_url=CANVA_MCP_URL,
        client_metadata=client_metadata,
        storage=storage,
        redirect_handler=handle_redirect,
        callback_handler=handle_callback,
    )