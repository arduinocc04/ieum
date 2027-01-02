from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import yaml

from ieum.generator.i18n import I18nConfig


@dataclass(frozen=True)
class LocalizedAliases:
    title: str
    aliases: tuple[str, ...]


@dataclass(frozen=True)
class AliasResolution:
    canonical_id: Optional[str] = None
    ambiguous_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class AliasConfig:
    entries: dict[str, dict[str, LocalizedAliases]]
    aliases_by_language: dict[str, dict[str, tuple[str, ...]]]
    aliases_globally: dict[str, tuple[str, ...]]

    def resolve(
        self,
        target: str,
        owner_language: str,
        default_language: str,
    ) -> AliasResolution:
        if target in self.entries:
            return AliasResolution(canonical_id=target)

        for language in (owner_language, default_language):
            matches = self.aliases_by_language.get(language, {}).get(
                target, ()
            )
            if len(matches) == 1:
                return AliasResolution(canonical_id=matches[0])
            if len(matches) > 1:
                return AliasResolution(ambiguous_ids=matches)

        matches = self.aliases_globally.get(target, ())
        if len(matches) == 1:
            return AliasResolution(canonical_id=matches[0])
        if len(matches) > 1:
            return AliasResolution(ambiguous_ids=matches)
        return AliasResolution()

    def title_for(
        self,
        canonical_id: str,
        language: str,
        default_language: str,
        language_codes: tuple[str, ...],
    ) -> str:
        localized = self.entries.get(canonical_id, {})
        for candidate in (language, default_language, *language_codes):
            if candidate in localized:
                return localized[candidate].title
        return canonical_id


def _is_valid_canonical_id(value: str) -> bool:
    if (
        not value
        or value.startswith("/")
        or value.endswith("/")
        or "\\" in value
        or "\x00" in value
    ):
        return False
    return all(
        part not in {"", ".", ".."}
        for part in value.split("/")
    )


def _read_alias_list(
    raw: Any,
    *,
    path: Path,
    canonical_id: str,
    language: str,
) -> tuple[str, ...]:
    if isinstance(raw, str):
        values = [raw]
    elif isinstance(raw, list):
        values = raw
    else:
        raise ValueError(
            f"{path}: aliases for {canonical_id!r}.{language!r} must be "
            "a string or a list of strings"
        )

    aliases: list[str] = []
    seen: set[str] = set()
    for index, value in enumerate(values):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(
                f"{path}: alias {index} for "
                f"{canonical_id!r}.{language!r} must be a non-empty string"
            )
        alias = value.strip()
        if alias not in seen:
            seen.add(alias)
            aliases.append(alias)
    if not aliases:
        raise ValueError(
            f"{path}: aliases for "
            f"{canonical_id!r}.{language!r} must not be empty"
        )
    return tuple(aliases)


def load_alias_config(path: Path, i18n: I18nConfig) -> AliasConfig:
    try:
        raw = path.read_text(encoding="utf-8")
        data: Any = yaml.safe_load(raw)
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise ValueError(f"{path}: could not load alias config: {exc}") from exc

    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: alias config must be a YAML mapping")

    entries: dict[str, dict[str, LocalizedAliases]] = {}
    configured_languages = set(i18n.languages)
    for raw_canonical, raw_languages in data.items():
        if not isinstance(raw_canonical, str):
            raise ValueError(
                f"{path}: canonical alias IDs must be strings"
            )
        canonical_id = raw_canonical.strip()
        if not _is_valid_canonical_id(canonical_id):
            raise ValueError(
                f"{path}: invalid canonical alias ID "
                f"{raw_canonical!r}"
            )
        if not isinstance(raw_languages, dict):
            raise ValueError(
                f"{path}: aliases for {canonical_id!r} must map "
                "languages to strings or lists of strings"
            )

        localized: dict[str, LocalizedAliases] = {}
        for raw_language, raw_values in raw_languages.items():
            if not isinstance(raw_language, str):
                raise ValueError(
                    f"{path}: alias language names must be strings"
                )
            language = raw_language.strip()
            if language not in configured_languages:
                raise ValueError(
                    f"{path}: alias language {language!r} is not listed "
                    "in the i18n config"
                )
            aliases = _read_alias_list(
                raw_values,
                path=path,
                canonical_id=canonical_id,
                language=language,
            )
            localized[language] = LocalizedAliases(
                title=aliases[0],
                aliases=aliases,
            )
        entries[canonical_id] = localized

    by_language_sets: dict[str, dict[str, set[str]]] = {}
    for canonical_id, localized in entries.items():
        for language, alias_entry in localized.items():
            language_aliases = by_language_sets.setdefault(language, {})
            for alias in alias_entry.aliases:
                language_aliases.setdefault(alias, set()).add(canonical_id)

    aliases_by_language: dict[str, dict[str, tuple[str, ...]]] = {}
    global_sets: dict[str, set[str]] = {}
    for language, language_aliases in by_language_sets.items():
        ordered_language: dict[str, tuple[str, ...]] = {}
        for alias, canonical_ids in language_aliases.items():
            ordered = tuple(sorted(canonical_ids))
            ordered_language[alias] = ordered
            global_sets.setdefault(alias, set()).update(canonical_ids)
        aliases_by_language[language] = ordered_language

    return AliasConfig(
        entries=entries,
        aliases_by_language=aliases_by_language,
        aliases_globally={
            alias: tuple(sorted(canonical_ids))
            for alias, canonical_ids in global_sets.items()
        },
    )


def find_alias_config(
    source_root: Path,
    i18n_config_path: Optional[Path] = None,
) -> Optional[Path]:
    candidates: list[Path] = []
    if i18n_config_path is not None:
        candidates.append(i18n_config_path.parent / "aliases.yaml")
    candidates.extend(
        [
            source_root.parent / "config" / "aliases.yaml",
            source_root / "config" / "aliases.yaml",
            Path.cwd() / "config" / "aliases.yaml",
        ]
    )

    seen: set[Path] = set()
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        if resolved.is_file():
            return resolved
    return None
