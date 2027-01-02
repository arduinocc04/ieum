from __future__ import annotations

import html
import posixpath
import re
import secrets
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Literal, Optional

from markdown_it import MarkdownIt
from markdown_it.token import Token
from mdit_py_plugins.texmath import texmath_plugin

from ieum.generator.youtube import (
    iter_youtube_urls,
    render_youtube_embed,
)


ReferenceKind = Literal["link", "embed"]
CutoffMode = Literal["low", "same", "high"]
HeadingSegment = tuple[int, str]

_MODE_PATTERN = re.compile(r"\$(low|same|high)$")
_URL_ATTR_PATTERN = re.compile(
    r"(?P<prefix>\b(?:href|src|poster)\s*=\s*)"
    r"(?P<quote>[\"'])(?P<value>.*?)(?P=quote)",
    re.IGNORECASE | re.DOTALL,
)
_HTML_TAG_PATTERN = re.compile(r"<[^>]+>", re.DOTALL)
_URL_SCHEME_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
_SENTENCE_BOUNDARY_PATTERN = re.compile(
    r"(?:[.!?。！？]+[\"'”’)\]]*(?:\s+|$)|(?:\r?\n)+)"
)


@dataclass(frozen=True)
class Reference:
    kind: ReferenceKind
    target: str
    headings: tuple[HeadingSegment, ...] = ()
    cutoff: CutoffMode = "low"
    label: str = ""
    context: str = field(default="", compare=False)
    context_start: int = field(default=-1, compare=False)
    context_end: int = field(default=-1, compare=False)


@dataclass(frozen=True)
class StoredReference:
    owner_id: str
    reference: Reference


@dataclass(frozen=True)
class StoredUrl:
    owner_id: str
    url: str


def _is_valid_target_id(target: str) -> bool:
    if not target or target.startswith("/") or target.endswith("/"):
        return False
    if "\\" in target or "\x00" in target:
        return False
    parts = target.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return False
    return True


def _parse_heading_segments(fragment: str) -> tuple[HeadingSegment, ...]:
    suffix = _MODE_PATTERN.search(fragment)
    heading_part = fragment
    if suffix is not None:
        heading_part = fragment[: suffix.start()].rstrip()

    if not heading_part:
        return ()

    segments: list[HeadingSegment] = []
    position = 0
    for match in re.finditer(r"(#+)([^#]+)", heading_part):
        if match.start() != position:
            return ()
        text = " ".join(match.group(2).split())
        if not text:
            return ()
        segments.append((len(match.group(1)), text))
        position = match.end()

    if position != len(heading_part) or not segments:
        return ()
    return tuple(segments)


def parse_reference(content: str) -> Optional[Reference]:
    if not content or "\n" in content or "\r" in content or "[[" in content:
        return None

    kind: ReferenceKind = "link"
    body = content
    if body.startswith("@"):
        kind = "embed"
        body = body[1:]
    if not body or body.startswith("@"):
        return None

    label = ""
    if "|" in body:
        body, raw_label = body.split("|", 1)
        label = raw_label.strip()

    body = body.strip()
    if not body:
        return None

    has_mode = _MODE_PATTERN.search(body) is not None
    if "#" not in body:
        if has_mode:
            return None
        return Reference(
            kind=kind,
            target=body,
            label=label,
        ) if _is_valid_target_id(body) else None

    target, raw_fragment = body.split("#", 1)
    target = target.strip()
    if not _is_valid_target_id(target):
        return None

    if kind == "link" and has_mode:
        return None

    full_fragment = "#" + raw_fragment
    mode_match = _MODE_PATTERN.search(full_fragment)
    cutoff: CutoffMode = "low"
    if mode_match is not None:
        cutoff = mode_match.group(1)  # type: ignore[assignment]

    segments = _parse_heading_segments(full_fragment)
    if not segments:
        return None

    return Reference(
        kind=kind,
        target=target,
        headings=segments,
        cutoff=cutoff,
        label=label,
    )


