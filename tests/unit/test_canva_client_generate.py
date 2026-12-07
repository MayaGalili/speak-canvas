import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from speak_canvas.canva_client import (
    PageInfo,
    build_brief,
    check_page_size,
    find_placeholder_locators,
    match_text_locators,
    page_text_slots,
    prepare_upload_bytes,
    run_generation,
)
from speak_canvas.layout_engine import build_layout
from speak_canvas.models import (
    AlbumSettings,
    AlbumSize,
    ApprovedPhoto,
    FlowDirection,
    GenerationError,
    GenerationProgress,
)
from speak_canvas.rtl_text import RLM
from tests.conftest import ImageFactory


def reply(data: dict[str, Any], *, error: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text=json.dumps(data))], isError=error
    )


class FakeSession:
    """Records every MCP call and answers with the response shapes in canva-mcp-flow.md."""

    def __init__(
        self,
        *,
        page_size: tuple[int, int] = (794, 794),
        poll_statuses: tuple[str, ...] = ("in_progress", "completed"),
        upload_delay: float = 0.0,
        fail_format_first: bool = False,
        fail_uploads: bool = False,
        hide_new_pages: bool = False,
    ) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.events: list[str] = []
        self.page_size = page_size
        self.poll_statuses = list(poll_statuses)
        self.upload_delay = upload_delay
        self.fail_format_first = fail_format_first
        self.fail_uploads = fail_uploads
        self.hide_new_pages = hide_new_pages
        self.pages_added = 0
        self.texts: dict[int, list[tuple[str, str]]] = {}
        self.format_failed = False
        self.committed = False

    def named(self, name: str) -> list[dict[str, Any]]:
        return [args for call, args in self.calls if call == name]

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> SimpleNamespace:
        self.calls.append((name, arguments))
        handler = getattr(self, "_" + name.replace("-", "_"))
        return await handler(arguments)

    async def _create_upload_url(self, args: dict[str, Any]) -> SimpleNamespace:
        self.events.append("upload_start")
        await asyncio.sleep(self.upload_delay)
        self.events.append("upload_end")
        if self.fail_uploads:
            return reply({"error": "nope"}, error=True)
        return reply({"uploadUrl": "https://upload.invalid/u"})

    async def _create_design(self, args: dict[str, Any]) -> SimpleNamespace:
        self.events.append("design_start")
        return reply(
            {"job_id": "job1", "continuation_token": "t1", "polling_policy": {"wait_seconds": 0}}
        )

    async def _get_create_design_async_job(self, args: dict[str, Any]) -> SimpleNamespace:
        status = self.poll_statuses.pop(0)
        body: dict[str, Any] = {
            "status": status,
            "continuation_token": f"t{len(self.named('get-create-design-async-job')) + 1}",
            "polling_policy": {"wait_seconds": 0},
        }
        if status == "completed":
            body["design"] = {"id": "D1"}
        return reply(body)

    async def _read_design(self, args: dict[str, Any]) -> SimpleNamespace:
        width, height = self.page_size
        count = 1 if args.get("open_transaction") else 1 + self.pages_added
        if self.hide_new_pages and not args.get("open_transaction"):
            count = 1
        pages = []
        for index in range(count):
            elements = [
                {"locator_id": f"L{index}-{n}", "type": "text", "text": text}
                for n, (text, _) in enumerate(self.texts.get(index, []))
            ]
            if index == 0:
                elements.append({"locator_id": "PLACEHOLDER", "type": "shape"})
            pages.append(
                {
                    "id": f"P{index + 1}",
                    "dimensions": {"width": width, "height": height},
                    "elements": elements,
                }
            )
        data: dict[str, Any] = {
            "design_metadata": {"urls": {"edit_url": "https://canva.example/design/D1/edit"}},
            "design_content": {"pages": pages},
        }
        if args.get("open_transaction"):
            data["transaction"] = {"transaction_id": "TX1"}
        return reply(data)

    async def _edit_design(self, args: dict[str, Any]) -> SimpleNamespace:
        finalize = args["finalize"]
        if finalize == "commit":
            assert args["operations"] == [] and "page_index" not in args
            self.committed = True
            return reply({"status": "committed"})
        assert finalize == "keep_open" and args["page_index"] >= 1
        for op in args["operations"]:
            if op["type"] == "add_page":
                self.pages_added += 1
            elif op["type"] == "add_text":
                index = int(op["page_id"][1:]) - 1
                self.texts.setdefault(index, []).append((op["text"], op["page_id"]))
            elif op["type"] == "format_text" and self.fail_format_first and not self.format_failed:
                self.format_failed = True
                return reply({"error": "rejected"}, error=True)
        return reply({"status": "ok"})


class FakeHttp:
    def __init__(self) -> None:
        self.posts: list[dict[str, Any]] = []

    async def post(self, url: str, *, headers: dict[str, str], content: bytes) -> SimpleNamespace:
        self.posts.append({"url": url, "headers": headers, "size": len(content)})
        return SimpleNamespace(status_code=200, json=lambda: {"asset_id": f"A{len(self.posts)}"})


async def no_sleep(_seconds: float) -> None:
    return None


