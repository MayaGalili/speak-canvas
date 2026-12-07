"""Canva Remote MCP client: OAuth, MCP session, uploads, design creation, and page editing.

All Canva access goes through the official Canva Remote MCP server. The only other network
call is the binary POST to the pre-signed `uploadUrl` that the `create-upload-url` tool returns.
Tokens, authorization URLs, and upload URLs are never logged.
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import os
import threading
import time
import webbrowser
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import httpx2
from mcp import ClientSession
from mcp.client.auth import AuthorizationCodeResult, OAuthClientProvider, TokenStorage
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.auth import OAuthClientInformationFull, OAuthClientMetadata, OAuthToken
from PIL import Image, ImageOps

from speak_canvas.layout_engine import STYLE_SPECS, build_layout
from speak_canvas.models import (
    ASPECT_WARNING_TOLERANCE,
    UPLOAD_SIZE_CAP_BYTES,
    AlbumLayout,
    AlbumSettings,
    ApprovedPhoto,
    CanvaConnection,
    FlowDirection,
    GeneratedAlbum,
    GenerationError,
    GenerationProgress,
    GenerationStep,
    PageLayout,
    ReconnectRequired,
)
from speak_canvas.rtl_text import RLM, contains_hebrew, prepare_text

logger = logging.getLogger(__name__)

CANVA_MCP_URL = "https://mcp.canva.com/mcp"
CALLBACK_PORT = 8765
REDIRECT_URI = f"http://127.0.0.1:{CALLBACK_PORT}/callback"
TOKEN_CACHE_PATH = Path(".canva_mcp_tokens.json")
CALLBACK_TIMEOUT_SECONDS = 180.0
UPLOAD_CONCURRENCY = 2
UPLOAD_RETRIES = 3
UPLOAD_MAX_LONG_EDGE = 4096
MAX_POLLS = 60
MAX_POLL_SECONDS = 300.0

Sleep = Callable[[float], Awaitable[None]]
ProgressCallback = Callable[[GenerationProgress], None]


# --------------------------------------------------------------------------------------
# OAuth: token storage and loopback callback
# --------------------------------------------------------------------------------------


class FileTokenStorage(TokenStorage):
    """Persist MCP OAuth tokens and dynamic client registration in a local, private file."""

    def __init__(self, path: Path = TOKEN_CACHE_PATH) -> None:
        self.path = path

    def _read(self) -> dict[str, Any]:
        if not self.path.exists():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write(self, data: dict[str, Any]) -> None:
        self.path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        try:
            os.chmod(self.path, 0o600)
        except OSError:  # pragma: no cover - not supported on every platform
            logger.warning("Could not restrict permissions on the token file.")

    def has_tokens(self) -> bool:
        return bool(self._read().get("tokens"))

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


_SUCCESS_PAGE = (
    b"<html><head><meta charset='utf-8'></head><body style='font-family:sans-serif;"
    b"text-align:center;padding-top:15vh'><h2>SpeakCanvas is connected to Canva.</h2>"
    b"<p>You can close this tab and return to the app.</p></body></html>"
)


class LoopbackOAuthFlow:
    """Opens the consent page and waits for the redirect on 127.0.0.1."""

    def __init__(
        self, timeout: float = CALLBACK_TIMEOUT_SECONDS, port: int = CALLBACK_PORT
    ) -> None:
        self.timeout = timeout
        self.port = port
        self._expected_state: str | None = None

    async def handle_redirect(self, authorization_url: str) -> None:
        query = parse_qs(urlparse(authorization_url).query)
        self._expected_state = query.get("state", [None])[0]
        logger.info("Opening the browser for Canva authorization.")
        webbrowser.open(authorization_url)

    async def handle_callback(self) -> AuthorizationCodeResult:
        result: dict[str, str | None] = {"code": None, "state": None, "error": None}
        done = threading.Event()

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 - required name
                parsed = urlparse(self.path)
                if parsed.path != "/callback":
                    self.send_response(404)
                    self.end_headers()
                    return
                params = parse_qs(parsed.query)
                result["code"] = params.get("code", [None])[0]
                result["state"] = params.get("state", [None])[0]
                result["error"] = params.get("error", [None])[0]
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(_SUCCESS_PAGE)
                done.set()

            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                return

        server = HTTPServer(("127.0.0.1", self.port), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        deadline = time.monotonic() + self.timeout
        try:
            while not done.is_set():
                if time.monotonic() > deadline:
                    raise TimeoutError("Canva authorization timed out.")
                await asyncio.sleep(0.2)
        finally:
            server.shutdown()
            server.server_close()
        return self.validate_callback(result)

    def validate_callback(self, result: dict[str, str | None]) -> AuthorizationCodeResult:
        if result.get("error"):
            raise RuntimeError("Canva authorization was denied or cancelled.")
        code = result.get("code")
        if not code:
            raise RuntimeError("Canva authorization did not return a code.")
        if self._expected_state is not None and result.get("state") != self._expected_state:
            raise RuntimeError("Canva authorization returned an unexpected state.")
        return AuthorizationCodeResult(code=code, state=result.get("state"))


def create_oauth_provider(
    storage: TokenStorage | None = None, flow: LoopbackOAuthFlow | None = None
) -> OAuthClientProvider:
    """Build an OAuthClientProvider configured for Canva Remote MCP."""
    flow = flow or LoopbackOAuthFlow()
    metadata = OAuthClientMetadata(
        client_name="SpeakCanvas",
        redirect_uris=[REDIRECT_URI],  # type: ignore[list-item]
        grant_types=["authorization_code", "refresh_token"],
        response_types=["code"],
        token_endpoint_auth_method="none",
    )
    return OAuthClientProvider(
        server_url=CANVA_MCP_URL,
        client_metadata=metadata,
        storage=storage or FileTokenStorage(),
        redirect_handler=flow.handle_redirect,
        callback_handler=flow.handle_callback,
    )


class CanvaAuth:
    """Connection status and OAuth provider for the app."""

    def __init__(self, token_path: Path = TOKEN_CACHE_PATH) -> None:
        self.token_path = token_path
        self.storage = FileTokenStorage(token_path)
        self._expired = False
        self._provider: OAuthClientProvider | None = None

    def status(self) -> CanvaConnection:
        """Connection state from the local token cache. Makes no network call."""
        if not self.storage.has_tokens():
            return CanvaConnection("not_connected", self.token_path)
        if self._expired:
            return CanvaConnection("expired", self.token_path)
        return CanvaConnection("connected", self.token_path)

    def mark_expired(self) -> None:
        self._expired = True

    def provider(self) -> OAuthClientProvider:
        if self._provider is None:
            self._provider = create_oauth_provider(self.storage)
        return self._provider

    async def connect(self) -> CanvaConnection:
        """Run the consent flow (if needed) by opening and initializing an MCP session."""
        self._provider = None  # fresh flow state
        self._expired = False
        async with open_session(self):
            pass
        return self.status()


@asynccontextmanager
async def open_session(auth: CanvaAuth) -> AsyncIterator[ClientSession]:
    """Open an initialized Canva MCP session.

    `streamable_http_client` yields a 2-tuple `(read_stream, write_stream)`.
    """
    try:
        async with httpx2.AsyncClient(auth=auth.provider(), timeout=httpx2.Timeout(60.0)) as client:
            async with streamable_http_client(CANVA_MCP_URL, http_client=client) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    yield session
    except Exception as error:
        if _looks_unauthorized(error):
            auth.mark_expired()
            raise ReconnectRequired("Canva access expired. Please connect again.") from error
        raise


def _looks_unauthorized(error: BaseException) -> bool:
    text = f"{type(error).__name__} {error}".lower()
    return any(marker in text for marker in ("401", "unauthorized", "invalid_token"))


# --------------------------------------------------------------------------------------
# Tool-call helpers
# --------------------------------------------------------------------------------------


class ToolCallError(Exception):
    """An MCP tool call returned an error result."""


def extract_tool_json(result: Any) -> dict[str, Any]:
    """Parse the JSON text content of an MCP tool result."""
    for item in getattr(result, "content", None) or []:
        if getattr(item, "type", None) == "text":
            try:
                data = json.loads(item.text)
            except json.JSONDecodeError:
                return {"raw_text": item.text}
            return data if isinstance(data, dict) else {"value": data}
    return {}


async def call_tool(
    session: Any, name: str, arguments: dict[str, Any], intent: str
) -> dict[str, Any]:
    """Call an MCP tool with a user_intent and return its parsed JSON."""
    result = await session.call_tool(name, {**arguments, "user_intent": intent})
    data = extract_tool_json(result)
    if getattr(result, "isError", False):
        message = str(data.get("raw_text") or data.get("error") or data.get("message") or "error")
        raise ToolCallError(f"{name} failed: {message[:200]}")
    return data


def _walk(data: Any) -> Iterator[dict[str, Any]]:
    """Yield every dict nested in a JSON-like value, in document order."""
    if isinstance(data, dict):
        yield data
        for value in data.values():
            yield from _walk(value)
    elif isinstance(data, list):
        for value in data:
            yield from _walk(value)


# --------------------------------------------------------------------------------------
# Uploads
# --------------------------------------------------------------------------------------


def prepare_upload_bytes(path: Path, cap: int = UPLOAD_SIZE_CAP_BYTES) -> bytes:
    """Original bytes, or a downscaled JPEG copy when the file is larger than the cap."""
    if path.stat().st_size <= cap:
        return path.read_bytes()
    with Image.open(path) as opened:
        image = ImageOps.exif_transpose(opened).convert("RGB")
    image.thumbnail((UPLOAD_MAX_LONG_EDGE, UPLOAD_MAX_LONG_EDGE))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=90)
    return buffer.getvalue()


async def upload_photo(session: Any, http: Any, path: Path, sleep: Sleep = asyncio.sleep) -> str:
    """Upload one photo and return its Canva asset id. Retries with backoff."""
    last_error = "unknown error"
    for attempt in range(1, UPLOAD_RETRIES + 1):
        try:
            meta = await call_tool(
                session, "create-upload-url", {}, "Get an upload URL for an album photo"
            )
            upload_url = meta.get("uploadUrl") or meta.get("upload_url")
            if not upload_url:
                raise ToolCallError("create-upload-url returned no uploadUrl")
            payload = await asyncio.to_thread(prepare_upload_bytes, path)
            response = await http.post(
                upload_url,
                headers={"Content-Type": "application/octet-stream"},
                content=payload,
            )
            if response.status_code >= 300:
                raise ToolCallError(f"upload returned status {response.status_code}")
            body = response.json()
            asset_id = _find_asset_id(body)
            if not asset_id:
                raise ToolCallError("upload response had no asset id")
            return asset_id
        except (ToolCallError, httpx.HTTPError, ValueError, OSError) as error:
            last_error = str(error)
            logger.warning("Upload attempt %d for %s failed.", attempt, path.name)
            if attempt < UPLOAD_RETRIES:
                await sleep(0.5 * 2 ** (attempt - 1))
    raise GenerationError("upload_photos", f"Could not upload {path.name}: {last_error}")


def _find_asset_id(body: Any) -> str | None:
    for node in _walk(body):
        for key in ("asset_id", "id", "mediaId"):
            value = node.get(key)
            if isinstance(value, str) and value:
                return value
    return None


# --------------------------------------------------------------------------------------
# Design creation
# --------------------------------------------------------------------------------------


def build_brief(settings: AlbumSettings) -> str:
    """Brief for create-design: style, mood, size, and font requested as text."""
    style = STYLE_SPECS[settings.style]
    direction = (
        "right-to-left (Hebrew)" if settings.direction is FlowDirection.RTL else "left-to-right"
    )
    return (
        f'A {settings.album_size.description} photo album titled "{settings.name}". '
        f"Style: {style.brief}. Reading direction: {direction}. "
        f"Preferred font: {settings.font.value}. "
        "Leave the pages simple and mostly empty; photos will be placed afterwards."
    )


def create_design_arguments(settings: AlbumSettings) -> dict[str, Any]:
    """Arguments for create-design. Never includes `references`."""
    arguments: dict[str, Any] = {"brief": build_brief(settings)}
    if settings.album_size.canva_format:
        arguments["format"] = settings.album_size.canva_format
    return arguments


async def _use_base_design(design_id: str) -> str:
    return design_id


def _design_failure(response: dict[str, Any], default: str) -> GenerationError:
    """Turn a failed create-design response into a GenerationError with Canva's reason."""
    failure = response.get("failure")
    code = failure.get("code") if isinstance(failure, dict) else None
    if code == "quota_exceeded":
        return GenerationError(
            "create_design",
            "Your Canva account has run out of AI credits, so the design could not be created. "
            "Create a blank canvas or pick a template in Canva, then paste its link into "
            '"Base Canva Design URL or ID" on the Style tab and try again.',
            retryable=False,
        )
    message = failure.get("message") if isinstance(failure, dict) else None
    return GenerationError("create_design", f"{default} ({message})" if message else default)