class TokenStore:
    def __init__(self) -> None:
        self._nonce = secrets.token_hex(12)
        self._entries: list[tuple[str, Any]] = []
        self._pattern = re.compile(
            r"__IEUM_" + re.escape(self._nonce) + r"_(\d+)__"
        )

    def _add(self, kind: str, payload: Any) -> str:
        index = len(self._entries)
        self._entries.append((kind, payload))
        return f"__IEUM_{self._nonce}_{index}__"

    def add_reference(self, owner_id: str, reference: Reference) -> str:
        return self._add(
            "ref", StoredReference(owner_id=owner_id, reference=reference)
        )

    def add_url(self, owner_id: str, url: str) -> str:
        return self._add("url", StoredUrl(owner_id=owner_id, url=url))

    def replace_embed_references(
        self, text: str, resolver: Callable[[StoredReference], str]
    ) -> str:
        def replacement(match: re.Match[str]) -> str:
            kind, payload = self._entries[int(match.group(1))]
            if kind == "ref" and payload.reference.kind == "embed":
                return resolver(payload)
            return match.group(0)

        return self._pattern.sub(replacement, text)

    def resolve_all(
        self,
        text: str,
        reference_resolver: Callable[[StoredReference], str],
        url_resolver: Callable[[StoredUrl], str],
    ) -> str:
        def replacement(match: re.Match[str]) -> str:
            kind, payload = self._entries[int(match.group(1))]
            if kind == "ref":
                return reference_resolver(payload)
            return url_resolver(payload)

        return self._pattern.sub(replacement, text)


def _wiki_inline_rule(state: Any, silent: bool) -> bool:
    if silent:
        return False

    source = state.src
    start = state.pos
    if source[start : start + 2] != "[[":
        return False
    if getattr(state, "linkLevel", 0) > 0:
        return False

    end = source.find("]]", start + 2)
    if end == -1:
        return False

    content = source[start + 2 : end]
    if "\n" in content or "\r" in content:
        return False
    reference = parse_reference(content)
    if reference is None:
        return False

    if not silent:
        token = state.push(
            "wiki_embed" if reference.kind == "embed" else "wiki_link",
            "",
            0,
        )
        token.content = source[start : end + 2]
        token.meta = {"reference": reference}
        token.markup = "[["

    state.pos = end + 2
    return True


def _ruby_inline_rule(state: Any, silent: bool) -> bool:
    source = state.src
    start = state.pos
    if source[start] != "{":
        return False

    end = source.find("}", start + 1, state.posMax)
    if end == -1:
        return False

    content = source[start + 1 : end]
    if (
        "\n" in content
        or "\r" in content
        or "{" in content
        or content.count("|") != 1
    ):
        return False

    raw_base, raw_reading = content.split("|", 1)
    base = raw_base.strip()
    reading = raw_reading.strip()
    if not base or not reading:
        return False

    if not silent:
        token = state.push("ruby", "", 0)
        token.content = source[start : end + 1]
        token.meta = {"base": base, "reading": reading}
        token.markup = "{"

    state.pos = end + 1
    return True


def _wiki_block_rule(state: Any) -> None:
    tokens = state.tokens
    index = 0
    while index + 2 < len(tokens):
        if (
            tokens[index].type == "paragraph_open"
            and tokens[index + 1].type == "inline"
            and tokens[index + 2].type == "paragraph_close"
        ):
            children = tokens[index + 1].children or []
            meaningful = []
            for child in children:
                if child.type in ("text", "softbreak", "hardbreak", "escape"):
                    if not child.content.strip():
                        continue
                meaningful.append(child)
            if meaningful and all(
                child.type == "wiki_embed" for child in meaningful
            ):
                tokens[index].hidden = True
                tokens[index + 2].hidden = True
        index += 1


def _sentence_ranges(text: str) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    start = 0
    for match in _SENTENCE_BOUNDARY_PATTERN.finditer(text):
        end = match.end()
        if end <= start:
            continue
        ranges.append((start, end))
        start = end
    if start < len(text):
        ranges.append((start, len(text)))
    return ranges or [(0, len(text))]


def _normalize_sentence_with_span(
    raw_sentence: str,
    mention_start: int,
    mention_end: int,
) -> tuple[str, int, int]:
    normalized: list[str] = []
    start_map: dict[int, int] = {}
    end_map: dict[int, int] = {}
    pending_space = False

    for index, character in enumerate(raw_sentence):
        if character.isspace():
            if normalized:
                pending_space = True
            continue
        if pending_space:
            normalized.append(" ")
            pending_space = False
        position = len(normalized)
        normalized.append(character)
        start_map[index] = position
        end_map[index] = position + 1

    sentence = "".join(normalized)
    mentioned_positions = [
        index
        for index in range(mention_start, mention_end)
        if index in start_map
    ]
    if not mentioned_positions:
        return sentence, -1, -1
    return (
        sentence,
        start_map[mentioned_positions[0]],
        end_map[mentioned_positions[-1]],
    )


