from __future__ import annotations

import re
from typing import Any, Optional

from markdown_it.token import Token


_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9]+(?:[.,][A-Za-z0-9]+)*")


def _vertical_token_class(text: str) -> Optional[str]:
    if text.isdigit():
        return "tcy" if len(text) <= 2 else None
    if text.isascii() and text.isalpha():
        if len(text) == 1:
            return "upright" if text.isupper() else None
        if len(text) == 2:
            return "tcy"
        if len(text) == 3 and text.isupper():
            return "upright"
        return None
    if len(text) == 2 and text.isascii() and text.isalnum():
        return "tcy"
    return None


def _text_token(content: str) -> Token:
    token = Token("text", "", 0)
    token.content = content
    return token


def _html_token(content: str) -> Token:
    token = Token("html_inline", "", 0)
    token.content = content
    return token


def _split_text_token(token: Any) -> Optional[list[Token]]:
    content = token.content or ""
    replacement: list[Token] = []
    cursor = 0
    for match in _TOKEN_PATTERN.finditer(content):
        css_class = _vertical_token_class(match.group(0))
        if css_class is None:
            continue
        if match.start() > cursor:
            replacement.append(_text_token(content[cursor : match.start()]))
        replacement.extend(
            [
                _html_token(f'<span class="{css_class}">'),
                _text_token(match.group(0)),
                _html_token("</span>"),
            ]
        )
        cursor = match.end()
    if not replacement:
        return None
    if cursor < len(content):
        replacement.append(_text_token(content[cursor:]))
    return replacement


def apply_vertical_typography(tokens: list[Any]) -> None:
    for token in tokens:
        children = token.children
        if not children:
            continue
        new_children: list[Any] = []
        changed = False
        for child in children:
            if child.type != "text":
                new_children.append(child)
                continue
            replacement = _split_text_token(child)
            if replacement is None:
                new_children.append(child)
            else:
                changed = True
                new_children.extend(replacement)
        if changed:
            token.children = new_children
