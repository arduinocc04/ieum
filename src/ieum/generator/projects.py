from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import yaml


_ALLOWED_FIELDS = frozenset({"status", "tags", "description"})
_STATUS_VALUES = frozenset({"active", "complete", "thinking"})


def _normalize_tags(
    raw_tags: Any,
    *,
    path: Path,
    field_name: str,
) -> tuple[str, ...]:
    if not isinstance(raw_tags, list):
        raise ValueError(
            f"{path}: '{field_name}' must be a list of strings"
        )
    tags: list[str] = []
    seen: set[str] = set()
    for index, raw_tag in enumerate(raw_tags):
        if not isinstance(raw_tag, str):
            raise ValueError(
                f"{path}: '{field_name}[{index}]' must be a string"
            )
        tag = raw_tag.strip()
        if tag and tag not in seen:
            seen.add(tag)
            tags.append(tag)
    return tuple(tags)


@dataclass(frozen=True)
class ProjectConfig:
    path: Path
    status: str = ""
    shared_tags: tuple[str, ...] = ()
    tags_by_language: dict[str, tuple[str, ...]] = field(
        default_factory=dict
    )
    localized_tags: bool = False
    shared_description: str = ""
    descriptions: dict[str, str] = field(default_factory=dict)
    localized_description: bool = False
    warnings: tuple[str, ...] = ()

    def tags_for(self, language: str) -> list[str]:
        if self.localized_tags:
            return list(self.tags_by_language.get(language, ()))
        return list(self.shared_tags)

    def description_for(
        self,
        language: str,
        default_language: str,
    ) -> str:
        if not self.localized_description:
            return self.shared_description
        if language in self.descriptions:
            return self.descriptions[language]
        if default_language in self.descriptions:
            return self.descriptions[default_language]
        return ""


def load_project_config(path: Path) -> ProjectConfig:
    try:
        raw = path.read_text(encoding="utf-8")
        data: Any = yaml.safe_load(raw)
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise ValueError(
            f"{path}: could not load project config: {exc}"
        ) from exc

    if data is None and not raw.strip():
        data = {}
    if not isinstance(data, dict):
        raise ValueError(
            f"{path}: project config must be a YAML mapping"
        )

    warnings = tuple(
        f"{path}: unknown project config field '{key}'"
        for key in data
        if key not in _ALLOWED_FIELDS
    )

    raw_status = data.get("status", "")
    if not isinstance(raw_status, str):
        raise ValueError(f"{path}: 'status' must be a string")
    status = raw_status.strip()
    if status and status not in _STATUS_VALUES:
        raise ValueError(
            f"{path}: 'status' must be one of "
            f"{', '.join(sorted(_STATUS_VALUES))}"
        )

    shared_tags: tuple[str, ...] = ()
    tags_by_language: dict[str, tuple[str, ...]] = {}
    localized_tags = False
    if "tags" in data:
        raw_tags = data["tags"]
        if isinstance(raw_tags, dict):
            localized_tags = True
            for language, language_tags in raw_tags.items():
                if not isinstance(language, str) or not language.strip():
                    raise ValueError(
                        f"{path}: tag language names must be non-empty "
                        "strings"
                    )
                tags_by_language[language] = _normalize_tags(
                    language_tags,
                    path=path,
                    field_name=f"tags.{language}",
                )
        else:
            shared_tags = _normalize_tags(
                raw_tags,
                path=path,
                field_name="tags",
            )

    shared_description = ""
    descriptions: dict[str, str] = {}
    localized_description = False
    if "description" in data:
        raw_description = data["description"]
        if isinstance(raw_description, str):
            shared_description = raw_description
        elif isinstance(raw_description, dict):
            localized_description = True
            for language, description in raw_description.items():
                if not isinstance(language, str) or not language.strip():
                    raise ValueError(
                        f"{path}: description language names must be "
                        "non-empty strings"
                    )
                if not isinstance(description, str):
                    raise ValueError(
                        f"{path}: 'description.{language}' must be a string"
                    )
                descriptions[language] = description
        else:
            raise ValueError(
                f"{path}: 'description' must be a string or a "
                "language mapping"
            )

    return ProjectConfig(
        path=path,
        status=status,
        shared_tags=shared_tags,
        tags_by_language=tags_by_language,
        localized_tags=localized_tags,
        shared_description=shared_description,
        descriptions=descriptions,
        localized_description=localized_description,
        warnings=warnings,
    )


class ProjectConfigLoader:
    def __init__(self, source_root: Path) -> None:
        self.source_root = source_root
        self._cache: dict[str, Optional[ProjectConfig]] = {}
        self.warnings: list[str] = []

    def get(self, logical_id: str) -> Optional[ProjectConfig]:
        if logical_id in self._cache:
            return self._cache[logical_id]

        path = self.source_root / Path(logical_id) / "config.yaml"
        if not path.is_file():
            self._cache[logical_id] = None
            return None

        config = load_project_config(path)
        self._cache[logical_id] = config
        self.warnings.extend(config.warnings)
        return config