async def create_design(session: Any, settings: AlbumSettings, sleep: Sleep = asyncio.sleep) -> str:
    """Create the base design and poll until it completes. Returns the design id."""
    created = await call_tool(
        session, "create-design", create_design_arguments(settings), "Create the album design"
    )
    job_id = created.get("job_id")
    token = created.get("continuation_token")
    wait = float(created.get("polling_policy", {}).get("wait_seconds", 8))
    if not job_id:
        logger.error("create-design returned no job id. Raw response: %.1000s", created)
        raise _design_failure(created, "Canva did not return a job id.")
    started = time.monotonic()
    for _ in range(MAX_POLLS):
        await sleep(wait + 0.5)
        if time.monotonic() - started > MAX_POLL_SECONDS:
            break
        args: dict[str, Any] = {"job_id": job_id}
        if token:
            args["continuation_token"] = token
        job = await call_tool(session, "get-create-design-async-job", args, "Check design creation")
        token = job.get("continuation_token") or token
        wait = float(job.get("polling_policy", {}).get("wait_seconds", wait))
        status = str(job.get("status", "")).lower()
        if status == "failed":
            logger.error("Design job failed. Raw response: %.1000s", job)
            raise _design_failure(job, "Canva could not create the design.")
        if status == "completed":
            design_id = job.get("design", {}).get("id")
            if not design_id:
                raise GenerationError("create_design", "Canva returned no design id.")
            return str(design_id)
        # "polled_too_early" and "in_progress" both mean: wait and ask again.
    raise GenerationError("create_design", "Creating the design took too long.")


