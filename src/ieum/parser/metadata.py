import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Optional, Union

import yaml


_ALLOWED_FIELDS = frozenset(
    {"description", "tags", "lang", "writing_mode"}
)
_DEFAULT_WRITING_MODE = "horizontal-lr"
_ALLOWED_WRITING_MODES = frozenset(
    {_DEFAULT_WRITING_MODE, "vertical-rl"}
)
_LANG_PATTERN = re.compile(r"^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*$")
_TEX_METADATA_START = "% ieum:metadata"
_TEX_METADATA_END = "% ieum:end"


@dataclass
class PostMetadata:
    lang: str = ""
    description: str = ""
    tags: list[str] = field(default_factory=list)
    writing_mode: str = _DEFAULT_WRITING_MODE


@dataclass
class MetadataReadResult:
    metadata: PostMetadata
    body: str
    source_format: Literal["markdown", "latex"]
    warnings: list[str] = field(default_factory=list)


class MetadataError(ValueError):
    """Raised when source metadata is invalid."""


def _strip_line_ending(line: str) -> str:
    if line.endswith("\r\n"):
        return line[:-2]
    if line.endswith("\n") or line.endswith("\r"):
        return line[:-1]
    return line


def _field_error(source_path: str, field_name: str, message: str) -> MetadataError:
    return MetadataError(
        f"{source_path}: metadata field '{field_name}' {message}"
    )


def _parse_and_validate_yaml(
    raw_yaml: str,
    source_path: str,
    require_lang: bool = False,
) -> tuple[PostMetadata, list[str]]:
    try:
        data = yaml.safe_load(raw_yaml)
    except yaml.YAMLError as exc:
        raise MetadataError(
            f"{source_path}: invalid metadata YAML: {exc}"
        ) from exc

    if data is None and not raw_yaml.strip():
        data = {}
    if not isinstance(data, dict):
        raise MetadataError(
            f"{source_path}: metadata must be a YAML mapping, "
            f"got {type(data).__name__}"
        )

    warnings = [
        f"{source_path}: unknown metadata field '{key}'"
        for key in data
        if key not in _ALLOWED_FIELDS
    ]

    normalized_lang = ""
    if "lang" not in data:
        if require_lang:
            raise _field_error(source_path, "lang", "is required")
    else:
        lang: Any = data["lang"]
        if not isinstance(lang, str):
            raise _field_error(source_path, "lang", "must be a string")
        if not lang.strip():
            raise _field_error(source_path, "lang", "must not be empty")
        if not _LANG_PATTERN.fullmatch(lang):
            raise _field_error(
                source_path,
                "lang",
                f"must be a BCP 47 language tag (got {lang!r})",
            )
        primary, separator, remainder = lang.partition("-")
        normalized_lang = primary.lower() + separator + remainder

    description: Any = data.get("description", "")
    if not isinstance(description, str):
        raise _field_error(source_path, "description", "must be a string")

    raw_tags: Any = data.get("tags", [])
    if not isinstance(raw_tags, list):
        raise _field_error(source_path, "tags", "must be a list of strings")

    tags: list[str] = []
    seen_tags: set[str] = set()
    for index, raw_tag in enumerate(raw_tags):
        if not isinstance(raw_tag, str):
            raise _field_error(
                source_path, f"tags[{index}]", "must be a string"
            )
        tag = raw_tag.strip()
        if tag and tag not in seen_tags:
            seen_tags.add(tag)
            tags.append(tag)

    writing_mode: Any = data.get("writing_mode", _DEFAULT_WRITING_MODE)
    if not isinstance(writing_mode, str):
        raise _field_error(
            source_path, "writing_mode", "must be a string"
        )
    if writing_mode not in _ALLOWED_WRITING_MODES:
        raise _field_error(
            source_path,
            "writing_mode",
            "must be one of "
            + ", ".join(
                repr(mode) for mode in sorted(_ALLOWED_WRITING_MODES)
            )
            + f" (got {writing_mode!r})",
        )

    return (
        PostMetadata(
            lang=normalized_lang,
            description=description,
            tags=tags,
            writing_mode=writing_mode,
        ),
        warnings,
    )