@pytest.fixture(autouse=True)
def fake_file_bytes(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fake photos do not exist on disk; stand in for reading their bytes."""
    monkeypatch.setattr("speak_canvas.canva_client.prepare_upload_bytes", lambda path: b"photo")


async def test_unreadable_photo_is_an_upload_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(path: Path) -> bytes:
        raise FileNotFoundError(path)

    monkeypatch.setattr("speak_canvas.canva_client.prepare_upload_bytes", broken)
    with pytest.raises(GenerationError) as info:
        await generate(FakeSession(), AlbumSettings(name="A"), photos(1))
    assert info.value.step == "upload_photos" and "p0.jpg" in info.value.message


def photos(count: int = 3, *, hebrew: bool = True) -> list[ApprovedPhoto]:
    return [
        ApprovedPhoto(
            Path(f"p{i}.jpg"),
            4000,
            3000,
            caption="אוסטרליה 2026 - יום 3" if hebrew and i == 0 else "",
        )
        for i in range(count)
    ]


async def generate(
    session: FakeSession,
    settings: AlbumSettings,
    items: list[ApprovedPhoto] | None = None,
    http: FakeHttp | None = None,
    on_progress: Any = None,
) -> Any:
    return await run_generation(
        session, http or FakeHttp(), items or photos(), settings, on_progress, sleep=no_sleep
    )


async def test_full_flow_follows_the_verified_sequence() -> None:
    session, http = FakeSession(), FakeHttp()
    settings = AlbumSettings(name="אוסטרליה 2026", photos_per_page=2)
    result = await generate(session, settings, http=http)

    # Only the approved photos were uploaded, as raw bytes.
    assert len(session.named("create-upload-url")) == 3 and len(http.posts) == 3
    assert all(p["headers"] == {"Content-Type": "application/octet-stream"} for p in http.posts)

    # create-design has no references; polling carries both ids and uses the newest token.
    create_args = session.named("create-design")[0]
    assert "references" not in create_args and "format" not in create_args
    assert "square 21 x 21 cm" in create_args["brief"]
    polls = session.named("get-create-design-async-job")
    assert all(p["job_id"] == "job1" for p in polls)
    assert polls[0]["continuation_token"] == "t1" and polls[1]["continuation_token"] == "t2"

    # read-design opened the transaction; edits are keep_open then a single commit.
    assert session.named("read-design")[0]["open_transaction"] is True
    edits = session.named("edit-design")
    assert [e["finalize"] for e in edits[:-1]] == ["keep_open"] * (len(edits) - 1)
    assert edits[-1]["finalize"] == "commit" and edits[-1]["operations"] == []
    assert sum(e["finalize"] == "commit" for e in edits) == 1 and session.committed
    assert all(e["transaction_id"] == "TX1" for e in edits)

    # Pages were added with the real page size; fills target exactly the draft page ids.
    adds = [op for e in edits for op in e["operations"] if op["type"] == "add_page"]
    assert len(adds) == 2 and all((a["width"], a["height"]) == (794, 794) for a in adds)
    fills = [op for e in edits for op in e["operations"] if op["type"] == "insert_fill"]
    assert len(fills) == 3
    assert {f["page_id"] for f in fills} <= {"P2", "P3"}
    assert [f["asset_id"] for f in fills] == ["A1", "A2", "A3"] or len(
        {f["asset_id"] for f in fills}
    ) == 3

    # Hebrew text is prepared and aligned to the end; no font family is ever sent.
    texts = [op for e in edits for op in e["operations"] if op["type"] == "add_text"]
    assert all(t["text"].startswith(RLM) for t in texts)
    formats = [op for e in edits for op in e["operations"] if op["type"] == "format_text"]
    captions = [f for f in formats if f["formatting"]["font_size"] == 18]
    assert captions and all(f["formatting"]["text_align"] == "end" for f in captions)
    assert all(
        "font_family" not in f["formatting"] and "font" not in f["formatting"] for f in formats
    )

    # Placeholder on page 1 was removed.
    assert any(
        op["type"] == "delete_element" and op["locator_id"] == "PLACEHOLDER"
        for e in edits
        for op in e["operations"]
    )
    assert result.edit_url.endswith("/edit") and result.page_count == 3
    assert result.uploaded_count == 3 and any("font" in w.lower() for w in result.warnings)


async def test_polled_too_early_is_not_a_failure() -> None:
    session = FakeSession(poll_statuses=("polled_too_early", "in_progress", "completed"))
    result = await generate(session, AlbumSettings(name="A"))
    assert result.design_id == "D1" and len(session.named("get-create-design-async-job")) == 3


async def test_failed_job_raises_create_design_error() -> None:
    session = FakeSession(poll_statuses=("failed",))
    with pytest.raises(GenerationError) as info:
        await generate(session, AlbumSettings(name="A"))
    assert info.value.step == "create_design"


async def test_uploads_and_design_creation_overlap() -> None:
    session = FakeSession(upload_delay=0.05)
    await generate(session, AlbumSettings(name="A"), photos(4, hebrew=False))
    design_start = session.events.index("design_start")
    last_upload_end = len(session.events) - 1 - session.events[::-1].index("upload_end")
    assert design_start < last_upload_end


async def test_upload_failure_names_the_step_and_retries() -> None:
    session = FakeSession(fail_uploads=True)
    with pytest.raises(GenerationError) as info:
        await generate(session, AlbumSettings(name="A"), photos(1))
    assert info.value.step == "upload_photos"
    assert len(session.named("create-upload-url")) == 3  # three attempts
    assert not session.committed


async def test_rejected_formatting_is_retried_simplified_and_still_commits() -> None:
    session = FakeSession(fail_format_first=True)
    result = await generate(session, AlbumSettings(name="A"))
    assert session.committed
    assert any("simplified" in w for w in result.warnings)
    formats = [
        op
        for e in session.named("edit-design")
        for op in e["operations"]
        if op["type"] == "format_text"
    ]
    assert any(set(f["formatting"]) == {"font_size", "text_align"} for f in formats)


async def test_missing_page_ids_raise_layout_error() -> None:
    session = FakeSession(hide_new_pages=True)
    with pytest.raises(GenerationError) as info:
        await generate(session, AlbumSettings(name="A"))
    assert info.value.step == "layout_pages" and not session.committed


@pytest.mark.parametrize(
    ("size", "expected_format"),
    [
        (AlbumSize.SQUARE_21, None),
        (AlbumSize.LANDSCAPE_A4, "Flyer (Landscape A4)"),
        (AlbumSize.PORTRAIT_A4, "Flyer (Portrait A4)"),
    ],
)
async def test_album_size_in_brief_and_format(size: AlbumSize, expected_format: str | None) -> None:
    session = FakeSession(page_size=(794, 794))
    await generate(session, AlbumSettings(name="A", album_size=size))
    args = session.named("create-design")[0]
    assert size.description in args["brief"]
    assert args.get("format") == expected_format
    assert "references" not in args


async def test_layout_uses_actual_page_size_and_warns_on_mismatch() -> None:
    session = FakeSession(page_size=(794, 1123))  # portrait pages, square requested
    result = await generate(session, AlbumSettings(name="A"))
    assert any("not the shape" in w for w in result.warnings)
    adds = [
        op
        for e in session.named("edit-design")
        for op in e["operations"]
        if op["type"] == "add_page"
    ]
    assert all((a["width"], a["height"]) == (794, 1123) for a in adds)


async def test_progress_reports_each_step() -> None:
    seen: list[GenerationProgress] = []
    await generate(FakeSession(), AlbumSettings(name="A"), on_progress=seen.append)
    steps = {p.step for p in seen}
    assert steps == {"create_design", "upload_photos", "layout_pages", "commit"}


async def test_no_photos_is_an_error() -> None:
    with pytest.raises(GenerationError):
        await run_generation(FakeSession(), FakeHttp(), [], AlbumSettings(name="A"), sleep=no_sleep)


def test_brief_mentions_direction_style_and_font() -> None:
    brief = build_brief(AlbumSettings(name="Trip", direction=FlowDirection.LTR))
    assert "left-to-right" in brief and "Assistant" in brief and "Trip" in brief


def test_check_page_size() -> None:
    assert check_page_size(1.0, PageInfo("p", 794, 794)) is None
    assert check_page_size(1.0, PageInfo("p", 794, 1123)) is not None


def test_match_text_locators_ignores_rlm_and_duplicates() -> None:
    layout = build_layout(
        [
            ApprovedPhoto(Path("a.jpg"), 400, 300, caption="שלום"),
            ApprovedPhoto(Path("b.jpg"), 400, 300, caption="שלום"),
        ],
        AlbumSettings(name="A", photos_per_page=2),
        800,
        800,
    )
    slots = page_text_slots(layout.pages[1])
    page = {
        "elements": [
            {"locator_id": "x1", "text": "שלום"},
            {"locator_id": "x2", "text": RLM + "שלום"},
        ]
    }
    assert match_text_locators(slots, page) == ["x1", "x2"]
    assert match_text_locators(slots, {"elements": []}) == [None, None]


def test_find_placeholder_locators_is_strict() -> None:
    page = {"id": "P1", "elements": [{"locator_id": "A"}, {"id": "not-a-locator"}]}
    assert find_placeholder_locators(page) == ["A"]


def test_prepare_upload_bytes_original_and_downscaled(image_factory: ImageFactory) -> None:
    path = image_factory("big.jpg", size=(2000, 1500))
    assert prepare_upload_bytes(path) == path.read_bytes()
    small = prepare_upload_bytes(path, cap=10)
    assert small != path.read_bytes() and small[:2] == b"\xff\xd8"


async def test_base_design_skips_create_design() -> None:
    session = FakeSession()
    settings = AlbumSettings(
        name="A", base_design_id="https://www.canva.com/design/DBASE12345/edit"
    )
    result = await generate(session, settings, photos(2))
    assert not session.named("create-design")
    assert not session.named("get-create-design-async-job")
    assert session.named("read-design")[0]["design_id"] == "DBASE12345"
    assert session.named("read-design")[0]["open_transaction"] is True
    assert result.design_id == "DBASE12345"
