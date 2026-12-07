"""Gradio UI. Wires the analyzer, curation helpers, and Canva client together.

This module contains no analysis, layout, or MCP logic of its own.
"""

from __future__ import annotations

import atexit
import logging
import shutil
import tempfile
from html import escape
from pathlib import Path
from typing import Any, cast

import gradio as gr

from speak_canvas import ui_theme
from speak_canvas.canva_client import CanvaAuth, generate_album
from speak_canvas.curation import (
    approved_photos,
    exclude_photo,
    expected_pages,
    include_photo,
    set_caption,
    settings_or_error,
    validate_for_generation,
)
from speak_canvas.layout_engine import STYLE_SPECS
from speak_canvas.models import (
    BASE_DESIGN_LINKS,
    DEFAULT_FONT_SIZE,
    DEFAULT_PHOTOS_PER_PAGE,
    MAX_FONT_SIZE,
    MIN_FONT_SIZE,
    AlbumSize,
    FlowDirection,
    FontChoice,
    GenerationError,
    GenerationProgress,
    PhotoRecord,
    PhotoStatus,
    ReconnectRequired,
    RejectReason,
    ScanRequest,
    ScanResult,
    StylePreset,
)
from speak_canvas.photo_analyzer import scan_folder, thumbnail_path

logger = logging.getLogger(__name__)

TAB_IDS = ("connect", "scan", "curate", "style", "create")

SIZE_CHOICES = [
    ("▢  Square 21x21 cm", AlbumSize.SQUARE_21.value),
    ("▭  Landscape A4", AlbumSize.LANDSCAPE_A4.value),
    ("▯  Portrait A4", AlbumSize.PORTRAIT_A4.value),
]
STYLE_SWATCH = {
    StylePreset.MINIMALIST: "⚪",
    StylePreset.WARM_TRAVEL: "\U0001f7e0",
    StylePreset.CLASSIC_FAMILY: "\U0001f7e4",
    StylePreset.VIBRANT: "\U0001f7e1",
}
STYLE_CHOICES = [(f"{STYLE_SWATCH[s]}  {s.label}", s.value) for s in StylePreset]
DIRECTION_CHOICES = [
    ("Right-to-left (Hebrew)", FlowDirection.RTL.value),
    ("Left-to-right", FlowDirection.LTR.value),
]
REASON_LABELS = {
    RejectReason.BLURRY: "Blurry",
    RejectReason.DUPLICATE: "Duplicate",
    RejectReason.NOT_SELECTED: "Not chosen for your target",
    RejectReason.USER_EXCLUDED: "Removed by you",
}

_thumbnail_root: Path | None = None


def base_design_links_html() -> str:
    """Links (opening in a new tab) for getting a base Canva design without AI credits."""
    return "<br>".join(
        f'<a href="{escape(url)}" target="_blank" rel="noopener">{escape(label)}</a>'
        for label, url in BASE_DESIGN_LINKS
    )


def thumbnail_root() -> Path:
    """One temporary folder for all thumbnails, outside the repository, removed on exit."""
    global _thumbnail_root
    if _thumbnail_root is None:
        _thumbnail_root = Path(tempfile.mkdtemp(prefix="speak_canvas_thumbs_"))
        atexit.register(shutil.rmtree, _thumbnail_root, True)
    return _thumbnail_root


# --------------------------------------------------------------------------------------
# View helpers (pure functions returning HTML or gallery items)
# --------------------------------------------------------------------------------------


def photo_label(photo: PhotoRecord) -> str:
    parts = [photo.captured_at.strftime("%d %b %Y %H:%M")]
    if photo.status is PhotoStatus.KEEPER:
        parts.append("Keeper")
    elif photo.reason is not None:
        parts.append(REASON_LABELS.get(photo.reason, photo.reason.value))
    if photo.face_count >= 2:
        parts.append("Group")
    elif photo.face_count == 1:
        parts.append("Person")
    if photo.caption.strip():
        parts.append("Caption")
    return " | ".join(parts)