class MetadataReader:
    @staticmethod
    def read_file(
        filename: Union[str, Path],
        *,
        require_lang: bool = False,
    ) -> MetadataReadResult:
        path = Path(filename)
        source_path = str(path)

        try:
            source = path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise MetadataError(
                f"{source_path}: file is not valid UTF-8: {exc}"
            ) from exc

        suffix = path.suffix.lower()
        if suffix == ".md":
            return MetadataReader.parse_markdown(
                source,
                source_path,
                require_lang=require_lang,
            )
        if suffix == ".tex":
            return MetadataReader.parse_latex(
                source,
                source_path,
                require_lang=require_lang,
            )

        raise MetadataError(
            f"{source_path}: unsupported source format "
            f"'{path.suffix or '<none>'}' (expected .md or .tex)"
        )

    @staticmethod
    def parse_markdown(
        source: str,
        source_path: Union[str, Path] = "<markdown>",
        *,
        require_lang: bool = False,
    ) -> MetadataReadResult:
        path_label = str(source_path)
        lines = source.splitlines(keepends=True)

        if not lines or _strip_line_ending(lines[0]) != "---":
            if require_lang:
                raise _field_error(path_label, "lang", "is required")
            return MetadataReadResult(
                metadata=PostMetadata(),
                body=source,
                source_format="markdown",
                warnings=[],
            )

        end_index: Optional[int] = None
        for index in range(1, len(lines)):
            if _strip_line_ending(lines[index]) == "---":
                end_index = index
                break

        if end_index is None:
            raise MetadataError(
                f"{path_label}: unclosed Markdown metadata front matter"
            )

        yaml_text = "".join(lines[1:end_index])
        body = "".join(lines[end_index + 1 :])
        metadata, warnings = _parse_and_validate_yaml(
            yaml_text,
            path_label,
            require_lang=require_lang,
        )

        return MetadataReadResult(
            metadata=metadata,
            body=body,
            source_format="markdown",
            warnings=warnings,
        )

    @staticmethod
    def parse_latex(
        source: str,
        source_path: Union[str, Path] = "<latex>",
        *,
        require_lang: bool = False,
    ) -> MetadataReadResult:
        path_label = str(source_path)
        lines = source.splitlines(keepends=True)

        documentclass_index = len(lines)
        for index, line in enumerate(lines):
            if _strip_line_ending(line).lstrip().startswith("\\documentclass"):
                documentclass_index = index
                break

        start_index: Optional[int] = None
        end_index: Optional[int] = None

        for index, line in enumerate(lines[:documentclass_index]):
            marker = _strip_line_ending(line).strip()
            if marker == _TEX_METADATA_START:
                if start_index is not None:
                    raise MetadataError(
                        f"{path_label}:{index + 1}: "
                        "multiple LaTeX metadata blocks"
                    )
                start_index = index
            elif marker == _TEX_METADATA_END:
                if start_index is None:
                    raise MetadataError(
                        f"{path_label}:{index + 1}: "
                        "unexpected LaTeX metadata end marker"
                    )
                if end_index is not None:
                    raise MetadataError(
                        f"{path_label}:{index + 1}: "
                        "multiple LaTeX metadata blocks"
                    )
                end_index = index

        if start_index is None:
            for index in range(documentclass_index, len(lines)):
                marker = _strip_line_ending(lines[index]).strip()
                if marker in (_TEX_METADATA_START, _TEX_METADATA_END):
                    raise MetadataError(
                        f"{path_label}:{index + 1}: LaTeX metadata block "
                        "must appear before \\documentclass"
                    )
            if require_lang:
                raise _field_error(path_label, "lang", "is required")
            return MetadataReadResult(
                metadata=PostMetadata(),
                body=source,
                source_format="latex",
                warnings=[],
            )

        if end_index is None:
            raise MetadataError(
                f"{path_label}:{start_index + 1}: unclosed LaTeX metadata "
                f"block (expected '{_TEX_METADATA_END}')"
            )

        yaml_lines: list[str] = []
        for index in range(start_index + 1, end_index):
            content = _strip_line_ending(lines[index])
            comment = content.lstrip()
            if not comment.startswith("%"):
                raise MetadataError(
                    f"{path_label}:{index + 1}: lines inside LaTeX metadata "
                    "block must be '%' comments"
                )
            yaml_line = comment[1:]
            if yaml_line.startswith(" "):
                yaml_line = yaml_line[1:]
            yaml_lines.append(yaml_line + "\n")

        metadata, warnings = _parse_and_validate_yaml(
            "".join(yaml_lines),
            path_label,
            require_lang=require_lang,
        )
        body = "".join(lines[:start_index] + lines[end_index + 1 :])

        return MetadataReadResult(
            metadata=metadata,
            body=body,
            source_format="latex",
            warnings=warnings,
        )
