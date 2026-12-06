SpeakCanvas: Local AI Photo Sorting & Natural Language Canva Album Builder

    "Transform clutter into beautiful, curated Canva albums simply by talking to your computer."

In 1-2 Sentences:

SpeakCanvas is a privacy-first, zero-token desktop application (Gradio + Python) that filters and curates your photos locally, then uses Natural Language to generate, edit, and populate custom albums directly in Canva via MCP/API—leaving the final, gorgeous touch for you in the editor.

Key Highlights:

    Chat to Design: Describe your dream album style, mood, and fonts in natural language to generate layouts.

    Smart Local Sorting: Uses AI & local computer-vision to auto-select, de-clutter, and sequence the best photos with zero LLM costs.

    Effless Injection: Uploads and inserts images & optional captions chronologically with one click.

    RTL Hebrew Support: Out-of-the-box layout awareness for right-to-left readers.

## Getting started

Requires Python 3.12+ and [`uv`](https://docs.astral.sh/uv/).

```bash
uv sync
uv run speak-canvas        # opens the app in your browser on 127.0.0.1
```

1. **Connect** to Canva once (your photos are not uploaded yet).
2. **Scan** a local folder, optionally entering how many photos you want.
3. **Curate** the recommended keepers and add captions.
4. **Style** the album: name, direction (RTL or LTR), size, style, font, photos per page.
5. **Create** the album in Canva and open the link.

Everything before step 5 runs locally with no network and no AI model. Tokens are cached in
`.canva_mcp_tokens.json`, which is git-ignored.

### Development

```bash
uv run pytest                              # unit and offline integration tests
uv run pytest -m slow                      # performance check (500 photos)
uv run pytest -m live tests/live -s        # opt-in, needs a saved Canva login
uv run mypy --strict src && uv run ruff check src tests
```
