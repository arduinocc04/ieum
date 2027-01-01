from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import yaml


_SECTION_TYPES = frozenset({"article", "project", "page"})


@dataclass(frozen=True)
class StructureConfig:
    default_type: str = "page"
    sections: dict[str, str] = field(default_factory=dict)

    def section_type(self, section: Optional[str]) -> str:
        if section is None:
            return self.default_type
        return self.sections.get(section, self.default_type)


def load_structure_config(path: Path) -> StructureConfig:
    try:
        raw = path.read_text(encoding="utf-8")
        data: Any = yaml.safe_load(raw)
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise ValueError(
            f"{path}: could not load structure config: {exc}"
        ) from exc

    if not isinstance(data, dict):
        raise ValueError(f"{path}: structure config must be a YAML mapping")

    default_type = data.get("default_type", "page")
    if not isinstance(default_type, str) or default_type not in _SECTION_TYPES:
        raise ValueError(
            f"{path}: 'default_type' must be one of "
            f"{', '.join(sorted(_SECTION_TYPES))}"
        )

    if "sections" not in data:
        raise ValueError(f"{path}: 'sections' is required")
    raw_sections = data["sections"]
    if not isinstance(raw_sections, dict):
        raise ValueError(f"{path}: 'sections' must be a mapping")

    sections: dict[str, str] = {}
    for name, raw_section in raw_sections.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError(
                f"{path}: section names must be non-empty strings"
            )
        if not isinstance(raw_section, dict):
            raise ValueError(
                f"{path}: section {name!r} must be a mapping"
            )
        section_type = raw_section.get("type")
        if section_type is None:
            raise ValueError(f"{path}: section {name!r} is missing 'type'")
        if (
            not isinstance(section_type, str)
            or section_type not in _SECTION_TYPES
        ):
            raise ValueError(
                f"{path}: section {name!r} has unknown type "
                f"{section_type!r}"
            )
        sections[name] = section_type

    return StructureConfig(
        default_type=default_type,
        sections=sections,
    )


def find_structure_config(
    source_root: Path,
    config_path: Optional[Path] = None,
) -> Optional[Path]:
    candidates: list[Path] = []
    if config_path is not None:
        candidates.append(config_path.parent / "structure.yaml")
    candidates.extend(
        [
            source_root.parent / "config" / "structure.yaml",
            source_root / "config" / "structure.yaml",
            Path.cwd() / "config" / "structure.yaml",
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