# --------------------------------------------------------------------------------------
# Reading a design
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PageInfo:
    id: str
    width: int
    height: int


@dataclass(frozen=True, slots=True)
class DesignInfo:
    design_id: str
    transaction_id: str
    edit_url: str
    pages: tuple[PageInfo, ...]
    raw: dict[str, Any]


def _parse_pages(data: dict[str, Any]) -> tuple[PageInfo, ...]:
    content = data.get("design_content") or {}
    raw_pages = content.get("pages") if isinstance(content, dict) else None
    raw_pages = raw_pages or data.get("pages") or []
    pages: list[PageInfo] = []
    for page in raw_pages:
        page_id = page.get("id") or page.get("page_id")
        dims = page.get("dimensions") or {}
        if page_id and dims.get("width") and dims.get("height"):
            pages.append(PageInfo(str(page_id), int(dims["width"]), int(dims["height"])))
    return tuple(pages)


async def read_design(
    session: Any,
    design_id: str,
    *,
    open_transaction: bool = False,
    transaction_id: str | None = None,
) -> DesignInfo:
    """Read a design. With open_transaction=True this also opens an editing transaction."""
    arguments: dict[str, Any] = {"design_id": design_id}
    if open_transaction:
        arguments["open_transaction"] = True
    if transaction_id:
        arguments["transaction_id"] = transaction_id
    data = await call_tool(session, "read-design", arguments, "Read the album design")
    tx = (data.get("transaction") or {}).get("transaction_id") or transaction_id or ""
    edit_url = (((data.get("design_metadata") or {}).get("urls")) or {}).get("edit_url", "")
    return DesignInfo(design_id, str(tx), str(edit_url), _parse_pages(data), data)


