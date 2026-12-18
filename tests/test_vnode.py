from __future__ import annotations

from Vue.renderer import Fragment, Text, VElement, VFragment, VLabel, VText


def test_normalize_children_flattens_fragments_and_ignores_empty() -> None:
    node = VElement(
        "QHBoxLayout",
        "hello",
        None,
        False,
        1,
        [VText("a"), VFragment(VText("b"), VText("c"))],
        VLabel(text="x"),
    )

    assert [child.type for child in node.children] == [
        Text,
        Text,
        Text,
        Text,
        Text,
        "QLabel",
    ]
    assert [child.text for child in node.children[:-1]] == [
        "hello",
        "1",
        "a",
        "b",
        "c",
    ]


def test_fragment_root_keeps_children() -> None:
    node = VFragment(VLabel(text="a"), VLabel(text="b"))
    assert node.type is Fragment
    assert len(node.children) == 2


def test_element_props_and_key() -> None:
    node = VElement("QLabel", key="foo", text="hello", enabled=False)
    assert node.type == "QLabel"
    assert node.props == {"text": "hello", "enabled": False}
    assert node.key == "foo"
    assert node.el is None
