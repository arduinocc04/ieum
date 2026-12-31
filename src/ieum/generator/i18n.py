from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import yaml


_LANG_PATTERN = re.compile(r"^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*$")


def _normalize_language(code: str) -> str:
    primary, separator, remainder = code.partition("-")
    return primary.lower() + separator + remainder


@dataclass(frozen=True)
class I18nConfig:
    default_language: str
    languages: dict[str, dict[str, str]]

    @property
    def language_codes(self) -> tuple[str, ...]:
        return tuple(self.languages.keys())

    def ui_string(
        self,
        language: str,
        key: str,
        fallback: str,
    ) -> str:
        for candidate in (language, self.default_language):
            value = self.languages.get(candidate, {}).get(key)
            if isinstance(value, str):
                return value
        return fallback


def load_i18n_config(path: Path) -> I18nConfig:
    try:
        raw = path.read_text(encoding="utf-8")
        data: Any = yaml.safe_load(raw)
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise ValueError(f"{path}: could not load i18n config: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError(f"{path}: i18n config must be a YAML mapping")

    default_raw = data.get("default")
    if not isinstance(default_raw, str) or not default_raw.strip():
        raise ValueError(f"{path}: 'default' must be a non-empty string")
    if not _LANG_PATTERN.fullmatch(default_raw.strip()):
        raise ValueError(
            f"{path}: 'default' must be a BCP 47 language code"
        )
    default_language = _normalize_language(default_raw.strip())

    raw_languages = data.get("languages")
    if not isinstance(raw_languages, (dict, list)):
        raise ValueError(
            f"{path}: 'languages' must be a mapping or list"
        )

    languages: dict[str, dict[str, str]] = {}
    if isinstance(raw_languages, list):
        for raw_code in raw_languages:
            if not isinstance(raw_code, str):
                raise ValueError(
                    f"{path}: each language code must be a string"
                )
            code = raw_code.strip()
            if not _LANG_PATTERN.fullmatch(code):
                raise ValueError(
                    f"{path}: invalid language code {raw_code!r}"
                )
            normalized = _normalize_language(code)
            if normalized in languages:
                raise ValueError(
                    f"{path}: duplicate language code {normalized!r}"
                )
            languages[normalized] = {}
    else:
        for raw_code, raw_strings in raw_languages.items():
            if not isinstance(raw_code, str):
                raise ValueError(
                    f"{path}: each language code must be a string"
                )
            code = raw_code.strip()
            if not _LANG_PATTERN.fullmatch(code):
                raise ValueError(
                    f"{path}: invalid language code {raw_code!r}"
                )
            normalized = _normalize_language(code)
            if normalized in languages:
                raise ValueError(
                    f"{path}: duplicate language code {normalized!r}"
                )

            if raw_strings is None:
                strings: dict[str, str] = {}
            elif isinstance(raw_strings, dict):
                strings = {}
                for key, value in raw_strings.items():
                    if not isinstance(key, str) or not isinstance(value, str):
                        raise ValueError(
                            f"{path}: UI strings for {normalized!r} must "
                            "map strings to strings"
                        )
                    strings[key] = value
            else:
                raise ValueError(
                    f"{path}: UI strings for {normalized!r} must be a mapping"
                )
            languages[normalized] = strings

    if not languages:
        raise ValueError(f"{path}: 'languages' must not be empty")

    if default_language not in languages:
        raise ValueError(
            f"{path}: default language {default_language!r} is not listed "
            "under 'languages'"
        )

    return I18nConfig(
        default_language=default_language,
        languages=languages,
    )


def find_i18n_config(source_root: Path) -> Optional[Path]:
    candidates = [
        source_root.parent / "config" / "i18n.yaml",
        source_root / "config" / "i18n.yaml",
        Path.cwd() / "config" / "i18n.yaml",
    ]
    seen: set[Path] = set()
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        if resolved.is_file():
            return resolved
    return None