def check_page_size(requested_ratio: float, page: PageInfo) -> str | None:
    """Warning text if the real page shape differs from the requested album size."""
    actual = page.width / page.height
    if abs(actual - requested_ratio) / requested_ratio > ASPECT_WARNING_TOLERANCE:
        return (
            f"Canva created pages of {page.width} x {page.height} px, which is not the shape "
            "you chose; the layout follows the actual page size."
        )
    return None


# --------------------------------------------------------------------------------------
# Operation builders (pure)
# --------------------------------------------------------------------------------------


def build_structure_ops(layout: AlbumLayout, settings: AlbumSettings) -> list[dict[str, Any]]:
    """update_title plus one add_page per page after the first (same size as page 1)."""
    ops: list[dict[str, Any]] = [{"type": "update_title", "title": settings.name}]
    for page in layout.pages[1:]:
        ops.append(
            {
                "type": "add_page",
                "title": f"Page {page.page_number}",
                "width": layout.page_width,
                "height": layout.page_height,
                "background_color": page.background_color,
            }
        )
    return ops


def build_content_ops(
    page: PageLayout, page_id: str, asset_ids: dict[Path, str]
) -> list[dict[str, Any]]:
    """insert_fill for photos and add_text for the title and captions of one page."""
    ops: list[dict[str, Any]] = []
    if page.title is not None:
        ops.append(
            {
                "type": "add_text",
                "page_id": page_id,
                "text": page.title.text,
                "top": page.title.box.y,
                "left": page.title.box.x,
                "width": page.title.box.width,
            }
        )
    for index, placement in enumerate(page.placements, start=1):
        ops.append(
            {
                "type": "insert_fill",
                "page_id": page_id,
                "asset_type": "image",
                "asset_id": asset_ids[placement.photo_path],
                "alt_text": (placement.caption.text if placement.caption else f"Photo {index}")[
                    :250
                ],
                "top": placement.box.y,
                "left": placement.box.x,
                "width": placement.box.width,
                "height": placement.box.height,
            }
        )
        if placement.caption is not None:
            ops.append(
                {
                    "type": "add_text",
                    "page_id": page_id,
                    "text": placement.caption.text,
                    "top": placement.caption.box.y,
                    "left": placement.caption.box.x,
                    "width": placement.caption.box.width,
                }
            )
    return ops


@dataclass(frozen=True, slots=True)
class TextSlot:
    """A text element we created, with the formatting it should receive."""

    text: str
    font_size: int
    align: str


def page_text_slots(page: PageLayout) -> list[TextSlot]:
    """Text elements of a page in the order build_content_ops adds them."""
    slots: list[TextSlot] = []
    if page.title is not None:
        slots.append(TextSlot(page.title.text, page.title.font_size, page.title.align))
    for placement in page.placements:
        if placement.caption is not None:
            slots.append(
                TextSlot(
                    placement.caption.text, placement.caption.font_size, placement.caption.align
                )
            )
    return slots


def build_format_ops(
    slots: Sequence[TextSlot],
    locators: Sequence[str | None],
    color: str,
    *,
    essential_only: bool = False,
) -> list[dict[str, Any]]:
    """format_text operations by locator id. Never includes a font family (not supported)."""
    ops: list[dict[str, Any]] = []
    for slot, locator in zip(slots, locators, strict=True):
        if locator is None:
            continue
        formatting: dict[str, Any] = {"font_size": slot.font_size, "text_align": slot.align}
        if not essential_only:
            formatting["color"] = color
        ops.append({"type": "format_text", "locator_id": locator, "formatting": formatting})
    return ops


def _normalize(text: str) -> str:
    return text.replace(RLM, "").strip()


def match_text_locators(slots: Sequence[TextSlot], page_data: Any) -> list[str | None]:
    """Find the locator id of each created text element on a page, matching by text."""
    found: list[tuple[str, str]] = []
    for node in _walk(page_data):
        text = node.get("text")
        locator = node.get("locator_id") or node.get("id")
        if isinstance(text, str) and isinstance(locator, str):
            found.append((_normalize(text), locator))
    used: set[int] = set()
    result: list[str | None] = []
    for slot in slots:
        wanted = _normalize(slot.text)
        match: str | None = None
        for index, (text, locator) in enumerate(found):
            if index not in used and text == wanted:
                used.add(index)
                match = locator
                break
        result.append(match)
    return result


def find_placeholder_locators(page_data: Any) -> list[str]:
    """Locator ids of elements already on a page (strict: only explicit `locator_id` keys)."""
    return [
        node["locator_id"] for node in _walk(page_data) if isinstance(node.get("locator_id"), str)
    ]


# --------------------------------------------------------------------------------------
# Template slots (pure)
# --------------------------------------------------------------------------------------

# `type` values that mark an element as a photo frame whose image we can swap with update_fill.
# The real read-design element shape is still to be confirmed live; this stays deliberately loose.
IMAGE_ELEMENT_TYPES = frozenset({"image", "photo", "picture", "media", "frame", "image_frame"})
IMAGE_FILL_TYPES = frozenset({"image", "photo", "picture"})
ROW_TOLERANCE = 0.5  # slots whose tops differ by less than this share of their height form a row


