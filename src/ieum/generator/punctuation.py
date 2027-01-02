from __future__ import annotations

from typing import Any


def _is_ascii_alnum(char: str) -> bool:
    return char.isascii() and char.isalnum()


def _normalize_text(
    text: str,
    double_quote_open: bool,
    single_quote_open: bool,
) -> tuple[str, bool, bool]:
    parts: list[str] = []
    index = 0
    length = len(text)

    while index < length:
        char = text[index]

        if char == '"':
            parts.append("』" if double_quote_open else "『")
            double_quote_open = not double_quote_open
            index += 1
            continue

        if char == "“":
            parts.append("『")
            index += 1
            continue

        if char == "”":
            parts.append("』")
            index += 1
            continue

        if char == "'":
            previous = text[index - 1] if index > 0 else ""
            following = text[index + 1] if index + 1 < length else ""
            if _is_ascii_alnum(previous) and _is_ascii_alnum(following):
                parts.append(char)
            else:
                parts.append("」" if single_quote_open else "「")
                single_quote_open = not single_quote_open
            index += 1
            continue

        if char == "‘":
            parts.append("「")
            index += 1
            continue

        if char == "’":
            previous = text[index - 1] if index > 0 else ""
            following = text[index + 1] if index + 1 < length else ""
            if _is_ascii_alnum(previous) and _is_ascii_alnum(following):
                parts.append(char)
            else:
                parts.append("」")
            index += 1
            continue

        if char == ".":
            if index + 1 < length and text[index + 1] == ".":
                start = index
                while index < length and text[index] == ".":
                    index += 1
                parts.append("⋮" if index - start <= 3 else "⋮⋮")
                continue
            previous = text[index - 1] if index > 0 else ""
            following = text[index + 1] if index + 1 < length else ""
            if _is_ascii_alnum(following) or previous.isdigit():
                parts.append(".")
            else:
                parts.append("。")
            index += 1
            continue

        if char == "…":
            parts.append("⋮")
            index += 1
            continue

        if char == ",":
            previous = text[index - 1] if index > 0 else ""
            following = text[index + 1] if index + 1 < length else ""
            if previous.isdigit() and following.isdigit():
                parts.append(",")
            else:
                parts.append("、")
            index += 1
            continue

        if char == ":":
            following = text[index + 1] if index + 1 < length else ""
            previous = text[index - 1] if index > 0 else ""
            if previous.isdigit() and following.isdigit():
                parts.append(":")
            elif following == "/" or previous == "/":
                parts.append(":")
            else:
                parts.append("：")
            index += 1
            continue

        if char == ";":
            parts.append("；")
            index += 1
            continue

        if char == "?":
            parts.append("？")
            index += 1
            continue

        if char == "!":
            parts.append("！")
            index += 1
            continue

        if char == "(":
            parts.append("︵")
            index += 1
            continue

        if char == ")":
            parts.append("︶")
            index += 1
            continue

        if char in {"（", "["}:
            parts.append({"（": "︵", "[": "︹"}[char])
            index += 1
            continue

        if char in {"）", "]"}:
            parts.append({"）": "︶", "]": "︺"}[char])
            index += 1
            continue

        if char == "《":
            parts.append("︽")
            index += 1
            continue

        if char == "》":
            parts.append("︾")
            index += 1
            continue

        if char in {"—", "―"}:
            parts.append("｜")
            index += 1
            continue

        if char in {"~", "～"}:
            parts.append("⌇")
            index += 1
            continue

        parts.append(char)
        index += 1

    return "".join(parts), double_quote_open, single_quote_open


def normalize_vertical_korean_punctuation(tokens: list[Any]) -> None:
    for token in tokens:
        children = token.children or []
        double_quote_open = False
        single_quote_open = False
        for child in children:
            if child.type != "text":
                continue
            (
                child.content,
                double_quote_open,
                single_quote_open,
            ) = _normalize_text(
                child.content,
                double_quote_open,
                single_quote_open,
            )
