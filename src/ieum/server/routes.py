from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from ieum.generator import GenerationResult
from ieum.generator.i18n import I18nConfig


def _output_path_to_url(output_root: Path, output_path: Path) -> str:
    relative = output_path.resolve().relative_to(output_root.resolve())
    if relative.as_posix() == "index.html":
        return "/"
    if relative.name == "index.html":
        return "/" + quote(relative.parent.as_posix(), safe="/") + "/"
    return "/" + quote(relative.as_posix(), safe="/")


def _accepted_languages(header: str) -> list[str]:
    entries: list[tuple[float, int, str]] = []
    for index, raw_entry in enumerate(header.split(",")):
        pieces = raw_entry.strip().split(";")
        token = pieces[0].strip().lower()
        if not token:
            continue
        quality = 1.0
        for parameter in pieces[1:]:
            name, separator, value = parameter.strip().partition("=")
            if not separator or name.lower() != "q":
                continue
            try:
                quality = float(value)
            except ValueError:
                quality = 0.0
        if quality > 0:
            entries.append((-quality, index, token))
    entries.sort()
    return [token for _, _, token in entries]


@dataclass(frozen=True)
class RouteIndex:
    default_language: Optional[str]
    languages: tuple[str, ...]
    pages: dict[str, dict[str, str]] = field(default_factory=dict)
    i18n_enabled: bool = False

    @classmethod
    def from_generation(
        cls,
        output_root: Path,
        result: GenerationResult,
        i18n: Optional[I18nConfig],
    ) -> RouteIndex:
        pages: dict[str, dict[str, str]] = {}
        for post in result.posts:
            url = _output_path_to_url(output_root, post.output_path)
            pages.setdefault(post.logical_id, {})[post.language] = url

        if i18n is not None:
            return cls(
                default_language=i18n.default_language,
                languages=i18n.language_codes,
                pages=pages,
                i18n_enabled=True,
            )

        languages = tuple(
            sorted(
                {
                    language
                    for by_language in pages.values()
                    for language in by_language
                    if language
                }
            )
        )
        return cls(
            default_language=languages[0] if languages else None,
            languages=languages,
            pages=pages,
            i18n_enabled=False,
        )

    @property
    def has_i18n(self) -> bool:
        return self.i18n_enabled

    def resolve_page(
        self,
        logical_id: str,
        requested_language: str,
    ) -> Optional[str]:
        available = self.pages.get(logical_id)
        if not available:
            return None
        if requested_language in available:
            return available[requested_language]
        if self.default_language in available:
            return available[self.default_language]
        for language in self.languages:
            if language in available:
                return available[language]
        for language in sorted(available):
            return available[language]
        return None

    def resolve_home(self, accept_language: str) -> Optional[str]:
        available = self.pages.get("")
        if not available:
            return None

        for token in _accepted_languages(accept_language):
            if token == "*":
                break
            if token in available:
                return available[token]
            primary = token.split("-", 1)[0]
            for language in self.languages:
                if (
                    language in available
                    and language.split("-", 1)[0] == primary
                ):
                    return available[language]

        if self.default_language in available:
            return available[self.default_language]
        for language in self.languages:
            if language in available:
                return available[language]
        for language in sorted(available):
            return available[language]
        return None