@dataclass(frozen=True, slots=True)
class TemplateElement:
    """An element already on a template page, with its position in pixels."""

    page_index: int  # one-based, as edit-design expects
    page_id: str
    locator_id: str
    top: float = 0.0
    left: float = 0.0
    width: float = 0.0
    height: float = 0.0
    text: str = ""
    font_size: float = 0.0


@dataclass(frozen=True, slots=True)
class TemplatePlan:
    """How approved photos map onto the image slots a template already has."""

    pairs: tuple[tuple[TemplateElement, ApprovedPhoto], ...]
    unused_slots: tuple[TemplateElement, ...]
    overflow_pages: tuple[PageLayout, ...]
    title: TemplateElement | None
    emptied_pages: tuple[int, ...]  # unused trailing photo pages, whose elements get deleted


def _geometry(node: dict[str, Any]) -> tuple[float, float, float, float]:
    """(top, left, width, height) read from the node itself or a nested position block."""
    sources = [node] + [
        node[key]
        for key in ("position", "dimensions", "bounds", "rect", "geometry")
        if isinstance(node.get(key), dict)
    ]

    def pick(*names: str) -> float:
        for source in sources:
            for name in names:
                value = source.get(name)
                if isinstance(value, int | float) and not isinstance(value, bool):
                    return float(value)
        return 0.0

    return pick("top", "y"), pick("left", "x"), pick("width"), pick("height")


def _element_type(node: dict[str, Any]) -> str:
    return str(node.get("type") or node.get("element_type") or "").lower()


def _is_image_slot(node: dict[str, Any]) -> bool:
    kind = _element_type(node)
    if "text" in kind or "video" in kind:
        return False
    fill = node.get("fill")
    fill_type = str(fill.get("type", "")).lower() if isinstance(fill, dict) else ""
    return kind in IMAGE_ELEMENT_TYPES or fill_type in IMAGE_FILL_TYPES


def _is_text(node: dict[str, Any]) -> bool:
    return "text" in _element_type(node) and isinstance(node.get("text"), str)


def _page_ids(info: DesignInfo) -> list[str]:
    return [page.id for page in info.pages]


def find_template_elements(
    info: DesignInfo,
) -> tuple[list[TemplateElement], list[TemplateElement]]:
    """Image slots and text elements already on the design's pages, in document order."""
    slots: list[TemplateElement] = []
    texts: list[TemplateElement] = []
    page_ids = _page_ids(info)
    for number, page in enumerate(_pages_data(info), start=1):
        page_id = page_ids[number - 1] if number <= len(page_ids) else ""
        for node in _walk(page):
            locator = node.get("locator_id")
            if not isinstance(locator, str):
                continue
            top, left, width, height = _geometry(node)
            if _is_image_slot(node):
                slots.append(TemplateElement(number, page_id, locator, top, left, width, height))
            elif _is_text(node):
                font = node.get("font_size") or (node.get("formatting") or {}).get("font_size")
                size = float(font) if isinstance(font, int | float) else 0.0
                texts.append(
                    TemplateElement(
                        number, page_id, locator, top, left, width, height, node["text"], size
                    )
                )
    return slots, texts


def order_slots(
    slots: Sequence[TemplateElement], direction: FlowDirection
) -> list[TemplateElement]:
    """Page by page, top to bottom, then right to left (RTL) or left to right (LTR) in a row."""
    ordered: list[TemplateElement] = []
    for page_index in sorted({slot.page_index for slot in slots}):
        on_page = sorted(
            (slot for slot in slots if slot.page_index == page_index),
            key=lambda slot: (slot.top, slot.left),
        )
        rows: list[list[TemplateElement]] = []
        for slot in on_page:
            first = rows[-1][0] if rows else None
            if first and slot.top - first.top <= max(first.height, slot.height) * ROW_TOLERANCE:
                rows[-1].append(slot)
            else:
                rows.append([slot])
        for row in rows:
            row.sort(key=lambda slot: slot.left, reverse=direction is FlowDirection.RTL)
            ordered.extend(row)
    return ordered


def pick_title_element(texts: Sequence[TemplateElement]) -> TemplateElement | None:
    """The title on page 1: its largest text, or the topmost one when sizes are unknown."""
    first_page = [text for text in texts if text.page_index == 1 and text.text.strip()]
    if not first_page:
        return None
    return min(first_page, key=lambda text: (-text.font_size, text.top))


def plan_template(
    info: DesignInfo, approved: Sequence[ApprovedPhoto], settings: AlbumSettings
) -> TemplatePlan | None:
    """Map photos 1-to-1 onto existing image slots; None when the design has no image slots."""
    found, texts = find_template_elements(info)
    if not found:
        kinds = sorted({_element_type(n) for p in _pages_data(info) for n in _walk(p)} - {""})
        logger.info("No image slots on the base design; element types seen: %s", kinds)
        return None
    slots = order_slots(found, settings.direction)
    pairs = tuple(zip(slots, approved, strict=False))
    unused = tuple(slots[len(approved) :])

    overflow_pages: tuple[PageLayout, ...] = ()
    overflow = approved[len(slots) :]
    if overflow:
        first = info.pages[0]
        # build_layout's first page is a title page, which the template already has.
        overflow_pages = build_layout(overflow, settings, first.width, first.height).pages[1:]

    emptied: tuple[int, ...] = ()
    if unused:
        last_used = max((slot.page_index for slot, _ in pairs), default=0)
        emptied = tuple(
            sorted({slot.page_index for slot in unused if slot.page_index > max(last_used, 1)})
        )
    return TemplatePlan(pairs, unused, overflow_pages, pick_title_element(texts), emptied)