def _attach_reference_contexts(tokens: list[Any]) -> None:
    for token in tokens:
        children = token.children
        if not children:
            continue

        pieces: list[str] = []
        length = 0
        mentions: list[tuple[int, int, Any]] = []
        for child in children:
            child_type = child.type
            if child_type in {
                "text",
                "code_inline",
                "math_inline",
                "math_block",
                "escape",
            }:
                piece = child.content or ""
            elif child_type in {"softbreak", "hardbreak"}:
                piece = " "
            elif child_type == "html_inline":
                piece = html.unescape(
                    re.sub(r"<[^>]*>", "", child.content or "")
                )
            elif child_type == "image":
                piece = child.content or ""
            elif child_type == "youtube_embed":
                piece = child.content or ""
            elif child_type == "ruby":
                piece = str(child.meta.get("base", ""))
            elif child_type in {"wiki_link", "wiki_embed"}:
                reference = child.meta.get("reference")
                if reference is None:
                    piece = child.content or ""
                else:
                    piece = reference.label or reference.target
                    mentions.append(
                        (length, length + len(piece), child)
                    )
            else:
                piece = ""
            pieces.append(piece)
            length += len(piece)

        if not mentions:
            continue

        plain_text = "".join(pieces)
        ranges = _sentence_ranges(plain_text)
        for start, end, child in mentions:
            sentence = ""
            sentence_start = -1
            sentence_end = -1
            for range_start, range_end in ranges:
                if range_start <= start < range_end:
                    (
                        sentence,
                        sentence_start,
                        sentence_end,
                    ) = _normalize_sentence_with_span(
                        plain_text[range_start:range_end],
                        start - range_start,
                        end - range_start,
                    )
                    break
            if not sentence:
                continue
            reference = child.meta["reference"]
            child.meta["reference"] = replace(
                reference,
                context=sentence,
                context_start=sentence_start,
                context_end=sentence_end,
            )


def _youtube_rule(state: Any) -> None:
    for token in state.tokens:
        children = token.children
        if not children:
            continue

        new_children: list[Any] = []
        link_depth = 0
        for child in children:
            if child.type == "link_open":
                link_depth += 1
                new_children.append(child)
                continue
            if child.type == "link_close":
                link_depth = max(0, link_depth - 1)
                new_children.append(child)
                continue
            if child.type != "text" or link_depth > 0:
                new_children.append(child)
                continue

            content = child.content
            cursor = 0
            for start, end, video_id, start_time in iter_youtube_urls(
                content
            ):
                if start > cursor:
                    before = Token("text", "", 0)
                    before.content = content[cursor:start]
                    new_children.append(before)
                embed = Token("youtube_embed", "", 0)
                embed.content = content[start:end]
                embed.meta = {
                    "video_id": video_id,
                    "start": start_time,
                }
                new_children.append(embed)
                cursor = end
            if cursor == 0:
                new_children.append(child)
            elif cursor < len(content):
                after = Token("text", "", 0)
                after.content = content[cursor:]
                new_children.append(after)
        token.children = new_children


def _render_wiki_token(
    tokens: Any,
    index: int,
    options: Any,
    env: Any,
) -> str:
    store: TokenStore = env["ieum_token_store"]
    owner_id: str = env["ieum_owner_id"]
    reference: Reference = tokens[index].meta["reference"]
    return store.add_reference(owner_id, reference)


def _render_youtube_token(
    tokens: Any,
    index: int,
    options: Any,
    env: Any,
) -> str:
    meta = tokens[index].meta
    return render_youtube_embed(
        meta["video_id"],
        meta.get("start", 0),
    )


def _render_ruby_token(
    tokens: Any,
    index: int,
    options: Any,
    env: Any,
) -> str:
    meta = tokens[index].meta
    base = html.escape(meta["base"])
    reading = html.escape(meta["reading"])
    return f"<ruby>{base}<rt>{reading}</rt></ruby>"


