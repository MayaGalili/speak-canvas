"""Styling for the Gradio app: theme, CSS, step bar, and photo badges. No application logic."""

from __future__ import annotations

from html import escape

import gradio as gr

STEPS: tuple[str, ...] = ("Connect", "Scan", "Curate", "Style", "Create")

ACCENT = "#ff7a59"

CSS = """
.gradio-container { max-width: 1100px !important; margin: 0 auto; }
#sc-header { display: flex; align-items: center; justify-content: space-between;
  padding: 8px 4px 16px; }
#sc-header h1 { margin: 0; font-size: 1.8rem; }
#sc-header p { margin: 2px 0 0; opacity: .7; }
.sc-chip { display: inline-flex; align-items: center; gap: 8px; padding: 6px 14px;
  border-radius: 999px; background: var(--block-background-fill); font-weight: 600;
  border: 1px solid var(--border-color-primary); }
.sc-dot { width: 10px; height: 10px; border-radius: 50%; background: #9aa0a6; }
.sc-chip.connected .sc-dot { background: #34a853; }
.sc-chip.expired .sc-dot { background: #f9ab00; }
.sc-steps { display: flex; gap: 8px; margin: 4px 0 12px; flex-wrap: wrap; }
.sc-step { display: flex; align-items: center; gap: 8px; padding: 6px 14px;
  border-radius: 999px; border: 1px solid var(--border-color-primary); opacity: .65; }
.sc-step .num { width: 22px; height: 22px; border-radius: 50%; display: grid;
  place-items: center; font-size: .8rem; background: var(--neutral-200); color: #333; }
.sc-step.current { opacity: 1; border-color: __ACCENT__; font-weight: 700; }
.sc-step.current .num { background: __ACCENT__; color: white; }
.sc-step.done { opacity: 1; }
.sc-step.done .num { background: #34a853; color: white; }
.sc-badge { display: inline-block; padding: 2px 10px; border-radius: 999px;
  font-size: .78rem; font-weight: 700; margin-right: 4px; }
.sc-badge.keeper { background: #e6f4ea; color: #137333; }
.sc-badge.duplicate { background: #eceff1; color: #455a64; }
.sc-badge.blurry { background: #fef3c7; color: #92400e; }
.sc-badge.people { background: #e8f0fe; color: #1a56c4; }
.sc-badge.other { background: #fce8e6; color: #a50e0e; }
.sc-card { border: 1px solid var(--border-color-primary); border-radius: 16px;
  padding: 14px 18px; background: var(--block-background-fill); }
.sc-stats { display: flex; gap: 12px; flex-wrap: wrap; }
.sc-stat { flex: 1; min-width: 120px; text-align: center; }
.sc-stat b { display: block; font-size: 1.6rem; }
.sc-hint { opacity: .75; }
.sc-banner { padding: 10px 14px; border-radius: 12px; margin: 6px 0; }
.sc-banner.ok { background: #e6f4ea; color: #137333; }
.sc-banner.warn { background: #fef3c7; color: #92400e; }
.sc-banner.err { background: #fce8e6; color: #a50e0e; }
.sc-preview { padding: 18px; border-radius: 14px; border: 1px dashed var(--border-color-primary); }
.sc-empty { text-align: center; padding: 28px; opacity: .65; }
.sc-open-link { display: inline-block; padding: 14px 28px; border-radius: 14px;
  background: __ACCENT__; color: white !important; font-weight: 700; font-size: 1.1rem;
  text-decoration: none; }
textarea:lang(he), input:lang(he) { direction: rtl; }
""".replace("__ACCENT__", ACCENT)

RTL_AUTO_JS = """
() => {
  const hebrew = /[\\u0590-\\u05FF]/;
  document.addEventListener('input', (event) => {
    const el = event.target;
    if (el && (el.tagName === 'TEXTAREA' || el.tagName === 'INPUT') && el.type !== 'number') {
      el.dir = hebrew.test(el.value) ? 'rtl' : 'ltr';
    }
  });
}
"""


def build_theme() -> gr.themes.Base:
    """Soft theme with one warm accent and Heebo for Hebrew and Latin text."""
    return gr.themes.Soft(
        primary_hue=gr.themes.colors.orange,
        neutral_hue=gr.themes.colors.slate,
        radius_size=gr.themes.sizes.radius_lg,
        font=[gr.themes.GoogleFont("Heebo"), "system-ui", "sans-serif"],
    )


def render_header(connection_state: str) -> str:
    """Header with the app name, tagline, and Canva connection chip."""
    labels = {
        "connected": "Connected to Canva",
        "expired": "Canva access expired",
        "not_connected": "Not connected",
    }
    state = connection_state if connection_state in labels else "not_connected"
    return (
        '<div id="sc-header"><div><h1>SpeakCanvas</h1>'
        "<p>Turn a folder of photos into a Canva album.</p></div>"
        f'<span class="sc-chip {state}"><span class="sc-dot"></span>{labels[state]}</span></div>'
    )


def render_step_bar(current: int, done: frozenset[int] = frozenset()) -> str:
    """Numbered step bar. `current` and `done` are zero-based step indices."""
    items = []
    for index, name in enumerate(STEPS):
        css = "sc-step"
        mark = str(index + 1)
        if index in done:
            css += " done"
            mark = "&#10003;"
        if index == current:
            css += " current"
        items.append(f'<div class="{css}"><span class="num">{mark}</span>{escape(name)}</div>')
    return f'<div class="sc-steps">{"".join(items)}</div>'


def badge(kind: str, text: str) -> str:
    """A small text badge. `kind` is keeper, duplicate, blurry, people, or other."""
    return f'<span class="sc-badge {escape(kind)}">{escape(text)}</span>'


def banner(kind: str, message: str) -> str:
    """A friendly banner. `kind` is ok, warn, or err."""
    return f'<div class="sc-banner {escape(kind)}">{escape(message)}</div>'


def empty_state(message: str) -> str:
    return f'<div class="sc-empty">{escape(message)}</div>'