def build_template_fill_ops(
    plan: TemplatePlan, asset_ids: dict[Path, str]
) -> dict[int, list[dict[str, Any]]]:
    """update_fill operations (swap the image inside an existing frame), keyed by page index."""
    by_page: dict[int, list[dict[str, Any]]] = {}
    for number, (slot, photo) in enumerate(plan.pairs, start=1):
        alt = photo.caption.strip() or f"Photo {number}"
        by_page.setdefault(slot.page_index, []).append(
            {
                "type": "update_fill",
                "locator_id": slot.locator_id,
                "asset_type": "image",
                "asset_id": asset_ids[photo.path],
                "alt_text": alt[:250],
            }
        )
    return by_page


def _top_level_locators(page: Any) -> list[str]:
    elements = page.get("elements") if isinstance(page, dict) else None
    if isinstance(elements, list):
        return [
            e["locator_id"]
            for e in elements
            if isinstance(e, dict) and isinstance(e.get("locator_id"), str)
        ]
    return find_placeholder_locators(page)


# --------------------------------------------------------------------------------------
# Edit run and orchestration
# --------------------------------------------------------------------------------------


def _pages_data(info: DesignInfo) -> list[Any]:
    content = info.raw.get("design_content") or {}
    pages = content.get("pages") if isinstance(content, dict) else None
    return list(pages or info.raw.get("pages") or [])


async def _edit(
    session: Any,
    tx: str,
    page_index: int | None,
    operations: list[dict[str, Any]],
    finalize: str,
    intent: str,
) -> dict[str, Any]:
    arguments: dict[str, Any] = {
        "transaction_id": tx,
        "operations": operations,
        "finalize": finalize,
    }
    if page_index is not None:
        arguments["page_index"] = page_index
    return await call_tool(session, "edit-design", arguments, intent)


async def apply_layout(
    session: Any,
    info: DesignInfo,
    layout: AlbumLayout,
    settings: AlbumSettings,
    asset_ids: dict[Path, str],
    on_progress: ProgressCallback | None = None,
) -> list[str]:
    """Edit the design in keep_open phases, then commit once. Returns non-fatal warnings."""
    warnings: list[str] = []
    tx = info.transaction_id
    color = STYLE_SPECS[settings.style].text_color
    total = len(layout.pages)

    def progress(done: int, message: str) -> None:
        if on_progress is not None:
            on_progress(GenerationProgress("layout_pages", done, total, message))

    try:
        # Remove placeholder elements Canva may have put on page 1 (best effort).
        first_page = _pages_data(info)[:1]
        placeholders = find_placeholder_locators(first_page)
        if placeholders:
            try:
                await _edit(
                    session,
                    tx,
                    1,
                    [{"type": "delete_element", "locator_id": loc} for loc in placeholders],
                    "keep_open",
                    "Remove placeholder elements",
                )
            except ToolCallError:
                warnings.append("Some placeholder elements could not be removed.")

        # Phase 1: structure. New page ids come from the draft state, never guessed.
        await _edit(
            session,
            tx,
            1,
            build_structure_ops(layout, settings),
            "keep_open",
            "Set the title and add pages",
        )
        draft = await read_design(session, info.design_id, transaction_id=tx)
        if len(draft.pages) < total:
            raise GenerationError(
                "layout_pages", f"Expected {total} pages in the draft but found {len(draft.pages)}."
            )

        # Phase 2: content, targeting exactly the page ids read above.
        for index, page in enumerate(layout.pages):
            ops = build_content_ops(page, draft.pages[index].id, asset_ids)
            if ops:
                await _edit(
                    session,
                    tx,
                    page.page_number,
                    ops,
                    "keep_open",
                    f"Place photos and text on page {page.page_number}",
                )
            progress(index + 1, f"Laid out page {page.page_number} of {total}")

        # Phase 3: formatting by locator id, with graceful degradation.
        await _format_text_pages(
            session, info, [(page.page_number, page) for page in layout.pages], color, warnings
        )

        # Commit: its own call, with no operations.
        if on_progress is not None:
            on_progress(GenerationProgress("commit", 0, 1, "Saving the album"))
        await _edit(session, tx, None, [], "commit", "Save the finished album")
        if on_progress is not None:
            on_progress(GenerationProgress("commit", 1, 1, "Saved"))
    except ToolCallError as error:
        raise GenerationError("layout_pages", str(error)) from error
    return warnings


