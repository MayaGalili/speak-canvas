"""Guard: the deterministic core must not import network, HTTP, or LLM client modules."""

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src" / "speak_canvas"
CORE_MODULES = ["photo_analyzer.py", "layout_engine.py", "rtl_text.py", "curation.py", "models.py"]
FORBIDDEN = {
    "httpx",
    "httpx2",
    "mcp",
    "requests",
    "urllib3",
    "aiohttp",
    "socket",
    "anthropic",
    "openai",
    "google",
    "gradio",
    "langchain",
    "litellm",
    "cohere",
    "mistralai",
}


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module.split(".")[0])
    return found


@pytest.mark.parametrize("module", CORE_MODULES)
def test_core_module_has_no_network_or_llm_imports(module: str) -> None:
    assert _imports(SRC / module).isdisjoint(FORBIDDEN)


def test_core_modules_do_not_use_randomness() -> None:
    for module in CORE_MODULES:
        assert "random" not in _imports(SRC / module)
