"""Base design id parsing and the create-design skip."""

import pytest

from speak_canvas.models import parse_design_id


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", None),
        ("  ", None),
        (None, None),
        ("DAGabc123XYZ", "DAGabc123XYZ"),
        ("https://www.canva.com/design/DAGabc123XYZ/edit", "DAGabc123XYZ"),
        ("https://www.canva.com/design/DAGabc123XYZ/AbCdEf/edit?utm=1", "DAGabc123XYZ"),
        ("canva.com/design/DAGabc123XYZ", "DAGabc123XYZ"),
    ],
)
def test_parse_design_id(text: str | None, expected: str | None) -> None:
    assert parse_design_id(text) == expected


@pytest.mark.parametrize("text", ["hello", "https://example.com/design/DAGabc123XYZ"])
def test_parse_design_id_rejects_garbage(text: str) -> None:
    with pytest.raises(ValueError):
        parse_design_id(text)