async def apply_template(
    session: Any,
    info: DesignInfo,
    plan: TemplatePlan,
    settings: AlbumSettings,
    asset_ids: dict[Path, str],
    on_progress: ProgressCallback | None = None,
) -> list[str]:
    """Fill a template's existing image frames, then commit once. Returns non-fatal warnings."""
    warnings: list[str] = []
    tx = info.transaction_id
    color = STYLE_SPECS[settings.style].text_color
    template_pages = len(info.pages)
    total = template_pages + len(plan.overflow_pages)
    done = 0

    def progress(message: str) -> None:
        nonlocal done
        done += 1
        if on_progress is not None:
            on_progress(GenerationProgress("layout_pages", min(done, total), total, message))

    async def best_effort(
        page_index: int, ops: list[dict[str, Any]], intent: str, failure: str
    ) -> None:
        try:
            await _edit(session, tx, page_index, ops, "keep_open", intent)
        except ToolCallError:
            warnings.append(failure)

    try:
        # Phase 1: design title and any overflow pages. New page ids come from the draft state.
        structure: list[dict[str, Any]] = [{"type": "update_title", "title": settings.name}]
        first = info.pages[0]
        for number, page in enumerate(plan.overflow_pages, start=template_pages + 1):
            structure.append(
                {
                    "type": "add_page",
                    "title": f"Page {number}",
                    "width": first.width,
                    "height": first.height,
                    "background_color": page.background_color,
                }
            )
        await _edit(session, tx, 1, structure, "keep_open", "Set the title and add pages")
        draft = info
        if plan.overflow_pages:
            draft = await read_design(session, info.design_id, transaction_id=tx)
            if len(draft.pages) < total:
                raise GenerationError(
                    "layout_pages",
                    f"Expected {total} pages in the draft but found {len(draft.pages)}.",
                )

        # Phase 2: swap the photos into the template's own frames; frames are never deleted
        # unless there are more frames than photos.
        fills = build_template_fill_ops(plan, asset_ids)
        for page_index in sorted(fills):
            await _edit(
                session,
                tx,
                page_index,
                fills[page_index],
                "keep_open",
                f"Place photos on page {page_index}",
            )
            progress(f"Filled page {page_index} of {total}")

        if plan.title is not None:
            title = prepare_text(settings.name)
            await _edit(
                session,
                tx,
                1,
                [{"type": "replace_text", "locator_id": plan.title.locator_id, "text": title}],
                "keep_open",
                "Put the album title on the first page",
            )
            if contains_hebrew(title):
                await best_effort(
                    1,
                    [
                        {
                            "type": "format_text",
                            "locator_id": plan.title.locator_id,
                            "formatting": {"text_align": "end"},
                        }
                    ],
                    "Align the Hebrew title",
                    "The title alignment could not be set on page 1.",
                )
        else:
            warnings.append(
                "The template has no title text on page 1, so the album name was only set as "
                "the design title."
            )

        # Unused frames on pages that do hold photos are deleted one batch per page.
        for page_index in sorted({slot.page_index for slot in plan.unused_slots}):
            if page_index in plan.emptied_pages:
                continue
            ops = [
                {"type": "delete_element", "locator_id": slot.locator_id}
                for slot in plan.unused_slots
                if slot.page_index == page_index
            ]
            await best_effort(
                page_index,
                ops,
                f"Remove unused photo frames on page {page_index}",
                f"Some unused photo frames on page {page_index} could not be removed.",
            )

        # edit-design cannot delete pages, so unused trailing photo pages are emptied instead.
        pages_data = _pages_data(info)
        for page_index in plan.emptied_pages:
            locators = _top_level_locators(pages_data[page_index - 1])
            if locators:
                await best_effort(
                    page_index,
                    [{"type": "delete_element", "locator_id": loc} for loc in locators],
                    f"Empty unused page {page_index}",
                    f"Unused template page {page_index} could not be emptied.",
                )
        if plan.emptied_pages:
            numbers = ", ".join(str(n) for n in plan.emptied_pages)
            warnings.append(
                f"Canva cannot remove pages automatically, so unused template page(s) {numbers} "
                "were emptied; delete them in Canva."
            )

        if any(photo.caption.strip() for _, photo in plan.pairs):
            warnings.append(
                "Captions were not added to the template's photo frames; "
                "they are only placed on pages added after the template."
            )

        # Overflow photos continue on new pages laid out from scratch.
        overflow_numbered: list[tuple[int, PageLayout]] = []
        for offset, page in enumerate(plan.overflow_pages):
            number = template_pages + offset + 1
            overflow_numbered.append((number, page))
            ops = build_content_ops(page, draft.pages[number - 1].id, asset_ids)
            await _edit(
                session, tx, number, ops, "keep_open", f"Place photos and text on page {number}"
            )
            progress(f"Laid out page {number} of {total}")
        await _format_text_pages(session, info, overflow_numbered, color, warnings)

        if on_progress is not None:
            on_progress(GenerationProgress("commit", 0, 1, "Saving the album"))
        await _edit(session, tx, None, [], "commit", "Save the finished album")
        if on_progress is not None:
            on_progress(GenerationProgress("commit", 1, 1, "Saved"))
    except ToolCallError as error:
        raise GenerationError("layout_pages", str(error)) from error
    return warnings


async def _format_text_pages(
    session: Any,
    info: DesignInfo,
    pages: Sequence[tuple[int, PageLayout]],
    color: str,
    warnings: list[str],
) -> None:
    """Format the text elements we added to the given (page index, layout) pairs."""
    with_text_pages = [(number, page) for number, page in pages if page_text_slots(page)]
    if not with_text_pages:
        return
    with_text = await read_design(session, info.design_id, transaction_id=info.transaction_id)
    pages_data = _pages_data(with_text)
    for number, page in with_text_pages:
        slots = page_text_slots(page)
        locators = match_text_locators(
            slots, pages_data[number - 1] if number <= len(pages_data) else {}
        )
        if any(loc is None for loc in locators):
            warnings.append(f"Text formatting was skipped for part of page {number}.")
        await _format_page(session, info.transaction_id, number, slots, locators, color, warnings)