def gallery_items(scan: ScanResult, photos: tuple[PhotoRecord, ...]) -> list[tuple[str, str]]:
    items: list[tuple[str, str]] = []
    for photo in photos:
        thumb = thumbnail_path(scan.thumbnail_dir, photo.path) if scan.thumbnail_dir else None
        shown = thumb if thumb is not None and thumb.exists() else photo.path
        items.append((str(shown), photo_label(photo)))
    return items


def summary_html(scan: ScanResult) -> str:
    duplicates = sum(1 for p in scan.photos if p.status is PhotoStatus.DUPLICATE)
    rejected = len(scan.photos) - len(scan.keepers) - duplicates
    stats = [
        ("Photos found", len(scan.photos) + len(scan.skipped)),
        ("Keepers", len(scan.keepers)),
        ("Rejected", rejected),
        ("Duplicates", duplicates),
        ("Skipped", len(scan.skipped)),
    ]
    cards = "".join(
        f'<div class="sc-stat"><b>{value}</b>{escape(name)}</div>' for name, value in stats
    )
    html = f'<div class="sc-card"><div class="sc-stats">{cards}</div></div>'
    if scan.requested_count is not None and scan.available_count < scan.requested_count:
        html += ui_theme.banner(
            "warn",
            f"Only {scan.available_count} of {scan.requested_count} photos were good enough. "
            "Blurry and duplicate photos were not added; "
            "you can still include any of them by hand.",
        )
    if scan.skipped:
        names = ", ".join(f"{s.path.name} ({s.reason.value})" for s in scan.skipped[:8])
        more = "" if len(scan.skipped) <= 8 else f" and {len(scan.skipped) - 8} more"
        html += f'<p class="sc-hint">Skipped: {escape(names)}{more}</p>'
    return html


def counter_html(scan: ScanResult | None, per_page: int) -> str:
    if scan is None:
        return ui_theme.empty_state("Scan a folder to see your photos here.")
    count = len(scan.keepers)
    pages = expected_pages(count, per_page)
    return (
        f'<div class="sc-card"><b>{count}</b> photos selected'
        f" (about <b>{pages}</b> pages including the title page)</div>"
    )


def preview_html(
    name: str, direction: str, size: str, style: str, font: str, font_size: int
) -> str:
    spec = STYLE_SPECS[StylePreset(style)]
    album_size = AlbumSize(size)
    rtl = direction == FlowDirection.RTL.value
    ratio = album_size.aspect_ratio
    width = 260 if ratio >= 1 else round(260 * ratio)
    title = escape(name.strip() or "Your album name")
    sample = "אוסטרליה 2026 - יום 3" if rtl else "Day 3 at the beach"
    return (
        '<div class="sc-preview" style="display:flex;justify-content:center">'
        f'<div dir="{"rtl" if rtl else "ltr"}" style="width:{width}px;aspect-ratio:{ratio:.4f};'
        f"background:{spec.background};color:{spec.text_color};font-family:'{escape(font)}',"
        "sans-serif;border-radius:8px;box-shadow:0 4px 18px rgba(0,0,0,.15);padding:18px;"
        'display:flex;flex-direction:column;justify-content:center;text-align:center;gap:10px">'
        f'<div style="font-size:{font_size * 1.3:.0f}px;font-weight:700">{title}</div>'
        f'<div style="font-size:{font_size * 0.7:.0f}px;opacity:.85;text-align:'
        f'{"right" if rtl else "left"}">{escape(sample)}</div></div></div>'
    )


# --------------------------------------------------------------------------------------
# Event handlers
# --------------------------------------------------------------------------------------