def create_markdown_parser() -> MarkdownIt:
    md = MarkdownIt().enable("table").use(
        texmath_plugin, delimiters="dollars"
    )
    md.inline.ruler.before("html_inline", "ieum_wiki", _wiki_inline_rule)
    md.inline.ruler.before("html_inline", "ieum_ruby", _ruby_inline_rule)
    md.core.ruler.after("inline", "ieum_wiki_blocks", _wiki_block_rule)
    md.core.ruler.after(
        "ieum_wiki_blocks",
        "ieum_youtube",
        _youtube_rule,
    )
    md.renderer.rules["wiki_link"] = _render_wiki_token
    md.renderer.rules["wiki_embed"] = _render_wiki_token
    md.renderer.rules["youtube_embed"] = _render_youtube_token
    md.renderer.rules["ruby"] = _render_ruby_token
    return md


def collect_markdown_references(tokens: list[Any]) -> list[Reference]:
    references: list[Reference] = []
    for token in tokens:
        children = token.children or []
        for child in children:
            if child.type in ("wiki_link", "wiki_embed"):
                references.append(child.meta["reference"])
    return references


def parse_markdown_with_references(
    md: MarkdownIt, source: str
) -> tuple[list[Any], list[Reference]]:
    tokens = md.parse(source, {})
    _attach_reference_contexts(tokens)
    return tokens, collect_markdown_references(tokens)


def render_markdown_tokens(
    md: MarkdownIt,
    tokens: list[Any],
    store: TokenStore,
    owner_id: str,
) -> str:
    env = {
        "ieum_token_store": store,
        "ieum_owner_id": owner_id,
    }
    return md.renderer.render(tokens, md.options, env)


def _is_relative_url(url: str) -> bool:
    if not url or url.startswith("/") or url.startswith("//"):
        return False
    if _URL_SCHEME_PATTERN.match(url):
        return False
    return True


def tokenize_relative_urls(
    html_text: str, owner_id: str, store: TokenStore
) -> str:
    def replacement(match: re.Match[str]) -> str:
        prefix = match.group("prefix")
        quote = match.group("quote")
        raw_url = html.unescape(match.group("value"))
        if not _is_relative_url(raw_url):
            return match.group(0)
        token = store.add_url(owner_id, raw_url)
        return f"{prefix}{quote}{token}{quote}"

    def replace_in_tag(tag_match: re.Match[str]) -> str:
        tag = tag_match.group(0)
        if tag.startswith("<!"):
            return tag
        return _URL_ATTR_PATTERN.sub(replacement, tag)

    return _HTML_TAG_PATTERN.sub(replace_in_tag, html_text)


def _dir_posix(path: Path) -> str:
    value = path.as_posix()
    return "" if value == "." else value


def relative_page_url(
    from_dir: Path,
    to_dir: Path,
    *,
    fragment: str = "",
    query: str = "",
) -> str:
    from_value = _dir_posix(from_dir)
    to_value = _dir_posix(to_dir)
    target_file = (
        posixpath.join(to_value, "index.html")
        if to_value
        else "index.html"
    )
    path = posixpath.relpath(target_file, from_value or ".")
    if query:
        path += f"?{query}"
    if fragment:
        path += f"#{fragment}"
    return path


def resolve_raw_url(
    url: str,
    *,
    host_id: str,
    host_dir: Path,
    owner_id: str,
    owner_dir: Path,
) -> str:
    from urllib.parse import urlsplit

    parts = urlsplit(url)
    if parts.scheme or parts.netloc or parts.path.startswith("/"):
        return url

    path = parts.path
    if not path:
        if host_id == owner_id:
            return url
        return relative_page_url(
            host_dir,
            owner_dir,
            fragment=parts.fragment,
            query=parts.query,
        )

    owner_value = _dir_posix(owner_dir)
    host_value = _dir_posix(host_dir)
    joined = posixpath.normpath(posixpath.join(owner_value, path))

    if joined == "." and path.endswith("/"):
        return relative_page_url(
            host_dir,
            Path("."),
            fragment=parts.fragment,
            query=parts.query,
        )

    relative = posixpath.relpath(joined, host_value or ".")
    if path.endswith("/") and not relative.endswith("/"):
        relative += "/"
    if relative == ".":
        relative = "./"

    if parts.query:
        relative += f"?{parts.query}"
    if parts.fragment:
        relative += f"#{parts.fragment}"
    return relative
