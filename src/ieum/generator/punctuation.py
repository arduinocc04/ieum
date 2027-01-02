from __future__ import annotations

from typing import Any


_QUOTES = ("〝", "〞")


def _is_ascii_alnum(char: str) -> bool:
    return char.isascii() and char.isalnum()


def _normalize_text(text: str, quote_open: bool) -> tuple[str, bool]:
    parts: list[str] = []
    index = 0
    length = len(text)

    while index < length:
        char = text[index]

        if char == '"':
            parts.append(_QUOTES[1] if quote_open else _QUOTES[0])
            quote_open = not quote_open
            index += 1
            continue

        if char == ".":
            if index + 1 < length and text[index + 1] == ".":
                while index < length and text[index] == ".":
                    index += 1
                parts.append("……")
                continue
            previous = text[index - 1] if index > 0 else ""
            following = text[index + 1] if index + 1 < length else ""
            if _is_ascii_alnum(following) or previous.isdigit():
                parts.append(".")
            else:
                parts.append("．")
            index += 1
            continue

        if char == ",":
            previous = text[index - 1] if index > 0 else ""
            following = text[index + 1] if index + 1 < length else ""
            if previous.isdigit() and following.isdigit():
                parts.append(",")
            else:
                parts.append("，")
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
            parts.append("（")
            index += 1
            continue

        if char == ")":
            parts.append("）")
            index += 1
            continue

        parts.append(char)
        index += 1

    return "".join(parts), quote_open


def normalize_vertical_korean_punctuation(tokens: list[Any]) -> None:
    for token in tokens:
        children = token.children or []
        quote_open = False
        for child in children:
            if child.type != "text":
                continue
            child.content, quote_open = _normalize_text(
                child.content,
                quote_open,
            )