def _done_steps(
    scan: ScanResult | None, connected: bool, name: str, generated: bool
) -> frozenset[int]:
    done: set[int] = set()
    if connected:
        done.add(0)
    if scan is not None:
        done.add(1)
        if scan.keepers:
            done.add(2)
    if name.strip():
        done.add(3)
    if generated:
        done.add(4)
    return frozenset(done)


def build_app() -> gr.Blocks:
    auth = CanvaAuth()

    def chrome(scan: ScanResult | None, name: str, generated: bool) -> tuple[str, str]:
        connected = auth.status().state
        done = _done_steps(scan, connected == "connected", name, generated)
        current = next((i for i in range(len(TAB_IDS)) if i not in done), len(TAB_IDS) - 1)
        return ui_theme.render_header(connected), ui_theme.render_step_bar(current, done)

    def connect_status() -> str:
        state = auth.status().state
        if state == "connected":
            return ui_theme.banner("ok", "Connected to Canva. You are ready to scan your photos.")
        if state == "expired":
            return ui_theme.banner("warn", "Your Canva access expired. Please connect again.")
        return ui_theme.empty_state("Not connected yet. Press the button to sign in to Canva.")

    async def on_connect() -> tuple[str, Any]:
        try:
            await auth.connect()
        except TimeoutError:
            return ui_theme.banner(
                "err", "Canva did not respond in time. Please try again."
            ), gr.update()
        except Exception as error:  # noqa: BLE001 - shown as a friendly message
            logger.warning("Canva connection failed: %s", type(error).__name__)
            return (
                ui_theme.banner(
                    "err", "Could not connect to Canva (cancelled or denied?). You can retry."
                ),
                gr.update(),
            )
        return connect_status(), gr.Tabs(selected="scan")

    def on_scan(
        folder: str, target: float | None, per_page: int, progress: gr.Progress = gr.Progress()
    ) -> tuple[Any, ...]:
        nothing = (
            None,
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            "",
            None,
            None,
            gr.update(),
        )
        if not folder or not folder.strip():
            return (ui_theme.banner("err", "Enter the path of a photo folder."), *nothing)
        try:
            request = ScanRequest(
                Path(folder.strip()).expanduser(),
                int(target) if target is not None else None,
            )
        except ValueError as error:
            return (ui_theme.banner("err", str(error)), *nothing)
        try:
            scan = scan_folder(
                request.folder,
                target_count=request.target_count,
                on_progress=lambda done, total: progress(
                    done / max(total, 1), desc="Scanning photos"
                ),
                thumbnail_dir=thumbnail_root(),
            )
        except NotADirectoryError:
            return (ui_theme.banner("err", "That folder was not found. Check the path."), *nothing)
        if not scan.photos:
            return (
                summary_html(scan)
                + ui_theme.banner("warn", "No supported photos were found in that folder."),
                *nothing,
            )
        return (
            summary_html(scan),
            scan,
            gallery_items(scan, scan.keepers),
            gallery_items(scan, scan.candidates),
            counter_html(scan, per_page),
            "",
            None,
            None,
            gr.Tabs(selected="curate"),
        )

    def on_select_keeper(scan: ScanResult | None, evt: gr.SelectData) -> tuple[Any, str]:
        if scan is None or not isinstance(evt.index, int) or evt.index >= len(scan.keepers):
            return None, ""
        photo = scan.keepers[evt.index]
        return str(photo.path), photo.caption

    def on_select_candidate(scan: ScanResult | None, evt: gr.SelectData) -> Any:
        if scan is None or not isinstance(evt.index, int) or evt.index >= len(scan.candidates):
            return None
        return str(scan.candidates[evt.index].path)

    def curate_result(scan: ScanResult, per_page: int, message: str = "") -> tuple[Any, ...]:
        return (
            scan,
            gallery_items(scan, scan.keepers),
            gallery_items(scan, scan.candidates),
            counter_html(scan, per_page),
            message,
            None,
            None,
            "",
        )

    def on_exclude(scan: ScanResult | None, selected: str | None, per_page: int) -> tuple[Any, ...]:
        if scan is None or not selected:
            return (
                scan,
                gr.update(),
                gr.update(),
                counter_html(scan, per_page),
                ui_theme.banner("warn", "Click a photo in the keepers first."),
                selected,
                None,
                gr.update(),
            )
        return curate_result(exclude_photo(scan, Path(selected)), per_page)

    def on_include(scan: ScanResult | None, selected: str | None, per_page: int) -> tuple[Any, ...]:
        if scan is None or not selected:
            return (
                scan,
                gr.update(),
                gr.update(),
                counter_html(scan, per_page),
                ui_theme.banner("warn", "Click a photo in the candidates first."),
                None,
                selected,
                gr.update(),
            )
        return curate_result(include_photo(scan, Path(selected)), per_page)

    def on_caption(scan: ScanResult | None, selected: str | None, text: str) -> ScanResult | None:
        if scan is None or not selected:
            return scan
        return set_caption(scan, Path(selected), text)

    def refresh_create(scan: ScanResult | None, name: str) -> tuple[Any, ...]:
        missing = validate_for_generation(scan, name, auth.status())
        if missing:
            items = "".join(f"<li>{escape(m)}</li>" for m in missing)
            checklist = f'<div class="sc-card"><b>Still needed:</b><ul>{items}</ul></div>'
            notice = ""
        else:
            checklist = ui_theme.banner("ok", "Everything is ready.")
            count = len(scan.keepers) if scan else 0
            notice = ui_theme.banner(
                "warn",
                f"{count} photos will be uploaded to your Canva account when you press the button.",
            )
        return checklist, gr.update(interactive=not missing), notice

    async def on_create(
        scan: ScanResult | None,
        name: str,
        direction: str,
        size: str,
        style: str,
        font: str,
        font_size: int,
        per_page: int,
        base_design: str,
        progress: gr.Progress = gr.Progress(),
    ) -> tuple[Any, ...]:
        settings, error = settings_or_error(
            name=name,
            direction=FlowDirection(direction),
            album_size=AlbumSize(size),
            style=StylePreset(style),
            font=FontChoice(font),
            base_font_size=int(font_size),
            photos_per_page=int(per_page),
            base_design_id=base_design,
        )
        missing = validate_for_generation(scan, name, auth.status())
        if settings is None or scan is None or missing:
            message = error or " ".join(missing)
            return ui_theme.banner("err", message), False, gr.update()

        def report(update: GenerationProgress) -> None:
            fraction = update.done / max(update.total, 1)
            progress(fraction, desc=update.message or update.step.replace("_", " "))

        try:
            album = await generate_album(auth, approved_photos(scan), settings, report)
        except ReconnectRequired:
            return (
                ui_theme.banner(
                    "err",
                    "Your Canva access expired. Connect again, then retry. "
                    "Your photos and settings are kept.",
                ),
                False,
                gr.update(value="Retry"),
            )
        except GenerationError as failure:
            step = failure.step.replace("_", " ")
            links = ""
            if failure.step == "create_design" and not failure.retryable:
                links = f"<p>{base_design_links_html()}</p>"
            return (
                ui_theme.banner(
                    "err",
                    f"Something went wrong while trying to {step}: {failure.message} "
                    "Your selection is kept; press Retry.",
                )
                + links,
                False,
                gr.update(value="Retry"),
            )
        warnings = "".join(ui_theme.banner("warn", w) for w in album.warnings)
        link = (
            '<p style="text-align:center;margin:18px 0">'
            f'<a class="sc-open-link" href="{escape(album.edit_url)}" '
            'target="_blank" rel="noopener">Open your album in Canva</a></p>'
            f'<p class="sc-hint" style="text-align:center">{album.uploaded_count} photos, '
            f"{album.page_count} pages</p>"
        )
        return (
            ui_theme.banner("ok", "Your album is ready!") + link + warnings,
            True,
            gr.update(value="Create another album"),
        )

    with gr.Blocks(title="SpeakCanvas") as demo:
        scan_state = gr.State(None)
        selected_keeper = gr.State(None)
        selected_candidate = gr.State(None)
        generated = gr.State(False)

        header = gr.HTML(ui_theme.render_header(auth.status().state))
        steps = gr.HTML(ui_theme.render_step_bar(0))

        with gr.Tabs() as tabs:
            with gr.Tab("1  Connect", id="connect"):
                gr.Markdown(
                    "### Connect to Canva\nSign in once. Your photos are **not** uploaded yet."
                )
                connect_view = gr.HTML(connect_status())
                connect_btn = gr.Button("Connect to Canva", variant="primary")

            with gr.Tab("2  Scan", id="scan"):
                gr.Markdown("### Choose your photos\nEverything here happens on your computer.")
                folder = gr.Textbox(
                    label="Photo folder path", placeholder="/Users/you/Pictures/Australia"
                )
                target = gr.Number(
                    label="How many photos do you want? (optional)",
                    value=None,
                    precision=0,
                    minimum=1,
                    info="Leave empty and the app decides by quality.",
                )
                scan_btn = gr.Button("Scan photos", variant="primary")
                scan_summary = gr.HTML(ui_theme.empty_state("Choose a folder to begin."))

            with gr.Tab("3  Curate", id="curate"):
                gr.Markdown("### Pick your favorites\nClick a photo, then include or exclude it.")
                counter = gr.HTML(counter_html(None, DEFAULT_PHOTOS_PER_PAGE))
                curate_msg = gr.HTML("")
                gr.Markdown("**Keepers** (in date order)")
                keepers = gr.Gallery(
                    label="Keepers",
                    columns=4,
                    height=380,
                    object_fit="cover",
                    allow_preview=False,
                    interactive=False,
                    buttons=[],
                )
                with gr.Row():
                    exclude_btn = gr.Button("Exclude selected photo")
                    caption_box = gr.Textbox(
                        label="Caption for the selected keeper (Hebrew or English)",
                        lines=1,
                        scale=3,
                    )
                gr.Markdown("**Rejected and duplicate candidates**")
                candidates = gr.Gallery(
                    label="Candidates",
                    columns=4,
                    height=300,
                    object_fit="cover",
                    allow_preview=False,
                    interactive=False,
                    buttons=[],
                )
                include_btn = gr.Button("Include selected photo")

            with gr.Tab("4  Style", id="style"):
                gr.Markdown("### Design your album")
                with gr.Row():
                    with gr.Column():
                        name = gr.Textbox(label="Album name", placeholder="אוסטרליה 2026")
                        direction = gr.Radio(
                            DIRECTION_CHOICES,
                            value=FlowDirection.RTL.value,
                            label="Page flow direction",
                        )
                        size = gr.Radio(
                            SIZE_CHOICES, value=AlbumSize.SQUARE_21.value, label="Album size"
                        )
                        style = gr.Dropdown(
                            STYLE_CHOICES,
                            value=StylePreset.MINIMALIST.value,
                            label="Style and mood",
                        )
                        font = gr.Dropdown(
                            [f.value for f in FontChoice],
                            value=FontChoice.ASSISTANT.value,
                            label="Font",
                        )
                        font_size = gr.Slider(
                            MIN_FONT_SIZE,
                            MAX_FONT_SIZE,
                            value=DEFAULT_FONT_SIZE,
                            step=1,
                            label="Base font size",
                        )
                        per_page = gr.Radio(
                            [1, 2, 3], value=DEFAULT_PHOTOS_PER_PAGE, label="Photos per page"
                        )
                        base_design = gr.Textbox(
                            label="Base Canva Design URL or ID (optional — skips AI credits)",
                            placeholder="https://www.canva.com/design/DAG.../edit",
                        )
                        gr.Markdown(
                            "<span class='sc-hint'><b>1.</b> Open a template or blank canvas in "
                            "Canva (click 'Customize this template' if using a template).<br>"
                            "<b>2.</b> Copy the URL from your browser address bar "
                            "(<code>https://www.canva.com/design/DAG.../edit</code>) and paste "
                            "it here.<br>Photos replace the template's existing photo frames "
                            "in order.</span><br>" + base_design_links_html()
                        )
                        gr.Markdown(
                            "<span class='sc-hint'>Canva may not apply this font exactly; "
                            "you can change it in Canva afterwards.</span>"
                        )
                    with gr.Column():
                        gr.Markdown("**Live preview**")
                        preview = gr.HTML(
                            preview_html(
                                "",
                                FlowDirection.RTL.value,
                                AlbumSize.SQUARE_21.value,
                                StylePreset.MINIMALIST.value,
                                FontChoice.ASSISTANT.value,
                                DEFAULT_FONT_SIZE,
                            )
                        )

            with gr.Tab("5  Create", id="create"):
                gr.Markdown("### Create your album in Canva")
                checklist = gr.HTML("")
                upload_notice = gr.HTML("")
                create_btn = gr.Button(
                    "Create album in Canva", variant="primary", interactive=False
                )
                result = gr.HTML("")

        # Chrome (header and step bar) and the Create tab readiness follow every state change.
        def wire(event: Any) -> None:
            event.then(chrome, [scan_state, name, generated], [header, steps]).then(
                refresh_create, [scan_state, name], [checklist, create_btn, upload_notice]
            )

        wire(connect_btn.click(on_connect, None, [connect_view, tabs]))
        wire(
            scan_btn.click(
                on_scan,
                [folder, target, per_page],
                [
                    scan_summary,
                    scan_state,
                    keepers,
                    candidates,
                    counter,
                    caption_box,
                    selected_keeper,
                    selected_candidate,
                    tabs,
                ],
            )
        )
        keepers.select(on_select_keeper, [scan_state], [selected_keeper, caption_box])
        candidates.select(on_select_candidate, [scan_state], [selected_candidate])
        curate_outputs = [
            scan_state,
            keepers,
            candidates,
            counter,
            curate_msg,
            selected_keeper,
            selected_candidate,
            caption_box,
        ]
        wire(exclude_btn.click(on_exclude, [scan_state, selected_keeper, per_page], curate_outputs))
        wire(
            include_btn.click(
                on_include, [scan_state, selected_candidate, per_page], curate_outputs
            )
        )
        caption_box.input(on_caption, [scan_state, selected_keeper, caption_box], [scan_state])
        per_page.change(counter_html, [scan_state, per_page], [counter])

        preview_inputs: list[Any] = [name, direction, size, style, font, font_size]
        for control in preview_inputs:
            control.change(preview_html, preview_inputs, [preview])
        name.change(refresh_create, [scan_state, name], [checklist, create_btn, upload_notice])
        name.change(chrome, [scan_state, name, generated], [header, steps])

        create_event = create_btn.click(
            on_create,
            [scan_state, name, direction, size, style, font, font_size, per_page, base_design],
            [result, generated, create_btn],
        )
        create_event.then(chrome, [scan_state, name, generated], [header, steps])
        demo.load(chrome, [scan_state, name, generated], [header, steps])
        demo.load(refresh_create, [scan_state, name], [checklist, create_btn, upload_notice])
    return cast(gr.Blocks, demo)


def main() -> None:
    """Launch the app on 127.0.0.1 and open it in the browser."""
    demo = build_app()
    demo.queue()
    demo.launch(
        server_name="127.0.0.1",
        inbrowser=True,
        theme=ui_theme.build_theme(),
        css=ui_theme.CSS,
        js=ui_theme.RTL_AUTO_JS,
        allowed_paths=[str(thumbnail_root())],
    )