async def _format_page(
    session: Any,
    tx: str,
    page_number: int,
    slots: list[TextSlot],
    locators: list[str | None],
    color: str,
    warnings: list[str],
) -> None:
    ops = build_format_ops(slots, locators, color)
    if not ops:
        return
    try:
        await _edit(
            session, tx, page_number, ops, "keep_open", f"Format text on page {page_number}"
        )
    except ToolCallError:
        simple = build_format_ops(slots, locators, color, essential_only=True)
        try:
            await _edit(
                session,
                tx,
                page_number,
                simple,
                "keep_open",
                f"Format text on page {page_number} (simplified)",
            )
            warnings.append(f"Text formatting was simplified on page {page_number}.")
        except ToolCallError:
            warnings.append(f"Text formatting could not be applied on page {page_number}.")


async def _upload_all(
    session: Any,
    http: Any,
    approved: Sequence[ApprovedPhoto],
    on_progress: ProgressCallback | None,
    sleep: Sleep,
) -> dict[Path, str]:
    semaphore = asyncio.Semaphore(UPLOAD_CONCURRENCY)
    asset_ids: dict[Path, str] = {}
    total = len(approved)

    async def one(photo: ApprovedPhoto) -> None:
        async with semaphore:
            asset_ids[photo.path] = await upload_photo(session, http, photo.path, sleep)
            if on_progress is not None:
                on_progress(
                    GenerationProgress(
                        "upload_photos",
                        len(asset_ids),
                        total,
                        f"Uploaded {len(asset_ids)} of {total}",
                    )
                )

    async with asyncio.TaskGroup() as group:
        for photo in approved:
            group.create_task(one(photo))
    return asset_ids


def _leaf(error: BaseException) -> BaseException:
    """The first real exception inside (possibly nested) exception groups."""
    while isinstance(error, BaseExceptionGroup):
        error = error.exceptions[0]
    return error


async def run_generation(
    session: Any,
    http: Any,
    approved: Sequence[ApprovedPhoto],
    settings: AlbumSettings,
    on_progress: ProgressCallback | None = None,
    sleep: Sleep = asyncio.sleep,
) -> GeneratedAlbum:
    """Upload photos and create the design concurrently, then lay out and commit."""
    if not approved:
        raise GenerationError("upload_photos", "There are no approved photos to upload.", False)
    if on_progress is not None and not settings.base_design_id:
        on_progress(GenerationProgress("create_design", 0, 1, "Creating the album design"))
    try:
        async with asyncio.TaskGroup() as group:
            uploads = group.create_task(_upload_all(session, http, approved, on_progress, sleep))
            # A user-supplied base design skips create-design (and its AI credits) entirely.
            design = group.create_task(
                _use_base_design(settings.base_design_id)
                if settings.base_design_id
                else create_design(session, settings, sleep)
            )
    except* ReconnectRequired as group_error:
        raise _leaf(group_error) from None
    except* GenerationError as group_error:
        raise _leaf(group_error) from None
    except* ToolCallError as group_error:
        raise GenerationError("create_design", str(_leaf(group_error))) from None
    except* Exception as group_error:
        first_error = _leaf(group_error)
        if _looks_unauthorized(first_error):
            raise ReconnectRequired("Canva access expired. Please connect again.") from None
        logger.error("Unexpected %s while creating the album.", type(first_error).__name__)
        raise GenerationError("create_design", "An unexpected error occurred.") from None
    asset_ids, design_id = uploads.result(), design.result()
    if on_progress is not None and not settings.base_design_id:
        on_progress(GenerationProgress("create_design", 1, 1, "Design created"))

    try:
        info = await read_design(session, design_id, open_transaction=True)
    except ToolCallError as error:
        raise GenerationError("layout_pages", str(error)) from error
    if not info.transaction_id or not info.pages:
        raise GenerationError("layout_pages", "Canva did not open an editing transaction.")

    plan = plan_template(info, approved, settings)
    if plan is not None:
        template_warnings = await apply_template(
            session, info, plan, settings, asset_ids, on_progress
        )
        return GeneratedAlbum(
            design_id=design_id,
            edit_url=info.edit_url,
            uploaded_count=len(asset_ids),
            page_count=len(info.pages) + len(plan.overflow_pages),
            warnings=tuple(template_warnings),
        )

    warnings: list[str] = []
    size_warning = check_page_size(settings.album_size.aspect_ratio, info.pages[0])
    if size_warning:
        warnings.append(size_warning)
    first = info.pages[0]
    layout = build_layout(approved, settings, first.width, first.height)
    warnings.extend(await apply_layout(session, info, layout, settings, asset_ids, on_progress))
    if settings.font.value:
        warnings.append(
            f"The font {settings.font.value} was requested but Canva may not have applied it; "
            "you can change it in Canva."
        )
    return GeneratedAlbum(
        design_id=design_id,
        edit_url=info.edit_url,
        uploaded_count=len(asset_ids),
        page_count=len(layout.pages),
        warnings=tuple(warnings),
    )


async def generate_album(
    auth: CanvaAuth,
    approved: Sequence[ApprovedPhoto],
    settings: AlbumSettings,
    on_progress: ProgressCallback | None = None,
) -> GeneratedAlbum:
    """Create the album in Canva from the approved photos and settings."""
    async with open_session(auth) as session:
        async with httpx.AsyncClient(timeout=120.0) as http:
            return await run_generation(session, http, approved, settings, on_progress)


__all__ = [
    "CANVA_MCP_URL",
    "CanvaAuth",
    "FileTokenStorage",
    "GenerationStep",
    "LoopbackOAuthFlow",
    "build_brief",
    "generate_album",
    "open_session",
    "run_generation",
]
