from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Optional

from ieum.generator.references import CutoffMode, HeadingSegment


_HEADING_PATTERN = re.compile(
    r"<h([1-6])\b([^>]*)>(.*?)</h\1\s*>",
    re.IGNORECASE | re.DOTALL,
)
_ID_ATTR_PATTERN = re.compile(
    r"\bid\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>]+))",
    re.IGNORECASE,
)
_EXPLICIT_HEADING_ID_PATTERN = re.compile(r"\s*\{#([^\s{}]+)\}\s*$")
_SECTION_NUMBER_PATTERN = re.compile(
    r"<span\b[^>]*\bclass\s*=\s*(?:\"[^\"]*sectionnumber[^\"]*\"|"
    r"'[^']*sectionnumber[^']*')[^>]*>.*?</span\s*>",
    re.IGNORECASE | re.DOTALL,
)
_RUBY_READING_PATTERN = re.compile(
    r"<(?:rt|rp)\b[^>]*>.*?</(?:rt|rp)\s*>",
    re.IGNORECASE | re.DOTALL,
)
_FOLLOWING_ANCHORS_PATTERN = re.compile(
    r"(?:\s+|<!--.*?-->|<a\b[^>]*>\s*</a>)*",
    re.IGNORECASE | re.DOTALL,
)
_ID_ATTR_WITH_SPACE_PATTERN = re.compile(
    r"(?:^|\s)id\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>]+)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Heading:
    level: int
    text: str
    anchor: str
    aliases: tuple[str, ...]
    start: int
    end: int


@dataclass(frozen=True)
class HeadingMatch:
    heading_index: int
    heading: Heading
    fragment: str


@dataclass(frozen=True)
class SectionIndex:
    html: str
    headings: tuple[Heading, ...]
    element_ids: frozenset[str]

    def resolve_heading(
        self, segments: tuple[HeadingSegment, ...]
    ) -> Optional[HeadingMatch]:
        if not segments:
            return None

        current_index = -1
        current_match: Optional[HeadingMatch] = None

        for level, raw_query in segments:
            query = _normalize_space(raw_query)
            if not query:
                return None

            if current_index >= 0:
                parent = self.headings[current_index]
                search_start = current_index + 1
                search_end = len(self.headings)
                for index in range(search_start, len(self.headings)):
                    if self.headings[index].level <= parent.level:
                        search_end = index
                        break
            else:
                search_start = 0
                search_end = len(self.headings)

            if search_start >= search_end:
                return None

            found: Optional[tuple[int, str]] = None

            # Explicit anchors and labels take precedence.
            for index in range(search_start, search_end):
                heading = self.headings[index]
                if query == heading.anchor or query in heading.aliases:
                    found = (index, query)
                    break

            if found is None:
                for index in range(search_start, search_end):
                    heading = self.headings[index]
                    if heading.level == level and heading.text == query:
                        found = (index, heading.anchor)
                        break

            if found is None:
                for index in range(search_start, search_end):
                    heading = self.headings[index]
                    if heading.text == query:
                        found = (index, heading.anchor)
                        break

            if found is None:
                return None

            current_index, fragment = found
            current_match = HeadingMatch(
                heading_index=current_index,
                heading=self.headings[current_index],
                fragment=fragment,
            )

        return current_match

    def resolve_direct_fragment(
        self, segments: tuple[HeadingSegment, ...]
    ) -> Optional[str]:
        match = self.resolve_heading(segments)
        if match is not None:
            return match.fragment
        if len(segments) == 1:
            query = _normalize_space(segments[0][1])
            if query in self.element_ids:
                return query
        return None

    def slice(
        self, match: HeadingMatch, cutoff: CutoffMode
    ) -> str:
        target = match.heading
        stop = len(self.html)

        for heading in self.headings[match.heading_index + 1 :]:
            should_stop = (
                cutoff == "low"
                or (cutoff == "same" and heading.level <= target.level)
                or (cutoff == "high" and heading.level < target.level)
            )
            if should_stop:
                stop = heading.start
                break

        return self.html[target.end : stop].strip()


def _normalize_space(text: str) -> str:
    return " ".join(text.split())


def _parse_id_attr(attrs: str) -> Optional[str]:
    match = _ID_ATTR_PATTERN.search(attrs)
    if match is None:
        return None
    value = next(
        group for group in match.groups() if group is not None
    )
    return html.unescape(value)


def _collect_ids(html_text: str) -> set[str]:
    result: set[str] = set()
    for match in _ID_ATTR_PATTERN.finditer(html_text):
        value = next(
            group for group in match.groups() if group is not None
        )
        if value:
            result.add(html.unescape(value))
    return result


def _set_id_attr(attrs: str, anchor: str) -> str:
    escaped = html.escape(anchor, quote=True)
    if _ID_ATTR_WITH_SPACE_PATTERN.search(attrs):
        return _ID_ATTR_WITH_SPACE_PATTERN.sub(
            f' id="{escaped}"',
            attrs,
            count=1,
        )
    return f'{attrs} id="{escaped}"'


def _inner_text(inner_html: str, remove_section_number: bool) -> str:
    if remove_section_number:
        inner_html = _SECTION_NUMBER_PATTERN.sub("", inner_html)
    inner_html = _RUBY_READING_PATTERN.sub("", inner_html)
    text = re.sub(r"<[^>]*>", "", inner_html)
    return _normalize_space(html.unescape(text))


def _slugify(text: str) -> str:
    slug = _normalize_space(text).casefold()
    slug = re.sub(r"\s+", "-", slug)
    slug = re.sub(r"[^\w\-]+", "", slug, flags=re.UNICODE)
    slug = re.sub(r"-{2,}", "-", slug).strip("-")
    return slug or "section"


def _unique_anchor(base: str, used: set[str]) -> str:
    if base not in used:
        used.add(base)
        return base

    suffix = 2
    while f"{base}-{suffix}" in used:
        suffix += 1
    anchor = f"{base}-{suffix}"
    used.add(anchor)
    return anchor


def _following_aliases(html_text: str, position: int) -> tuple[str, ...]:
    match = _FOLLOWING_ANCHORS_PATTERN.match(html_text, position)
    if match is None or match.end() == position:
        return ()
    return tuple(sorted(_collect_ids(match.group(0))))


def build_section_index(html_text: str, source_format: str) -> SectionIndex:
    matches = list(_HEADING_PATTERN.finditer(html_text))
    if not matches:
        return SectionIndex(
            html=html_text,
            headings=(),
            element_ids=frozenset(_collect_ids(html_text)),
        )

    used_ids = _collect_ids(html_text)
    headings: list[Heading] = []
    output_parts: list[str] = []
    output_length = 0
    last_position = 0

    for match in matches:
        output_parts.append(html_text[last_position : match.start()])
        output_length += match.start() - last_position

        tag_level = int(match.group(1))
        attrs = match.group(2)
        inner_html = match.group(3)

        if source_format == "latex" and tag_level == 1:
            original = html_text[match.start() : match.end()]
            output_parts.append(original)
            output_length += len(original)
            last_position = match.end()
            continue

        level = tag_level if source_format == "markdown" else tag_level - 3
        existing_id = _parse_id_attr(attrs)
        explicit_id: Optional[str] = None

        if source_format == "markdown":
            explicit_match = _EXPLICIT_HEADING_ID_PATTERN.search(inner_html)
            if explicit_match is not None:
                explicit_id = explicit_match.group(1)
                inner_html = inner_html[: explicit_match.start()].rstrip()

        aliases = _following_aliases(html_text, match.end())

        if explicit_id is not None:
            anchor = explicit_id
            used_ids.add(anchor)
            attrs = _set_id_attr(attrs, anchor)
        elif existing_id is not None:
            anchor = existing_id
            used_ids.add(anchor)
        else:
            text_for_slug = _inner_text(
                inner_html, remove_section_number=source_format == "latex"
            )
            anchor = _unique_anchor(_slugify(text_for_slug), used_ids)
            attrs = _set_id_attr(attrs, anchor)

        heading_text = _inner_text(
            inner_html, remove_section_number=source_format == "latex"
        )
        heading_html = (
            f"<h{match.group(1)}{attrs}>{inner_html}</h{match.group(1)}>"
        )

        heading_start = output_length
        output_parts.append(heading_html)
        output_length += len(heading_html)
        headings.append(
            Heading(
                level=level,
                text=heading_text,
                anchor=anchor,
                aliases=aliases,
                start=heading_start,
                end=output_length,
            )
        )
        last_position = match.end()

    output_parts.append(html_text[last_position:])
    result_html = "".join(output_parts)

    return SectionIndex(
        html=result_html,
        headings=tuple(headings),
        element_ids=frozenset(_collect_ids(result_html)),
    )
