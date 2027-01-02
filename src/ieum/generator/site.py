from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, Optional, Sequence, Union
from urllib.parse import quote

from markupsafe import Markup

from ieum.converter.latex import polish_tex
from ieum.generator.covers import CoverCandidate, minimum_cover
from ieum.generator.dates import GitDateResolver
from ieum.generator.aliases import (
    AliasConfig,
    find_alias_config,
    load_alias_config,
)
from ieum.generator.references import (
    Reference,
    StoredReference,
    StoredUrl,
    TokenStore,
    collect_markdown_references,
    create_markdown_parser,
    parse_markdown_with_references,
    relative_page_url,
    render_markdown_tokens,
    resolve_raw_url,
    tokenize_relative_urls,
)
from ieum.generator.sections import SectionIndex, build_section_index
from ieum.generator.templates import (
    TemplateManager,
    TemplateRenderError,
    find_template_dir,
)
from ieum.generator.i18n import (
    I18nConfig,
    find_i18n_config,
    load_i18n_config,
)
from ieum.generator.inlinks import compress_inlink_graph, reachable_nodes
from ieum.generator.punctuation import normalize_vertical_korean_punctuation
from ieum.generator.projects import ProjectConfigLoader
from ieum.generator.structure import (
    StructureConfig,
    find_structure_config,
    load_structure_config,
)
from ieum.generator.vertical import apply_vertical_typography
from ieum.parser import MetadataError, MetadataReader, PostMetadata


IMAGE_SUFFIXES = frozenset(
    {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".bmp"}
)
_HTML_BODY_PATTERN = re.compile(
    r"<body\b[^>]*>(.*?)</body\s*>", re.IGNORECASE | re.DOTALL
)


class GeneratorError(RuntimeError):
    """Raised when the static site cannot be generated."""


@dataclass(frozen=True)
class GeneratedPost:
    source_path: Path
    output_path: Path
    metadata: PostMetadata
    title: str
    source_format: Literal["markdown", "latex", "html", "generated"]
    language: str = ""
    logical_id: str = ""


@dataclass
class GenerationResult:
    posts: list[GeneratedPost] = field(default_factory=list)
    images: list[Path] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    virtual_pages: list[Path] = field(default_factory=list)
    redirect_pages: list[Path] = field(default_factory=list)


@dataclass(frozen=True)
class _DiscoveredPost:
    source_dir: Path
    output_dir: Path
    source_path: Path
    source_format: Literal["markdown", "latex", "html"]
    language: Optional[str] = None
    logical_id: str = ""
    is_homepage: bool = False
    homepage_section: Optional[str] = None
    assets_dir: Optional[Path] = None


@dataclass
class _Page:
    page_id: str
    source_dir: Path
    output_dir: Path
    source_path: Path
    source_format: Literal["markdown", "latex", "html", "generated"]
    metadata: PostMetadata
    title: str = ""
    title_html: str = ""
    language: str = ""
    logical_id: str = ""
    is_homepage: bool = False
    homepage_section: Optional[str] = None
    generated_homepage: bool = False
    assets_dir: Optional[Path] = None
    markdown_body: str = ""
    raw_html: Optional[str] = None
    published_at: Optional[float] = None
    updated_at: Optional[float] = None
    tokens: Optional[list[Any]] = None
    references: list[Reference] = field(default_factory=list)
    content_html: str = ""
    section_index: Optional[SectionIndex] = None


@dataclass(frozen=True)
class _ResolvedReference:
    concrete_id: str
    logical_id: str
    language: str
    display_label: str = ""


@dataclass(frozen=True)
class _HomeLink:
    target_id: str
    title: str
    href: str
    published_at: Optional[float] = None
    language: str = ""
    requested_language: str = ""
    is_language_fallback: bool = False
    available_languages: tuple[str, ...] = ()
    fallback_label: str = ""


@dataclass
class _SectionHomeData:
    section: str
    language: str
    homepage: _Page
    section_type: str = ""
    recent: list[_HomeLink] = field(default_factory=list)
    cover: list[_HomeLink] = field(default_factory=list)
    cover_ids: set[str] = field(default_factory=set)
    project_groups: list[dict[str, Any]] = field(default_factory=list)
    all_project_tags: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _ordered_available_languages(
    languages: set[str],
    i18n: Optional[I18nConfig],
) -> tuple[str, ...]:
    if i18n is None:
        return tuple(sorted(languages))
    ordered = [
        language
        for language in i18n.language_codes
        if language in languages
    ]
    ordered.extend(sorted(languages - set(ordered)))
    return tuple(ordered)


def _select_real_variant(
    variants: dict[str, _Page],
    requested_language: str,
    i18n: Optional[I18nConfig],
) -> _Page:
    if i18n is not None:
        candidates = [
            requested_language,
            i18n.default_language,
            *i18n.language_codes,
        ]
        for language in candidates:
            if language in variants:
                return variants[language]
    return sorted(
        variants.values(),
        key=lambda page: (page.language, page.page_id),
    )[0]


def _select_virtual_variant(
    variants: dict[str, str],
    requested_language: str,
    i18n: Optional[I18nConfig],
) -> tuple[str, str]:
    if i18n is not None:
        for language in (
            requested_language,
            i18n.default_language,
            *i18n.language_codes,
        ):
            if language in variants:
                return variants[language], language
    language = _ordered_available_languages(set(variants), i18n)[0]
    return variants[language], language


def _language_fallback_text(
    i18n: Optional[I18nConfig],
    requested_language: str,
    actual_language: str,
) -> str:
    if i18n is not None:
        template = i18n.ui_string(
            requested_language,
            "language_fallback",
            "Not available in {requested}; showing {language}",
        )
    else:
        template = "Not available in {requested}; showing {language}"
    return template.replace(
        "{requested}", requested_language
    ).replace("{language}", actual_language)


def _inlink_language_text(
    i18n: Optional[I18nConfig],
    page_language: str,
    source_language: str,
) -> str:
    if i18n is not None:
        template = i18n.ui_string(
            page_language,
            "inlink_language",
            "Source language: {language}",
        )
    else:
        template = "Source language: {language}"
    return template.replace("{language}", source_language)


def _page_id_from_output_dir(output_dir: Path) -> str:
    value = output_dir.as_posix()
    return "" if value == "." else value


def _top_level_section(
    discovered: _DiscoveredPost,
    i18n: Optional[I18nConfig],
) -> Optional[str]:
    if discovered.is_homepage:
        return None
    if discovered.source_dir == Path("."):
        return None
    if i18n is not None:
        if not discovered.logical_id:
            return None
        return discovered.logical_id.split("/", 1)[0]
    return discovered.source_dir.parts[0]


def _fallback_page_title(
    discovered: _DiscoveredPost,
    logical_id: str,
    i18n: Optional[I18nConfig],
) -> str:
    if discovered.is_homepage:
        return discovered.homepage_section or "home"
    if discovered.source_format == "markdown":
        stem = discovered.source_path.stem
        if i18n is None or stem not in i18n.languages:
            return stem
    if logical_id:
        return logical_id.rsplit("/", 1)[-1]
    if (
        discovered.source_format == "latex"
        and discovered.source_path.name == "main.tex"
    ):
        return discovered.source_path.parent.name or "main"
    return discovered.source_path.stem


def _extract_html_title(source: str, fallback: str) -> str:
    match = re.search(
        r"<title(?:\s[^>]*)?>(.*?)</title>",
        source,
        re.IGNORECASE | re.DOTALL,
    )
    if match is None:
        return fallback
    title = html.unescape(re.sub(r"\s+", " ", match.group(1))).strip()
    return title or fallback


def _read_unparsed_page_source(source_path: Path) -> str:
    try:
        return source_path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise MetadataError(
            f"{source_path}: file is not valid UTF-8: {exc}"
        ) from exc


def _markdown_inline_plain_text(token: Any) -> str:
    parts: list[str] = []
    for child in token.children or []:
        child_type = child.type
        if child_type in {
            "text",
            "code_inline",
            "math_inline",
            "math_block",
        }:
            parts.append(child.content)
        elif child_type in {"softbreak", "hardbreak"}:
            parts.append(" ")
        elif child_type == "html_inline":
            parts.append(
                html.unescape(re.sub(r"<[^>]*>", "", child.content))
            )
        elif child_type == "image":
            parts.append(child.content or "")
        elif child_type == "youtube_embed":
            parts.append(child.content or "")
        elif child_type == "ruby":
            parts.append(str(child.meta.get("base", "")))
        elif child_type in {"wiki_link", "wiki_embed"}:
            reference = child.meta.get("reference")
            if reference is not None:
                parts.append(reference.label or reference.target)
    text = "".join(parts)
    text = re.sub(r"\s*\{#[^}]+\}\s*$", "", text)
    return " ".join(text.split())


def _markdown_inline_title_html(token: Any) -> str:
    parts: list[str] = []
    for child in token.children or []:
        child_type = child.type
        if child_type in {
            "text",
            "code_inline",
            "math_inline",
            "math_block",
        }:
            parts.append(html.escape(child.content))
        elif child_type in {"softbreak", "hardbreak"}:
            parts.append(" ")
        elif child_type == "html_inline":
            parts.append(child.content)
        elif child_type == "image":
            parts.append(html.escape(child.content or ""))
        elif child_type == "youtube_embed":
            parts.append(html.escape(child.content or ""))
        elif child_type == "ruby":
            base = html.escape(str(child.meta.get("base", "")))
            reading = html.escape(
                str(child.meta.get("reading", ""))
            )
            parts.append(f"<ruby>{base}<rt>{reading}</rt></ruby>")
        elif child_type in {"wiki_link", "wiki_embed"}:
            reference = child.meta.get("reference")
            if reference is None:
                label = child.content or ""
            else:
                label = reference.label or reference.target
            parts.append(html.escape(label))
    title_html = "".join(parts)
    return re.sub(r"\s*\{#[^}]+\}\s*$", "", title_html)


def _extract_markdown_title(
    tokens: list[Any],
    source_path: Path,
    *,
    required: bool = True,
) -> Optional[tuple[str, str]]:
    for index, token in enumerate(tokens):
        if token.type != "heading_open" or token.tag != "h1":
            continue
        inline_index = index + 1
        if (
            inline_index >= len(tokens)
            or tokens[inline_index].type != "inline"
        ):
            raise MetadataError(
                f"{source_path}: invalid Markdown title heading"
            )
        title = _markdown_inline_plain_text(tokens[inline_index])
        title_html = _markdown_inline_title_html(tokens[inline_index])
        if not title:
            raise MetadataError(
                f"{source_path}: Markdown title heading must not be empty"
            )
        close_index = inline_index + 1
        while (
            close_index < len(tokens)
            and tokens[close_index].type != "heading_close"
        ):
            close_index += 1
        if close_index < len(tokens):
            del tokens[index : close_index + 1]
        return title, title_html

    if required:
        raise MetadataError(
            f"{source_path}: missing title: expected a level-1 "
            "Markdown heading ('# ...')"
        )
    return None


def _strip_latex_comments(source: str) -> str:
    lines: list[str] = []
    for line in source.splitlines(keepends=True):
        cut = len(line)
        for index, character in enumerate(line):
            if character != "%":
                continue
            backslashes = 0
            cursor = index - 1
            while cursor >= 0 and line[cursor] == "\\":
                backslashes += 1
                cursor -= 1
            if backslashes % 2 == 0:
                cut = index
                break
        suffix = ""
        if line.endswith("\r\n"):
            suffix = "\r\n"
        elif line.endswith("\n"):
            suffix = "\n"
        elif line.endswith("\r"):
            suffix = "\r"
        lines.append(line[:cut] + suffix)
    return "".join(lines)


def _read_braced_group(
    source: str,
    open_brace_index: int,
) -> Optional[tuple[str, int]]:
    if (
        open_brace_index >= len(source)
        or source[open_brace_index] != "{"
    ):
        return None
    depth = 0
    index = open_brace_index
    while index < len(source):
        character = source[index]
        if character == "\\":
            index += 2
            continue
        if character == "{":
            depth += 1
        elif character == "}":
            depth -= 1
            if depth == 0:
                return (
                    source[open_brace_index + 1 : index],
                    index + 1,
                )
        index += 1
    return None


def _latex_title_to_plain_text(value: str) -> str:
    command_replacements = {
        "LaTeX": "LaTeX",
        "LaTeXe": "LaTeX2e",
        "LuaLaTeX": "LuaLaTeX",
        "TeX": "TeX",
        "XeLaTeX": "XeLaTeX",
    }
    value = value.replace("\\\\", " ")
    value = re.sub(
        r"\\([&%$#_{}])",
        lambda match: match.group(1),
        value,
    )

    def replace_command(match: re.Match[str]) -> str:
        name = match.group(1)
        if name in command_replacements:
            return command_replacements[name]
        if name in {"quad", "qquad"}:
            return " "
        return ""

    value = re.sub(r"\\([A-Za-z@]+)\*?", replace_command, value)
    value = re.sub(r"\\[^A-Za-z\s]", " ", value)
    value = (
        value.replace("{", "")
        .replace("}", "")
        .replace("~", " ")
    )
    return " ".join(value.split())


def _extract_latex_title(
    source: str,
    source_path: Path,
    *,
    required: bool = True,
) -> Optional[str]:
    cleaned = _strip_latex_comments(source)
    match = re.search(
        r"\\title(?![A-Za-z@])\s*(?:\[[^\]]*\]\s*)?\{",
        cleaned,
    )
    if match is None:
        if required:
            raise MetadataError(
                f"{source_path}: missing LaTeX title: "
                "expected \\title{...}"
            )
        return None
    group = _read_braced_group(cleaned, match.end() - 1)
    if group is None:
        raise MetadataError(
            f"{source_path}: unclosed LaTeX \\title{...}"
        )
    title = _latex_title_to_plain_text(group[0])
    if not title:
        raise MetadataError(
            f"{source_path}: LaTeX \\title{...} must not be empty"
        )
    return title


def _remove_latex_maketitle(source: str) -> str:
    pattern = re.compile(
        r"(?<!\\)\\maketitle(?![A-Za-z@])\s*(?:\{\})?"
    )
    lines: list[str] = []
    for line in source.splitlines(keepends=True):
        cleaned = pattern.sub("", line)
        if line.strip() and not cleaned.strip():
            if line.endswith("\r\n"):
                cleaned = "\r\n"
            elif line.endswith("\n"):
                cleaned = "\n"
            else:
                cleaned = ""
        lines.append(cleaned)
    return "".join(lines)


def _is_excluded(path: Path, excluded_dirs: tuple[Path, ...]) -> bool:
    return any(
        path == excluded or excluded in path.parents
        for excluded in excluded_dirs
    )


def _find_home_dir(
    source_root: Path,
    config_root: Optional[Path],
) -> Optional[Path]:
    candidates: list[Path] = []
    if config_root is not None:
        candidates.append(config_root / "home")
    candidates.extend(
        [
            source_root.parent / "config" / "home",
            source_root / "config" / "home",
            Path.cwd() / "config" / "home",
        ]
    )

    seen: set[Path] = set()
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        if resolved.is_dir():
            return resolved
    return None


def _homepage_file_format(path: Path) -> Literal["markdown", "html"]:
    return "html" if path.suffix.lower() == ".html" else "markdown"


def _discover_home_pages(
    home_dir: Path,
    i18n: Optional[I18nConfig],
    *,
    logical_id: str = "",
    section: Optional[str] = None,
) -> list[_DiscoveredPost]:
    def relative_assets_dir(path: Path) -> Optional[Path]:
        if path.parent == home_dir:
            return None
        return path.parent.resolve()

    def make_post(
        source_path: Path,
        language: Optional[str],
        assets_dir: Optional[Path],
    ) -> _DiscoveredPost:
        if section is None:
            output_dir = (
                Path(language) if language is not None else Path(".")
            )
            source_dir = Path(".")
        elif language is not None:
            output_dir = Path(language) / Path(section)
            source_dir = Path(section)
        else:
            output_dir = Path(section)
            source_dir = Path(section)
        return _DiscoveredPost(
            source_dir=source_dir,
            output_dir=output_dir,
            source_path=source_path,
            source_format=_homepage_file_format(source_path),
            language=language,
            logical_id=logical_id,
            is_homepage=True,
            homepage_section=section,
            assets_dir=assets_dir,
        )

    if i18n is None:
        if section is not None:
            candidates = [
                path
                for path in (
                    home_dir / "index.md",
                    home_dir / "index.html",
                )
                if path.is_file()
            ]
        else:
            candidates = sorted(
                path
                for path in home_dir.iterdir()
                if path.is_file()
                and path.suffix.lower() in {".md", ".html"}
            )
        if len(candidates) > 1:
            names = ", ".join(path.name for path in candidates)
            raise GeneratorError(
                f"{home_dir}: multiple homepage files ({names}); use one"
            )
        if not candidates:
            return []
        source_path = candidates[0]
        return [
            make_post(
                source_path,
                None,
                relative_assets_dir(source_path),
            )
        ]

    languages = set(i18n.languages)
    posts: list[_DiscoveredPost] = []

    for entry in sorted(home_dir.iterdir(), key=lambda path: path.name):
        if (
            entry.is_file()
            and entry.suffix.lower() in {".md", ".html"}
            and entry.stem not in languages
        ):
            raise GeneratorError(
                f"{entry}: homepage language {entry.stem!r} is not listed "
                "in the i18n config"
            )
        if entry.is_dir() and entry.name not in languages:
            nested = [
                path
                for path in entry.iterdir()
                if path.is_file()
                and path.suffix.lower() in {".md", ".html"}
            ]
            if nested:
                raise GeneratorError(
                    f"{entry}: homepage language {entry.name!r} is not "
                    "listed in the i18n config"
                )

    for language in i18n.language_codes:
        candidates: list[Path] = []
        file_candidates = [
            home_dir / f"{language}.md",
            home_dir / f"{language}.html",
        ]
        candidates.extend(
            path for path in file_candidates if path.is_file()
        )

        language_dir = home_dir / language
        if language_dir.is_dir():
            candidates.extend(
                sorted(
                    path
                    for path in language_dir.iterdir()
                    if path.is_file()
                    and path.suffix.lower() in {".md", ".html"}
                )
            )

        if len(candidates) > 1:
            names = ", ".join(
                path.relative_to(home_dir).as_posix()
                for path in candidates
            )
            raise GeneratorError(
                f"{home_dir}: multiple homepage files for language "
                f"{language!r} ({names}); use one"
            )
        if not candidates:
            continue

        source_path = candidates[0]
        posts.append(
            make_post(
                source_path,
                language,
                relative_assets_dir(source_path),
            )
        )

    return posts


def _discover_legacy_posts(
    source_root: Path,
    excluded_dirs: tuple[Path, ...] = (),
) -> list[_DiscoveredPost]:
    posts: list[_DiscoveredPost] = []

    for dirpath, dirnames, filenames in os.walk(source_root):
        dirnames.sort()
        directory = Path(dirpath)
        source_dir = directory.relative_to(source_root)
        dirnames[:] = [
            name
            for name in dirnames
            if not _is_excluded(source_dir / name, excluded_dirs)
        ]

        tex_files = sorted(
            Path(name)
            for name in filenames
            if Path(name).suffix.lower() == ".tex"
        )
        if "main.tex" in filenames:
            main_tex_name = "main.tex"
            output_dir = source_dir
        elif len(tex_files) == 1:
            main_tex_name = tex_files[0].name
            output_dir = source_dir / tex_files[0].stem
        else:
            main_tex_name = None
            output_dir = source_dir

        if main_tex_name is not None:
            posts.append(
                _DiscoveredPost(
                    source_dir=source_dir,
                    output_dir=output_dir,
                    source_path=directory / main_tex_name,
                    source_format="latex",
                )
            )

        for name in sorted(filenames):
            path = directory / name
            suffix = path.suffix.lower()
            if suffix in {".md", ".html"}:
                posts.append(
                    _DiscoveredPost(
                        source_dir=source_dir,
                        output_dir=source_dir / path.stem,
                        source_path=path,
                        source_format=(
                            "html" if suffix == ".html" else "markdown"
                        ),
                    )
                )

    posts.sort(
        key=lambda post: (
            post.output_dir.as_posix(),
            post.source_path.as_posix(),
        )
    )

    outputs: dict[Path, Path] = {}
    for post in posts:
        if post.output_dir in outputs:
            raise GeneratorError(
                f"{outputs[post.output_dir]} and {post.source_path} both map "
                f"to output directory '{post.output_dir.as_posix()}' "
                "(index.html collision)"
            )
        outputs[post.output_dir] = post.source_path

    return posts


def _discover_i18n_posts(
    source_root: Path,
    i18n: I18nConfig,
    excluded_dirs: tuple[Path, ...] = (),
) -> list[_DiscoveredPost]:
    posts: list[_DiscoveredPost] = []
    languages = set(i18n.languages)

    def rel_text(rel_dir: Path) -> str:
        return "" if rel_dir == Path(".") else rel_dir.as_posix()

    def add_post(
        source_dir: Path,
        logical_id: str,
        language: Optional[str],
        source_path: Path,
        source_format: Literal["markdown", "latex", "html"],
    ) -> None:
        output_dir = (
            Path(language) / Path(logical_id)
            if language is not None and logical_id
            else Path(language) if language is not None else Path(logical_id)
        )
        posts.append(
            _DiscoveredPost(
                source_dir=source_dir,
                output_dir=output_dir,
                source_path=source_path,
                source_format=source_format,
                language=language,
                logical_id=logical_id,
            )
        )

    def visit(directory: Path, rel_dir: Path) -> None:
        if _is_excluded(rel_dir, excluded_dirs):
            return
        entries = sorted(directory.iterdir(), key=lambda path: path.name)
        subdirs = [path for path in entries if path.is_dir()]
        files = [path for path in entries if path.is_file()]

        for subdir in subdirs:
            if _is_excluded(rel_dir / subdir.name, excluded_dirs):
                continue
            if subdir.name not in languages:
                continue

            sub_files = sorted(
                (path for path in subdir.iterdir() if path.is_file()),
                key=lambda path: path.name,
            )
            md_files = [
                path
                for path in sub_files
                if path.suffix.lower() == ".md"
            ]
            tex_files = [
                path
                for path in sub_files
                if path.suffix.lower() == ".tex"
            ]
            main_tex = next(
                (path for path in tex_files if path.name == "main.tex"),
                None,
            )
            logical_id = rel_text(rel_dir)

            if len(md_files) > 1:
                names = ", ".join(path.name for path in md_files)
                raise GeneratorError(
                    f"{subdir}: language directory contains multiple "
                    f"Markdown files ({names}); use exactly one"
                )
            if md_files and main_tex is not None:
                raise GeneratorError(
                    f"{subdir}: language directory contains both Markdown "
                    "and main.tex; use only one"
                )

            if md_files:
                add_post(
                    source_dir=rel_dir / subdir.name,
                    logical_id=logical_id,
                    language=subdir.name,
                    source_path=md_files[0],
                    source_format="markdown",
                )
            elif main_tex is not None:
                add_post(
                    source_dir=rel_dir / subdir.name,
                    logical_id=logical_id,
                    language=subdir.name,
                    source_path=main_tex,
                    source_format="latex",
                )
            elif len(tex_files) == 1:
                add_post(
                    source_dir=rel_dir / subdir.name,
                    logical_id=logical_id,
                    language=subdir.name,
                    source_path=tex_files[0],
                    source_format="latex",
                )

        for subdir in subdirs:
            if _is_excluded(rel_dir / subdir.name, excluded_dirs):
                continue
            if subdir.name not in languages:
                visit(subdir, rel_dir / subdir.name)

        md_files = sorted(
            (
                path
                for path in files
                if path.suffix.lower() == ".md"
            ),
            key=lambda path: path.name,
        )
        for path in md_files:
            if path.stem in languages:
                add_post(
                    source_dir=rel_dir,
                    logical_id=rel_text(rel_dir),
                    language=path.stem,
                    source_path=path,
                    source_format="markdown",
                )
            else:
                add_post(
                    source_dir=rel_dir,
                    logical_id=rel_text(rel_dir / path.stem),
                    language=None,
                    source_path=path,
                    source_format="markdown",
                )

        html_files = sorted(
            (
                path
                for path in files
                if path.suffix.lower() == ".html"
            ),
            key=lambda path: path.name,
        )
        for path in html_files:
            if path.stem in languages:
                add_post(
                    source_dir=rel_dir,
                    logical_id=rel_text(rel_dir),
                    language=path.stem,
                    source_path=path,
                    source_format="html",
                )
            else:
                add_post(
                    source_dir=rel_dir,
                    logical_id=rel_text(rel_dir / path.stem),
                    language=None,
                    source_path=path,
                    source_format="html",
                )

        tex_files = sorted(
            (
                path
                for path in files
                if path.suffix.lower() == ".tex"
            ),
            key=lambda path: path.name,
        )
        main_tex = next(
            (path for path in tex_files if path.name == "main.tex"),
            None,
        )
        if main_tex is not None:
            add_post(
                source_dir=rel_dir,
                logical_id=rel_text(rel_dir),
                language=None,
                source_path=main_tex,
                source_format="latex",
            )
        else:
            language_tex_files = [
                path for path in tex_files if path.stem in languages
            ]
            if language_tex_files:
                for path in language_tex_files:
                    add_post(
                        source_dir=rel_dir,
                        logical_id=rel_text(rel_dir),
                        language=path.stem,
                        source_path=path,
                        source_format="latex",
                    )
            elif len(tex_files) == 1:
                path = tex_files[0]
                add_post(
                    source_dir=rel_dir,
                    logical_id=rel_text(rel_dir / path.stem),
                    language=None,
                    source_path=path,
                    source_format="latex",
                )

    visit(source_root, Path("."))
    return posts


def _find_source_images(
    source_root: Path,
    excluded_dirs: tuple[Path, ...] = (),
) -> list[Path]:
    images: list[Path] = []

    for dirpath, dirnames, filenames in os.walk(source_root):
        dirnames.sort()
        directory = Path(dirpath)
        relative_dir = directory.relative_to(source_root)
        dirnames[:] = [
            name
            for name in dirnames
            if not _is_excluded(relative_dir / name, excluded_dirs)
        ]
        for name in sorted(filenames):
            path = directory / name
            if path.suffix.lower() in IMAGE_SUFFIXES:
                images.append(path)

    return images


def _find_direct_tex_files(directory: Path) -> list[Path]:
    return sorted(
        (
            path
            for path in directory.iterdir()
            if path.is_file() and path.suffix.lower() == ".tex"
        ),
        key=lambda path: path.name,
    )


def _render_page(
    title: str,
    metadata: PostMetadata,
    body_html: str,
    inlinks_html: str = "",
    title_html: Optional[str] = None,
) -> str:
    escaped_title = html.escape(title)
    rendered_title_html = (
        title_html if title_html else escaped_title
    )
    escaped_lang = html.escape(metadata.lang, quote=True)

    description_meta = ""
    if metadata.description:
        escaped_description = html.escape(metadata.description, quote=True)
        description_meta = (
            f'\n<meta name="description" content="{escaped_description}">'
        )

    content_parts = []
    body = body_html.strip()
    if body:
        content_parts.append(body)
    inlinks = inlinks_html.strip()
    if inlinks:
        content_parts.append(inlinks)
    body_block = "\n".join(content_parts)
    if body_block:
        body_block += "\n"

    writing_mode_style = ""
    if metadata.writing_mode == "vertical-rl":
        writing_mode_style = (
            "<style>\n"
            "html { writing-mode: vertical-rl; }\n"
            "</style>\n"
        )

    return (
        "<!DOCTYPE html>\n"
        f'<html lang="{escaped_lang}">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escaped_title}</title>"
        f"{description_meta}\n"
        f"{writing_mode_style}"
        "</head>\n"
        "<body>\n"
        "<article>\n"
        "<header>\n"
        f"<h1>{rendered_title_html}</h1>\n"
        "</header>\n"
        f"{body_block}"
        "</article>\n"
        "</body>\n"
        "</html>\n"
    )


def _choose_fallback_language(
    available: dict[str, _Page],
    default_language: str,
    languages: tuple[str, ...],
) -> str:
    if default_language in available:
        return default_language
    for language in languages:
        if language in available:
            return language
    return sorted(available)[0]


def _redirect_html(target_url: str, *, language: str = "") -> str:
    escaped_url = html.escape(target_url, quote=True)
    js_target = json.dumps(target_url).replace("</", "<\\/")
    lang_attribute = (
        f' lang="{html.escape(language, quote=True)}"'
        if language
        else ""
    )
    return (
        "<!doctype html>\n"
        f"<html{lang_attribute}>\n"
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="robots" content="noindex">\n'
        f'<meta http-equiv="refresh" content="0; url={escaped_url}">\n'
        "<title>Redirecting</title>\n"
        "</head>\n"
        "<body>\n"
        f'<p><a href="{escaped_url}">Redirecting...</a></p>\n'
        "<script>\n"
        f"window.location.replace({js_target});\n"
        "</script>\n"
        "</body>\n"
        "</html>\n"
    )


def _root_redirect_html(targets: dict[str, str], fallback: str) -> str:
    fallback_url = targets[fallback]
    escaped_url = html.escape(fallback_url, quote=True)
    targets_json = json.dumps(targets).replace("</", "<\\/")
    fallback_json = json.dumps(fallback).replace("</", "<\\/")
    return (
        "<!doctype html>\n"
        "<html>\n"
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="robots" content="noindex">\n'
        f'<meta http-equiv="refresh" content="0; url={escaped_url}">\n'
        "<title>Redirecting</title>\n"
        "</head>\n"
        "<body>\n"
        f'<p><a href="{escaped_url}">Redirecting...</a></p>\n'
        "<script>\n"
        "(function () {\n"
        f"  var targets = {targets_json};\n"
        f"  var fallback = {fallback_json};\n"
        "  var requested = navigator.languages && "
        "navigator.languages.length\n"
        "    ? navigator.languages\n"
        '    : [navigator.language || ""];\n'
        "  var languages = Object.keys(targets);\n"
        "  function match(value) {\n"
        '    var normalized = String(value || "").toLowerCase();\n'
        '    var primary = normalized.split("-")[0];\n'
        "    for (var i = 0; i < languages.length; ++i) {\n"
        "      var language = languages[i];\n"
        "      var lower = language.toLowerCase();\n"
        '      if (lower === normalized || lower.split("-")[0] === primary) '
        "{\n"
        "        return language;\n"
        "      }\n"
        "    }\n"
        "    return null;\n"
        "  }\n"
        "  var selected = fallback;\n"
        "  for (var j = 0; j < requested.length; ++j) {\n"
        "    var found = match(requested[j]);\n"
        "    if (found) {\n"
        "      selected = found;\n"
        "      break;\n"
        "    }\n"
        "  }\n"
        "  window.location.replace(targets[selected] || targets[fallback]);\n"
        "})();\n"
        "</script>\n"
        "</body>\n"
        "</html>\n"
    )


def _write_static_i18n_redirects(
    output_root: Path,
    pages: list[_Page],
    i18n: I18nConfig,
    virtual_output_dirs: set[Path],
) -> list[Path]:
    by_logical: dict[str, dict[str, _Page]] = {}
    for page in pages:
        by_logical.setdefault(page.logical_id, {})[page.language] = page

    prepared_output_dirs = {page.output_dir for page in pages}
    redirect_paths: list[Path] = []

    for logical_id, available in sorted(by_logical.items()):
        for language in i18n.language_codes:
            if language in available:
                continue
            alias_dir = (
                Path(language) / Path(logical_id)
                if logical_id
                else Path(language)
            )
            if (
                alias_dir in prepared_output_dirs
                or alias_dir in virtual_output_dirs
            ):
                continue
            target_language = _choose_fallback_language(
                available,
                i18n.default_language,
                i18n.language_codes,
            )
            target_dir = available[target_language].output_dir
            if target_dir == alias_dir:
                continue
            target_url = relative_page_url(alias_dir, target_dir)
            output_path = output_root / alias_dir / "index.html"
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(
                _redirect_html(target_url, language=target_language),
                encoding="utf-8",
            )
            redirect_paths.append(output_path)

    home_pages = by_logical.get("", {})
    home_languages = [
        language
        for language in i18n.language_codes
        if language in home_pages
    ]
    root_is_available = (
        Path(".") in prepared_output_dirs
        or Path(".") in virtual_output_dirs
    )
    if home_languages and not root_is_available:
        targets = {
            language: relative_page_url(
                Path("."),
                home_pages[language].output_dir,
            )
            for language in home_languages
        }
        fallback = _choose_fallback_language(
            home_pages,
            i18n.default_language,
            i18n.language_codes,
        )
        output_path = output_root / "index.html"
        output_path.write_text(
            _root_redirect_html(targets, fallback),
            encoding="utf-8",
        )
        redirect_paths.append(output_path)

    return redirect_paths


def _render_home_links_block(
    css_class: str,
    heading: str,
    entries: list[_HomeLink],
) -> str:
    if not entries:
        return ""

    def render_entry(entry: _HomeLink) -> str:
        attributes = ""
        badge = ""
        if entry.is_language_fallback:
            if entry.language:
                escaped_language = html.escape(
                    entry.language, quote=True
                )
                attributes += (
                    f' lang="{escaped_language}"'
                    f' hreflang="{escaped_language}"'
                )
            if entry.fallback_label:
                attributes += (
                    ' title="'
                    + html.escape(entry.fallback_label, quote=True)
                    + '"'
                )
            badge = " " + _render_language_badge(
                entry.language,
                entry.fallback_label,
            )
        return (
            f'<li><a href="{html.escape(entry.href, quote=True)}"'
            f"{attributes}>{html.escape(entry.title)}</a>{badge}</li>"
        )

    items = "\n".join(render_entry(entry) for entry in entries)
    return (
        f'<section class="{css_class}">\n'
        f"<h2>{html.escape(heading)}</h2>\n"
        "<ul>\n"
        f"{items}\n"
        "</ul>\n"
        "</section>"
    )


def _inject_home_blocks(
    content_html: str,
    blocks: list[tuple[str, str]],
) -> str:
    missing_parts: list[str] = []
    for marker, block in blocks:
        if marker in content_html:
            content_html = content_html.replace(marker, block)
        elif block:
            missing_parts.append(block)

    missing = "\n".join(missing_parts)
    if not missing:
        return content_html

    closing_body = content_html.lower().rfind("</body>")
    if closing_body != -1:
        return (
            content_html[:closing_body]
            + missing
            + "\n"
            + content_html[closing_body:]
        )
    separator = "" if not content_html or content_html.endswith("\n") else "\n"
    return content_html + separator + missing + "\n"


def _render_language_badge(
    language: str,
    description: str = "",
) -> str:
    if not language:
        return ""
    escaped_language = html.escape(language, quote=True)
    attributes = f' lang="{escaped_language}"'
    if description:
        escaped_description = html.escape(description, quote=True)
        attributes += (
            f' title="{escaped_description}"'
            f' aria-label="{escaped_description}"'
        )
    return (
        f'<span class="language-badge"{attributes}>'
        f"{html.escape(language.upper())}</span>"
    )


def _render_project_groups_block(
    groups: list[dict[str, Any]],
    labels: dict[str, str],
) -> str:
    rendered_groups: list[str] = []
    for group in groups:
        projects = group.get("projects", [])
        if not projects:
            continue
        cards: list[str] = []
        for project in projects:
            tags = project.get("tags", [])
            tags_html = ""
            if tags:
                tag_items = "".join(
                    f'<li class="project-tag">{html.escape(tag)}</li>'
                    for tag in tags
                )
                tags_html = (
                    '\n<ul class="project-tags">'
                    f"{tag_items}</ul>"
                )
            description = project.get("description", "")
            description_html = ""
            if description:
                description_html = (
                    '\n<p class="project-description">'
                    f"{html.escape(description)}</p>"
                )
            link_attributes = ""
            badge = ""
            if project.get("is_language_fallback"):
                language = str(project.get("language", ""))
                fallback_label = str(
                    project.get("fallback_label", "")
                )
                if language:
                    escaped_language = html.escape(
                        language, quote=True
                    )
                    link_attributes += (
                        f' lang="{escaped_language}"'
                        f' hreflang="{escaped_language}"'
                    )
                if fallback_label:
                    link_attributes += (
                        ' title="'
                        + html.escape(fallback_label, quote=True)
                        + '"'
                    )
                badge = " " + _render_language_badge(
                    language,
                    fallback_label,
                )
            cards.append(
                '<li class="project-card">\n'
                f'<a href="{html.escape(project["url"], quote=True)}"'
                f'{link_attributes}>'
                f'{html.escape(project["title"])}</a>{badge}'
                f"{description_html}"
                f"{tags_html}\n"
                "</li>"
            )
        heading = labels.get(group["key"], group["key"])
        rendered_groups.append(
            f'<section class="project-group" '
            f'data-status="{html.escape(group["key"], quote=True)}">\n'
            f"<h2>{html.escape(heading)}</h2>\n"
            '<ul class="project-cards">\n'
            + "\n".join(cards)
            + "\n</ul>\n"
            "</section>"
        )
    if not rendered_groups:
        return ""
    return (
        '<div class="project-groups">\n'
        + "\n".join(rendered_groups)
        + "\n</div>"
    )


def _relation_score(
    out_counts: dict[str, dict[str, int]],
    target_id: str,
    source_id: str,
) -> int:
    back_count = out_counts.get(source_id, {}).get(target_id, 0)
    reciprocal_count = out_counts.get(target_id, {}).get(source_id, 0)
    return back_count + reciprocal_count + min(
        back_count,
        reciprocal_count,
    )


def _build_compressed_inlinks(
    prepared_posts: list[_Page],
    virtual_info: dict[str, _ResolvedReference],
    out_counts: dict[str, dict[str, int]],
) -> tuple[dict[str, set[str]], dict[str, dict[str, int]]]:
    nodes = {page.page_id for page in prepared_posts}
    nodes.update(virtual_info)

    edges: list[tuple[str, str]] = []
    raw_adjacency: dict[str, set[str]] = {}
    for source_id, target_counts in out_counts.items():
        if source_id not in nodes:
            continue
        for target_id in target_counts:
            if target_id not in nodes:
                continue
            pair = (target_id, source_id)
            edges.append(pair)
            raw_adjacency.setdefault(target_id, set()).add(source_id)

    compressed = compress_inlink_graph(nodes, edges)
    result_scores: dict[str, dict[str, int]] = {}
    for target_id, displayed in compressed.items():
        raw_sources = raw_adjacency.get(target_id, set())
        if not raw_sources:
            continue
        reachability = {
            parent_id: reachable_nodes(compressed, parent_id)
            for parent_id in displayed
        }
        scores = {
            parent_id: _relation_score(
                out_counts,
                target_id,
                parent_id,
            )
            for parent_id in displayed
        }
        base_scores = dict(scores)
        for hidden_source in sorted(raw_sources - displayed):
            candidates = [
                parent_id
                for parent_id in displayed
                if hidden_source in reachability[parent_id]
            ]
            if not candidates:
                displayed.add(hidden_source)
                reachability[hidden_source] = reachable_nodes(
                    compressed,
                    hidden_source,
                )
                scores[hidden_source] = _relation_score(
                    out_counts,
                    target_id,
                    hidden_source,
                )
                base_scores[hidden_source] = scores[hidden_source]
                continue
            parent_id = min(
                candidates,
                key=lambda item: (-base_scores[item], item),
            )
            scores[parent_id] += _relation_score(
                out_counts,
                target_id,
                hidden_source,
            )
        result_scores[target_id] = scores
    return compressed, result_scores


def _build_section_home_data(
    section_home_pages: dict[tuple[str, str], _Page],
    pages: dict[str, _Page],
    prepared_posts: list[_Page],
    virtual_info: dict[str, _ResolvedReference],
    virtual_titles: dict[str, str],
    out_counts: dict[str, dict[str, int]],
    structure: StructureConfig,
    i18n: Optional[I18nConfig],
    project_configs: Optional[ProjectConfigLoader] = None,
) -> dict[tuple[str, str], _SectionHomeData]:
    if not section_home_pages:
        return {}

    logical_inlinks: dict[str, set[str]] = {}
    for source_id, target_counts in out_counts.items():
        source_page = pages.get(source_id)
        if source_page is None:
            continue
        for target_id in target_counts:
            target_page = pages.get(target_id)
            if target_page is not None:
                target_logical_id = target_page.logical_id
            elif target_id in virtual_info:
                target_logical_id = virtual_info[target_id].logical_id
            else:
                continue
            logical_inlinks.setdefault(target_logical_id, set()).add(
                source_page.logical_id
            )

    real_variants: dict[str, dict[str, _Page]] = {}
    section_real_ids: dict[str, set[str]] = {}
    for page in prepared_posts:
        if page.is_homepage:
            continue
        parts = page.logical_id.split("/", 1)
        if len(parts) < 2:
            continue
        section = parts[0]
        if structure.section_type(section) not in {"article", "project"}:
            continue
        real_variants.setdefault(page.logical_id, {})[
            page.language
        ] = page
        section_real_ids.setdefault(section, set()).add(page.logical_id)

    virtual_variants: dict[str, dict[str, str]] = {}
    for target_id, resolved in virtual_info.items():
        language = resolved.language if i18n is not None else "und"
        virtual_variants.setdefault(resolved.logical_id, {})[
            language
        ] = target_id

    logical_dates: dict[
        str, tuple[Optional[float], Optional[float]]
    ] = {}
    for logical_id, variants in real_variants.items():
        published_values = [
            page.published_at
            for page in variants.values()
            if page.published_at is not None
        ]
        updated_values = [
            page.updated_at
            for page in variants.values()
            if page.updated_at is not None
        ]
        logical_dates[logical_id] = (
            min(published_values) if published_values else None,
            max(updated_values) if updated_values else None,
        )

    configs_by_logical: dict[str, Any] = {}

    def get_project_config(logical_id: str) -> Any:
        if logical_id not in configs_by_logical:
            configs_by_logical[logical_id] = (
                project_configs.get(logical_id)
                if project_configs is not None
                else None
            )
        return configs_by_logical[logical_id]

    sections_with_homes = sorted(
        {section for section, _ in section_home_pages}
    )

    section_cover_selected: dict[str, list[str]] = {}
    project_statuses: dict[str, str] = {}
    project_status_warnings: dict[str, list[str]] = {}

    for section in sections_with_homes:
        real_ids = section_real_ids.get(section, set())
        if not real_ids:
            continue

        virtual_candidates = {
            logical_id
            for logical_id in virtual_variants
            if logical_id not in real_variants
            and (logical_inlinks.get(logical_id, set()) & real_ids)
        }
        candidates: list[CoverCandidate] = []
        for logical_id in sorted(real_ids):
            covers = set(logical_inlinks.get(logical_id, set()))
            covers &= real_ids
            covers.add(logical_id)
            candidates.append(
                CoverCandidate(
                    candidate_id=logical_id,
                    covers=frozenset(covers),
                    is_real=True,
                    sort_key=(logical_id,),
                )
            )
        for logical_id in sorted(virtual_candidates):
            covers = logical_inlinks.get(logical_id, set()) & real_ids
            if not covers:
                continue
            candidates.append(
                CoverCandidate(
                    candidate_id=logical_id,
                    covers=frozenset(covers),
                    is_real=False,
                    sort_key=(logical_id,),
                )
            )
        selected = minimum_cover(candidates, real_ids)
        if selected is None:
            raise GeneratorError(
                f"{section}: could not calculate a cover"
            )
        section_cover_selected[section] = selected

        if structure.section_type(section) == "project":
            warnings: list[str] = []
            for logical_id in sorted(real_ids):
                config = get_project_config(logical_id)
                status = config.status if config is not None else ""
                if status not in {"active", "complete", "thinking"}:
                    status = "uncategorized"
                    representative = sorted(
                        real_variants[logical_id].values(),
                        key=lambda page: (page.language, page.page_id),
                    )[0]
                    warnings.append(
                        f"{representative.source_path}: project status is "
                        "missing; placed under 'uncategorized'"
                    )
                project_statuses[logical_id] = status
            project_status_warnings[section] = warnings

    result: dict[tuple[str, str], _SectionHomeData] = {}
    reported_project_warnings: set[str] = set()
    for key in sorted(section_home_pages):
        section, requested_language = key
        section_type = structure.section_type(section)
        homepage = section_home_pages[key]
        real_ids = section_real_ids.get(section, set())
        if not real_ids or section not in section_cover_selected:
            continue
        if section in reported_project_warnings:
            section_warnings: list[str] = []
        else:
            section_warnings = project_status_warnings.get(section, [])
            reported_project_warnings.add(section)

        def select_page(logical_id: str) -> _Page:
            return _select_real_variant(
                real_variants[logical_id],
                requested_language,
                i18n,
            )

        def available_languages(logical_id: str) -> tuple[str, ...]:
            return _ordered_available_languages(
                set(real_variants[logical_id]),
                i18n,
            )

        def fallback_metadata(
            actual_language: str,
        ) -> tuple[bool, str, str]:
            is_fallback = (
                i18n is not None
                and actual_language != requested_language
            )
            if not is_fallback:
                return False, actual_language, ""
            return (
                True,
                actual_language,
                _language_fallback_text(
                    i18n,
                    requested_language,
                    actual_language,
                ),
            )

        def make_real_link(logical_id: str) -> _HomeLink:
            page = select_page(logical_id)
            is_fallback, actual_language, fallback_label = (
                fallback_metadata(page.language)
            )
            return _HomeLink(
                target_id=page.page_id,
                title=page.title,
                href=relative_page_url(
                    homepage.output_dir,
                    page.output_dir,
                ),
                published_at=logical_dates[logical_id][0],
                language=actual_language,
                requested_language=requested_language,
                is_language_fallback=is_fallback,
                available_languages=available_languages(logical_id),
                fallback_label=fallback_label,
            )

        def make_virtual_link(logical_id: str) -> _HomeLink:
            variants = virtual_variants[logical_id]
            target_id, actual_language = _select_virtual_variant(
                variants,
                requested_language,
                i18n,
            )
            is_fallback, actual_language, fallback_label = (
                fallback_metadata(actual_language)
            )
            return _HomeLink(
                target_id=target_id,
                title=virtual_titles[target_id],
                href=relative_page_url(
                    homepage.output_dir,
                    Path(target_id),
                ),
                language=actual_language,
                requested_language=requested_language,
                is_language_fallback=is_fallback,
                available_languages=_ordered_available_languages(
                    set(variants),
                    i18n,
                ),
                fallback_label=fallback_label,
            )

        def make_link(logical_id: str) -> _HomeLink:
            if logical_id in real_variants:
                return make_real_link(logical_id)
            return make_virtual_link(logical_id)

        recent_ids = sorted(
            real_ids,
            key=lambda logical_id: (
                -(
                    logical_dates[logical_id][0]
                    if logical_dates[logical_id][0] is not None
                    else -1.0
                ),
                -(
                    logical_dates[logical_id][1]
                    if logical_dates[logical_id][1] is not None
                    else -1.0
                ),
                logical_id,
            ),
        )[:3]

        recent = [
            make_real_link(logical_id) for logical_id in recent_ids
        ]
        cover = [
            make_link(logical_id)
            for logical_id in section_cover_selected[section]
        ]

        project_groups: list[dict[str, Any]] = []
        all_project_tags: list[str] = []
        if section_type == "project":
            grouped_projects: dict[str, list[dict[str, Any]]] = {
                "active": [],
                "complete": [],
                "thinking": [],
                "uncategorized": [],
            }
            seen_tags: set[str] = set()
            ordered_project_ids = sorted(
                real_ids,
                key=lambda logical_id: (
                    -(
                        logical_dates[logical_id][1]
                        if logical_dates[logical_id][1] is not None
                        else -1.0
                    ),
                    -(
                        logical_dates[logical_id][0]
                        if logical_dates[logical_id][0] is not None
                        else -1.0
                    ),
                    logical_id,
                ),
            )
            for logical_id in ordered_project_ids:
                page = select_page(logical_id)
                project_config = get_project_config(page.logical_id)
                status = project_config.status if project_config else ""
                group_key = project_statuses.get(
                    page.logical_id,
                    "uncategorized",
                )
                if status not in {"active", "complete", "thinking"}:
                    group_key = "uncategorized"
                config_language = (
                    requested_language
                    if i18n is not None
                    else page.language
                )
                if project_config is not None:
                    tags = project_config.tags_for(config_language)
                    description = project_config.description_for(
                        config_language,
                        (
                            i18n.default_language
                            if i18n is not None
                            else page.language
                        ),
                    )
                else:
                    tags = list(page.metadata.tags)
                    description = page.metadata.description
                is_fallback, actual_language, fallback_label = (
                    fallback_metadata(page.language)
                )
                grouped_projects[group_key].append(
                    {
                        "title": page.title,
                        "url": relative_page_url(
                            homepage.output_dir,
                            page.output_dir,
                        ),
                        "description": description,
                        "tags": tags,
                        "status": group_key,
                        "logical_id": page.logical_id,
                        "page_id": page.page_id,
                        "published_at": logical_dates[page.logical_id][0],
                        "updated_at": logical_dates[page.logical_id][1],
                        "language": actual_language,
                        "requested_language": requested_language,
                        "is_language_fallback": is_fallback,
                        "available_languages": list(
                            available_languages(page.logical_id)
                        ),
                        "fallback_label": fallback_label,
                    }
                )
                for tag in tags:
                    normalized_tag = tag.casefold()
                    if normalized_tag in seen_tags:
                        continue
                    seen_tags.add(normalized_tag)
                    all_project_tags.append(tag)

            project_groups = [
                {
                    "key": group_key,
                    "projects": grouped_projects[group_key],
                }
                for group_key in (
                    "active",
                    "complete",
                    "thinking",
                    "uncategorized",
                )
                if grouped_projects[group_key]
            ]

        result[key] = _SectionHomeData(
            section=section,
            language=requested_language,
            homepage=homepage,
            section_type=section_type,
            recent=recent,
            cover=cover,
            cover_ids=set(section_cover_selected[section]),
            project_groups=project_groups,
            all_project_tags=all_project_tags,
            warnings=section_warnings,
        )

    return result


def _section_from_logical_id(logical_id: str) -> str:
    if not logical_id:
        return ""
    return logical_id.split("/", 1)[0]


def _section_home_url_for(
    output_dir: Path,
    logical_id: str,
    language: str,
    *,
    is_homepage: bool,
    i18n: Optional[I18nConfig],
    section_home_pages: dict[tuple[str, str], _Page],
) -> Optional[str]:
    if is_homepage or "/" not in logical_id:
        return None
    section = logical_id.split("/", 1)[0]
    key = (section, language if i18n is not None else "und")
    homepage = section_home_pages.get(key)
    if homepage is None:
        return None
    return relative_page_url(output_dir, homepage.output_dir)


def _page_extra_context(
    page_id: str,
    logical_id: str,
    *,
    is_section_home: bool,
    homepage_section: Optional[str],
    structure: Optional[StructureConfig],
    section_home_context: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    section = homepage_section
    if section is None and "/" in logical_id:
        section = logical_id.split("/", 1)[0]
    section_type = (
        structure.section_type(section)
        if structure is not None and section is not None
        else ""
    )
    context: dict[str, Any] = {
        "is_section_home": is_section_home,
        "section_type": section_type,
        "project_groups": [],
        "all_project_tags": [],
        "recent_posts": [],
        "cover_posts": [],
    }
    context.update(section_home_context.get(page_id, {}))
    return context


def _render_final_page(
    title: str,
    metadata: PostMetadata,
    content_html: str,
    inlinks_html: str,
    *,
    language: str,
    logical_id: str,
    page_id: str,
    is_virtual: bool,
    template_manager: Optional[TemplateManager],
    source_label: str,
    section_home_url: Optional[str] = None,
    extra_context: Optional[dict[str, Any]] = None,
    title_html: Optional[str] = None,
    published_at: Optional[float] = None,
    updated_at: Optional[float] = None,
) -> str:
    section = _section_from_logical_id(logical_id)
    rendered_title_html = title_html if title_html else html.escape(title)
    published_date = (
        datetime.fromtimestamp(published_at, timezone.utc).strftime("%Y-%m-%d")
        if published_at is not None
        else ""
    )
    updated_date = (
        datetime.fromtimestamp(updated_at, timezone.utc).strftime("%Y-%m-%d")
        if updated_at is not None
        else ""
    )
    if template_manager is not None:
        context = {
            "title": title,
            "title_html": Markup(rendered_title_html),
            "description": metadata.description,
            "lang": metadata.lang,
            "language": language,
            "section": section,
            "page_id": page_id,
            "logical_id": logical_id,
            "is_virtual": is_virtual,
            "section_home_url": section_home_url,
            "metadata": metadata,
            "writing_mode": metadata.writing_mode,
            "published_at": published_at,
            "updated_at": updated_at,
            "published_date": published_date,
            "updated_date": updated_date,
            "content": Markup(content_html),
            "inlinks": Markup(inlinks_html),
        }
        if extra_context is not None:
            context.update(extra_context)
        try:
            rendered = template_manager.render_if_available(
                section, context
            )
        except TemplateRenderError as exc:
            raise GeneratorError(
                f"{source_label}: template error: {exc}"
            ) from exc
        if rendered is not None:
            return rendered

    return _render_page(
        title,
        metadata,
        content_html,
        inlinks_html,
        title_html=rendered_title_html,
    )


def _extract_html_body(lwarp_html: str, source_path: Path) -> str:
    match = _HTML_BODY_PATTERN.search(lwarp_html)
    if match is None:
        raise GeneratorError(
            f"{source_path}: lwarp output does not contain a <body> element"
        )
    return match.group(1).strip()


def _run_command(
    command: list[str], cwd: Path, source_path: Path
) -> None:
    try:
        completed = subprocess.run(
            command,
            cwd=str(cwd),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
        )
    except OSError as exc:
        raise GeneratorError(
            f"{source_path}: could not run {command[0]!r}: {exc}"
        ) from exc

    if completed.returncode == 0:
        return

    command_text = " ".join(command)
    message = (
        f"{source_path}: command {command_text!r} failed with exit code "
        f"{completed.returncode}"
    )
    output = (completed.stdout or "").strip()
    if output:
        message += f"\n{output[-3000:]}"
    raise GeneratorError(message)


def _render_latex_posts(
    posts: list[_Page],
    source_root: Path,
    token_store: TokenStore,
) -> dict[Path, bytes]:
    generated_images: dict[Path, bytes] = {}

    if not posts:
        return generated_images

    with tempfile.TemporaryDirectory(prefix="ieum-generator-") as temp_dir:
        stage_root = Path(temp_dir) / "source"
        shutil.copytree(
            source_root,
            stage_root,
            copy_function=shutil.copyfile,
        )

        polisher = polish_tex.Polisher()
        ordered_posts = sorted(
            posts, key=lambda post: post.source_dir.as_posix()
        )

        for post in ordered_posts:
            stage_post_dir = stage_root / post.source_dir

            for tex_path in _find_direct_tex_files(stage_post_dir):
                polisher.open(str(tex_path))
                polisher.polish()
                polisher.close()

            main_tex_name = post.source_path.name
            stage_main_tex = stage_post_dir / main_tex_name
            stage_main_source = stage_main_tex.read_text(encoding="utf-8")
            cleaned_main_source = _remove_latex_maketitle(stage_main_source)
            if cleaned_main_source != stage_main_source:
                stage_main_tex.write_text(
                    cleaned_main_source,
                    encoding="utf-8",
                )
            _run_command(
                [
                    "lualatex",
                    "-interaction=nonstopmode",
                    "-halt-on-error",
                    main_tex_name,
                ],
                stage_post_dir,
                post.source_path,
            )
            _run_command(["lwarpmk", "html"], stage_post_dir, post.source_path)
            _run_command(
                ["lwarpmk", "limages"], stage_post_dir, post.source_path
            )

            lwarp_html_path = stage_post_dir / (
                post.source_path.with_suffix(".html").name
            )
            if not lwarp_html_path.is_file():
                raise GeneratorError(
                    f"{post.source_path}: expected lwarp HTML output at "
                    f"{lwarp_html_path}"
                )

            lwarp_html = lwarp_html_path.read_text(encoding="utf-8")
            body_html = _extract_html_body(lwarp_html, post.source_path)
            tokenized_html = tokenize_relative_urls(
                body_html, post.page_id, token_store
            )
            section_index = build_section_index(tokenized_html, "latex")
            post.content_html = section_index.html
            post.section_index = section_index

            for image_path in sorted(stage_post_dir.rglob("*")):
                if (
                    not image_path.is_file()
                    or image_path.suffix.lower() not in IMAGE_SUFFIXES
                ):
                    continue

                relative_to_post = image_path.relative_to(stage_post_dir)
                image_bytes = image_path.read_bytes()
                source_image_path = (
                    source_root / post.source_dir / relative_to_post
                )
                if (
                    source_image_path.is_file()
                    and source_image_path.read_bytes() == image_bytes
                ):
                    continue
                generated_images[
                    post.output_dir / relative_to_post
                ] = image_bytes

    return generated_images


def _resolve_real_i18n_target(
    target: str,
    *,
    owner_language: str,
    owner_source_path: Path,
    pages: dict[str, _Page],
    i18n: I18nConfig,
    warnings: Optional[list[str]],
    explicit_language: Optional[str] = None,
    display_target: Optional[str] = None,
) -> tuple[Optional[_ResolvedReference], bool]:
    warning_target = target if display_target is None else display_target

    def suffix_matches(
        language: Optional[str],
        query: Optional[str] = None,
    ) -> list[_Page]:
        lookup = target if query is None else query
        suffix = "/" + lookup
        matches = [
            page
            for page in pages.values()
            if (
                language is None
                or page.language == language
            )
            and (
                page.logical_id == lookup
                or page.logical_id.endswith(suffix)
            )
        ]
        return sorted(
            matches,
            key=lambda page: (
                page.logical_id,
                page.language,
                page.page_id,
            ),
        )

    def resolve_page(page: _Page) -> _ResolvedReference:
        return _ResolvedReference(
            concrete_id=page.page_id,
            logical_id=page.logical_id,
            language=page.language,
        )

    def warn_ambiguous(matches: list[_Page]) -> None:
        if warnings is None:
            return
        descriptions = ", ".join(
            sorted(
                f"{page.language}:{page.logical_id}"
                for page in matches
            )
        )
        warnings.append(
            f"{owner_source_path}: ambiguous reference "
            f"{warning_target!r} matches {descriptions}"
        )

    if explicit_language is not None:
        exact_id = f"{explicit_language}/{target}"
        if exact_id in pages:
            return resolve_page(pages[exact_id]), False
        matches = suffix_matches(explicit_language)
        if len(matches) == 1:
            return resolve_page(matches[0]), False
        if len(matches) > 1:
            warn_ambiguous(matches)
            return None, True
        return None, False

    owner_candidate = f"{owner_language}/{target}"
    if owner_candidate in pages:
        return resolve_page(pages[owner_candidate]), False

    default_candidate = f"{i18n.default_language}/{target}"
    if default_candidate in pages:
        return resolve_page(pages[default_candidate]), False

    owner_matches = suffix_matches(owner_language)
    if len(owner_matches) == 1:
        return resolve_page(owner_matches[0]), False
    if len(owner_matches) > 1:
        warn_ambiguous(owner_matches)
        return None, True

    if i18n.default_language != owner_language:
        default_matches = suffix_matches(i18n.default_language)
        if len(default_matches) == 1:
            return resolve_page(default_matches[0]), False
        if len(default_matches) > 1:
            warn_ambiguous(default_matches)
            return None, True

    global_matches = suffix_matches(None)
    if len(global_matches) == 1:
        return resolve_page(global_matches[0]), False
    if len(global_matches) > 1:
        warn_ambiguous(global_matches)
        return None, True

    return None, False


def _resolve_reference_target(
    reference: Reference,
    owner_page: _Page,
    pages: dict[str, _Page],
    i18n: Optional[I18nConfig],
    warnings: Optional[list[str]] = None,
    alias_config: Optional[AliasConfig] = None,
) -> _ResolvedReference:
    target = reference.target

    if i18n is None:
        if target in pages:
            page = pages[target]
            return _ResolvedReference(
                concrete_id=page.page_id,
                logical_id=page.logical_id,
                language=page.language,
            )
        suffix = "/" + target
        matches = sorted(
            (
                page
                for page in pages.values()
                if page.logical_id == target
                or page.logical_id.endswith(suffix)
            ),
            key=lambda page: (
                page.logical_id,
                page.language,
                page.page_id,
            ),
        )
        if len(matches) == 1:
            page = matches[0]
            return _ResolvedReference(
                concrete_id=page.page_id,
                logical_id=page.logical_id,
                language=page.language,
            )
        if len(matches) > 1 and warnings is not None:
            descriptions = ", ".join(
                sorted(
                    f"{page.language}:{page.logical_id}"
                    for page in matches
                )
            )
            warnings.append(
                f"{owner_page.source_path}: ambiguous reference "
                f"{target!r} matches {descriptions}"
            )
        return _ResolvedReference(
            concrete_id=target,
            logical_id=target,
            language=owner_page.language,
        )

    explicit_language: Optional[str] = None
    logical_target = target
    if "/" in target:
        logical_part, language_part = target.rsplit("/", 1)
        if language_part in i18n.languages:
            explicit_language = language_part
            logical_target = logical_part

    owner_language = owner_page.language
    resolved, ambiguous = _resolve_real_i18n_target(
        logical_target,
        owner_language=owner_language,
        owner_source_path=owner_page.source_path,
        pages=pages,
        i18n=i18n,
        warnings=warnings,
        explicit_language=explicit_language,
        display_target=target,
    )
    if resolved is not None:
        return resolved

    fallback_language = explicit_language or owner_language
    fallback_logical_id = logical_target
    display_label = ""

    if not ambiguous and alias_config is not None:
        alias_match = alias_config.resolve(
            logical_target,
            owner_language,
            i18n.default_language,
        )
        if alias_match.ambiguous_ids:
            if warnings is not None:
                warnings.append(
                    f"{owner_page.source_path}: ambiguous alias "
                    f"{logical_target!r} matches "
                    f"{', '.join(alias_match.ambiguous_ids)}"
                )
        elif alias_match.canonical_id is not None:
            canonical_id = alias_match.canonical_id
            if canonical_id != logical_target:
                canonical_resolved, _ = _resolve_real_i18n_target(
                    canonical_id,
                    owner_language=owner_language,
                    owner_source_path=owner_page.source_path,
                    pages=pages,
                    i18n=i18n,
                    warnings=warnings,
                    explicit_language=explicit_language,
                    display_target=target,
                )
                if canonical_resolved is not None:
                    return canonical_resolved
            fallback_logical_id = canonical_id
            if explicit_language is None and canonical_id != logical_target:
                display_label = logical_target

    return _ResolvedReference(
        concrete_id=f"{fallback_language}/{fallback_logical_id}",
        logical_id=fallback_logical_id,
        language=fallback_language,
        display_label=display_label,
    )


def _detect_embed_cycles(
    pages: dict[str, _Page],
    i18n: Optional[I18nConfig],
    alias_config: Optional[AliasConfig] = None,
) -> None:
    adjacency: dict[str, list[str]] = {}
    for page_id, page in pages.items():
        targets: list[str] = []
        for reference in page.references:
            if reference.kind != "embed":
                continue
            resolved = _resolve_reference_target(
                reference,
                page,
                pages,
                i18n,
                alias_config=alias_config,
            )
            if resolved.concrete_id in pages:
                targets.append(resolved.concrete_id)
        adjacency[page_id] = targets

    state: dict[str, int] = {}
    stack: list[str] = []

    def visit(page_id: str) -> None:
        state[page_id] = 1
        stack.append(page_id)

        for target_id in adjacency[page_id]:
            target_state = state.get(target_id, 0)
            if target_state == 1:
                start = stack.index(target_id)
                cycle = stack[start:] + [target_id]
                raise GeneratorError(
                    "embed cycle: " + " -> ".join(cycle)
                )
            if target_state == 0:
                visit(target_id)

        stack.pop()
        state[page_id] = 2

    for page_id in sorted(adjacency):
        if state.get(page_id, 0) == 0:
            visit(page_id)


def _target_output_dir(
    page_id: str, pages: dict[str, _Page]
) -> Path:
    if page_id in pages:
        return pages[page_id].output_dir
    return Path(page_id)


def _expand_embeds_for_page(
    host_page: _Page,
    pages: dict[str, _Page],
    token_store: TokenStore,
    i18n: Optional[I18nConfig],
    alias_config: Optional[AliasConfig] = None,
) -> str:
    def expand(html_text: str, stack: list[str]) -> str:
        def resolve_embed(stored: StoredReference) -> str:
            reference = stored.reference
            owner_page = pages.get(stored.owner_id, host_page)
            resolved = _resolve_reference_target(
                reference,
                owner_page,
                pages,
                i18n,
                alias_config=alias_config,
            )
            target_id = resolved.concrete_id
            if target_id not in pages:
                return ""
            if target_id in stack:
                start = stack.index(target_id)
                cycle = stack[start:] + [target_id]
                raise GeneratorError(
                    "embed cycle: " + " -> ".join(cycle)
                )

            target = pages[target_id]
            if reference.headings:
                if target.section_index is None:
                    raw = ""
                else:
                    match = target.section_index.resolve_heading(
                        reference.headings
                    )
                    raw = (
                        ""
                        if match is None
                        else target.section_index.slice(
                            match, reference.cutoff
                        )
                    )
            else:
                raw = target.content_html

            if not raw:
                return ""
            return expand(raw, stack + [target_id])

        return token_store.replace_embed_references(
            html_text, resolve_embed
        )

    return expand(host_page.content_html, [host_page.page_id])


def _reference_counts(
    pages: dict[str, _Page],
    i18n: Optional[I18nConfig],
    alias_config: Optional[AliasConfig] = None,
) -> dict[str, dict[str, int]]:
    counts: dict[str, dict[str, int]] = {}

    for page_id, page in pages.items():
        page_counts: dict[str, int] = {}
        for reference in page.references:
            resolved = _resolve_reference_target(
                reference,
                page,
                pages,
                i18n,
                alias_config=alias_config,
            )
            target_id = resolved.concrete_id
            if target_id == page_id:
                continue
            page_counts[target_id] = page_counts.get(target_id, 0) + 1
        counts[page_id] = page_counts

    return counts


def _inlink_page_counts(
    out_counts: dict[str, dict[str, int]],
) -> dict[str, int]:
    counts: dict[str, int] = {}
    for target_counts in out_counts.values():
        for target_id in target_counts:
            counts[target_id] = counts.get(target_id, 0) + 1
    return counts


def _reference_contexts_for_target(
    source_page: _Page,
    target_id: str,
    pages: dict[str, _Page],
    i18n: Optional[I18nConfig],
    alias_config: Optional[AliasConfig] = None,
) -> list[tuple[str, tuple[tuple[int, int], ...]]]:
    spans_by_context: dict[str, list[tuple[int, int]]] = {}
    for reference in source_page.references:
        resolved = _resolve_reference_target(
            reference,
            source_page,
            pages,
            i18n,
            alias_config=alias_config,
        )
        if resolved.concrete_id != target_id:
            continue
        context = reference.context.strip()
        if not context:
            continue
        spans = spans_by_context.setdefault(context, [])
        if (
            0 <= reference.context_start < reference.context_end
            <= len(context)
        ):
            spans.append(
                (reference.context_start, reference.context_end)
            )

    contexts: list[tuple[str, tuple[tuple[int, int], ...]]] = []
    for context, spans in spans_by_context.items():
        merged: list[tuple[int, int]] = []
        for start, end in sorted(spans):
            if merged and start <= merged[-1][1]:
                merged[-1] = (
                    merged[-1][0],
                    max(merged[-1][1], end),
                )
            else:
                merged.append((start, end))
        contexts.append((context, tuple(merged)))
    return contexts


def _render_inlink_context(
    context: str,
    spans: tuple[tuple[int, int], ...],
) -> str:
    parts: list[str] = []
    cursor = 0
    for start, end in spans:
        if start < cursor or end <= start:
            continue
        parts.append(html.escape(context[cursor:start]))
        parts.append(
            f"<strong>{html.escape(context[start:end])}</strong>"
        )
        cursor = end
    parts.append(html.escape(context[cursor:]))
    return "".join(parts)


def _build_inlinks_html(
    target_id: str,
    target_output_dir: Path,
    pages: dict[str, _Page],
    out_counts: dict[str, dict[str, int]],
    i18n: Optional[I18nConfig],
    language: str,
    source_ids: Optional[set[str]] = None,
    source_scores: Optional[dict[str, int]] = None,
    alias_config: Optional[AliasConfig] = None,
) -> str:
    entries: list[
        tuple[
            float,
            str,
            str,
            str,
            str,
            list[tuple[str, tuple[tuple[int, int], ...]]],
            str,
            str,
        ]
    ] = []

    for source_id, source in pages.items():
        if source_ids is not None and source_id not in source_ids:
            continue
        if source_id == target_id:
            continue
        relation_score = (
            source_scores.get(source_id)
            if source_scores is not None
            else None
        )
        if relation_score is None:
            relation_score = _relation_score(
                out_counts,
                target_id,
                source_id,
            )
        if relation_score == 0:
            continue

        title = source.title
        href = relative_page_url(target_output_dir, source.output_dir)
        contexts = _reference_contexts_for_target(
            source,
            target_id,
            pages,
            i18n,
            alias_config=alias_config,
        )
        source_language = (
            source.language
            if source.language and source.language != language
            else ""
        )
        source_language_text = (
            _inlink_language_text(
                i18n,
                language,
                source_language,
            )
            if source_language
            else ""
        )
        entries.append(
            (
                -float(relation_score),
                title.casefold(),
                source_id,
                title,
                href,
                contexts,
                source_language,
                source_language_text,
            )
        )

    if not entries:
        return ""

    entries.sort(key=lambda entry: (entry[0], entry[1], entry[2]))
    heading = (
        i18n.ui_string(language, "inlinks", "Inlinks")
        if i18n is not None
        else "Inlinks"
    )
    item_parts: list[str] = []
    for entry in entries:
        context_html = "".join(
            f'\n<blockquote class="inlink-context">'
            f"{_render_inlink_context(context, spans)}</blockquote>"
            for context, spans in entry[5]
        )
        language_badge = ""
        if entry[6]:
            language_badge = " " + _render_language_badge(
                entry[6],
                entry[7],
            )
        item_parts.append(
            f'<li><a href="{html.escape(entry[4], quote=True)}">'
            f"{html.escape(entry[3])}</a>{language_badge}{context_html}</li>"
        )
    items = "\n".join(item_parts)
    return (
        "<hr>\n"
        '<section class="inlinks">\n'
        f"<h2>{html.escape(heading)}</h2>\n"
        "<ul>\n"
        f"{items}\n"
        "</ul>\n"
        "</section>"
    )


def _resolve_reference_for_host(
    stored: StoredReference,
    host_page: _Page,
    pages: dict[str, _Page],
    i18n: Optional[I18nConfig],
    virtual_titles: dict[str, str],
    alias_config: Optional[AliasConfig] = None,
    inlink_counts: Optional[dict[str, int]] = None,
) -> str:
    reference = stored.reference
    if reference.kind == "embed":
        return ""

    owner_page = pages.get(stored.owner_id, host_page)
    resolved = _resolve_reference_target(
        reference,
        owner_page,
        pages,
        i18n,
        alias_config=alias_config,
    )
    target_id = resolved.concrete_id
    target_page = pages.get(target_id)
    fragment = ""

    if reference.headings and target_page is not None:
        target = target_page
        if target.section_index is not None:
            match = target.section_index.resolve_heading(
                reference.headings
            )
            if match is not None:
                fragment = quote(match.fragment, safe="-_.~")
            elif len(reference.headings) == 1:
                query = " ".join(reference.headings[0][1].split())
                if query in target.section_index.element_ids:
                    fragment = quote(query, safe="-_.~")

    target_dir = _target_output_dir(target_id, pages)
    href = relative_page_url(
        host_page.output_dir,
        target_dir,
        fragment=fragment,
    )
    if reference.label:
        label = reference.label
    elif resolved.display_label:
        label = resolved.display_label
    elif target_page is not None:
        label = target_page.title
    else:
        label = virtual_titles.get(target_id, resolved.logical_id)
    inlink_count = (inlink_counts or {}).get(target_id, 0)
    mention_classes = ["mention"]
    if inlink_count == 1:
        mention_classes.append("mention-single-inlink")
    elif inlink_count > 1:
        mention_classes.append("mention-multi-inlink")
    class_attribute = ' class="' + " ".join(mention_classes) + '"'
    return (
        f'<a href="{html.escape(href, quote=True)}"{class_attribute}>'
        f"{html.escape(label)}</a>"
    )


def _resolve_url_for_host(
    stored: StoredUrl,
    host_page: _Page,
    pages: dict[str, _Page],
) -> str:
    owner_dir = _target_output_dir(stored.owner_id, pages)
    resolved = resolve_raw_url(
        stored.url,
        host_id=host_page.page_id,
        host_dir=host_page.output_dir,
        owner_id=stored.owner_id,
        owner_dir=owner_dir,
    )
    return html.escape(resolved, quote=True)


class SiteGenerator:
    @staticmethod
    def generate(
        source_dir: Union[str, Path],
        output_dir: Union[str, Path],
        *,
        i18n_config: Optional[Union[str, Path]] = None,
        static_i18n_redirects: bool = False,
    ) -> GenerationResult:
        source_root = Path(source_dir).resolve()
        output_root = Path(output_dir).resolve()

        if not source_root.exists():
            raise GeneratorError(
                f"source directory does not exist: {source_root}"
            )
        if not source_root.is_dir():
            raise GeneratorError(
                f"source path is not a directory: {source_root}"
            )
        if output_root.exists() and not output_root.is_dir():
            raise GeneratorError(
                f"output path is not a directory: {output_root}"
            )

        try:
            output_root.relative_to(source_root)
        except ValueError:
            pass
        else:
            raise GeneratorError(
                "output directory must not be inside the source directory: "
                f"{output_root}"
            )

        config_path: Optional[Path] = None
        i18n: Optional[I18nConfig] = None
        if i18n_config is not None:
            config_path = Path(i18n_config).resolve()
            if not config_path.is_file():
                raise GeneratorError(
                    f"i18n config does not exist: {config_path}"
                )
        else:
            config_path = find_i18n_config(source_root)

        if config_path is not None:
            try:
                i18n = load_i18n_config(config_path)
            except ValueError as exc:
                raise GeneratorError(str(exc)) from exc

        alias_config: Optional[AliasConfig] = None
        if i18n is not None:
            alias_config_path = find_alias_config(
                source_root,
                config_path,
            )
            if alias_config_path is not None:
                try:
                    alias_config = load_alias_config(
                        alias_config_path,
                        i18n,
                    )
                except ValueError as exc:
                    raise GeneratorError(str(exc)) from exc

        structure_path = find_structure_config(source_root, config_path)
        structure: Optional[StructureConfig] = None
        if structure_path is not None:
            try:
                structure = load_structure_config(structure_path)
            except ValueError as exc:
                raise GeneratorError(str(exc)) from exc

        template_dir = find_template_dir(source_root, config_path)
        template_manager = (
            TemplateManager(template_dir)
            if template_dir is not None
            else None
        )

        config_root: Optional[Path] = None
        if config_path is not None:
            config_root = config_path.parent
        elif structure_path is not None:
            config_root = structure_path.parent
        elif template_dir is not None:
            config_root = template_dir.parent

        home_dir = _find_home_dir(source_root, config_root)
        if home_dir is not None:
            config_root = home_dir.parent

        excluded_dirs: list[Path] = []
        relative_config: Optional[Path] = None
        if config_root is not None:
            try:
                relative_config = config_root.relative_to(source_root)
            except ValueError:
                pass
            else:
                if relative_config == Path("."):
                    relative_config = None
                else:
                    excluded_dirs.append(relative_config)

        section_home_names: list[str] = []
        if structure is not None:
            section_names = set(structure.sections)
            for entry in source_root.iterdir():
                if (
                    not entry.is_dir()
                    or entry.name.startswith(".")
                    or (
                        relative_config is not None
                        and entry.resolve() == config_root
                    )
                ):
                    continue
                if entry.name not in section_names:
                    section_names.add(entry.name)

            section_home_names = sorted(
                name
                for name in section_names
                if structure.section_type(name) in {"article", "project"}
            )
            excluded_dirs.extend(
                Path(name) / "home" for name in section_home_names
            )
        excluded = tuple(excluded_dirs)

        discovered_posts = (
            _discover_i18n_posts(source_root, i18n, excluded)
            if i18n is not None
            else _discover_legacy_posts(source_root, excluded)
        )
        if home_dir is not None:
            discovered_posts.extend(
                _discover_home_pages(home_dir, i18n)
            )
        for section_name in section_home_names:
            section_home_dir = source_root / section_name / "home"
            if not section_home_dir.is_dir():
                continue
            discovered_posts.extend(
                _discover_home_pages(
                    section_home_dir,
                    i18n,
                    logical_id=section_name,
                    section=section_name,
                )
            )
        discovered_posts.sort(
            key=lambda post: (
                post.output_dir.as_posix(),
                post.source_path.as_posix(),
            )
        )
        warnings: list[str] = []
        pages: dict[str, _Page] = {}
        prepared_posts: list[_Page] = []
        active_sections: set[str] = set()
        section_home_languages: set[tuple[str, str]] = set()

        for discovered in discovered_posts:
            section = _top_level_section(discovered, i18n)
            section_type = (
                structure.section_type(section)
                if structure is not None and not discovered.is_homepage
                else None
            )
            logical_id = (
                discovered.logical_id
                if i18n is not None
                else (
                    discovered.logical_id
                    or _page_id_from_output_dir(discovered.output_dir)
                )
            )

            raw_html: Optional[str] = None
            if (
                discovered.is_homepage
                or section_type == "page"
                or discovered.source_format == "html"
            ):
                source = _read_unparsed_page_source(discovered.source_path)
                title = _fallback_page_title(
                    discovered,
                    logical_id,
                    i18n,
                )
                metadata = PostMetadata(lang="")
                if discovered.source_format == "html":
                    raw_html = source
                    title = _extract_html_title(source, title)
                    markdown_body = ""
                elif discovered.source_format == "latex":
                    parsed_title = _extract_latex_title(
                        source,
                        discovered.source_path,
                        required=False,
                    )
                    if parsed_title is not None:
                        title = parsed_title
                    markdown_body = ""
                else:
                    markdown_body = (
                        source
                        if discovered.source_format == "markdown"
                        else ""
                    )
            else:
                read_result = MetadataReader.read_file(
                    discovered.source_path
                )
                warnings.extend(read_result.warnings)
                metadata = read_result.metadata
                markdown_body = (
                    read_result.body
                    if discovered.source_format == "markdown"
                    else ""
                )
                if discovered.source_format == "latex":
                    title = _extract_latex_title(
                        read_result.body,
                        discovered.source_path,
                    )
                else:
                    title = ""

            if i18n is None:
                language = metadata.lang or "und"
                metadata.lang = language
                output_dir = discovered.output_dir
            else:
                if discovered.language is not None:
                    language = discovered.language
                    if metadata.lang and metadata.lang != language:
                        raise MetadataError(
                            f"{discovered.source_path}: metadata field "
                            f"'lang' {metadata.lang!r} does not match path "
                            f"language {language!r}"
                        )
                    metadata.lang = language
                else:
                    language = metadata.lang or i18n.default_language
                    metadata.lang = language
                    if language not in i18n.languages:
                        raise MetadataError(
                            f"{discovered.source_path}: metadata field "
                            f"'lang' {language!r} is not listed in "
                            f"{config_path}"
                        )

                output_dir = (
                    Path(language) / Path(logical_id)
                    if logical_id
                    else Path(language)
                )

            homepage_requirement_language = (
                language if i18n is not None else "und"
            )
            if discovered.homepage_section is not None:
                section_home_languages.add(
                    (
                        discovered.homepage_section,
                        homepage_requirement_language,
                    )
                )
            elif structure is not None:
                source_section = _top_level_section(discovered, i18n)
                if (
                    source_section is not None
                    and structure.section_type(source_section)
                    in {"article", "project"}
                ):
                    active_sections.add(source_section)

            page_id = _page_id_from_output_dir(output_dir)
            page = _Page(
                page_id=page_id,
                source_dir=discovered.source_dir,
                output_dir=output_dir,
                source_path=discovered.source_path,
                source_format=discovered.source_format,
                metadata=metadata,
                title=title,
                language=language,
                logical_id=logical_id,
                is_homepage=discovered.is_homepage,
                homepage_section=discovered.homepage_section,
                assets_dir=discovered.assets_dir,
                markdown_body=markdown_body,
                raw_html=raw_html,
            )
            pages[page_id] = page
            prepared_posts.append(page)

        if i18n is None:
            required_section_homes = {
                (section_name, "und")
                for section_name in active_sections
            }
        else:
            required_section_homes = {
                (section_name, language)
                for section_name in active_sections
                for language in i18n.language_codes
            }
        missing_section_homes = sorted(
            required_section_homes - section_home_languages
        )
        for section_name, requirement_language in missing_section_homes:
            if i18n is None:
                page_language = "und"
                output_dir = Path(section_name)
                home_filename = "index.md"
            else:
                page_language = requirement_language
                output_dir = Path(page_language) / Path(section_name)
                home_filename = f"{page_language}.md"

            source_path = (
                source_root / section_name / "home" / home_filename
            )
            page_id = _page_id_from_output_dir(output_dir)
            page = _Page(
                page_id=page_id,
                source_dir=Path(section_name),
                output_dir=output_dir,
                source_path=source_path,
                source_format="generated",
                metadata=PostMetadata(lang=page_language),
                title=section_name,
                language=page_language,
                logical_id=section_name,
                is_homepage=True,
                homepage_section=section_name,
                generated_homepage=True,
            )
            pages[page_id] = page
            prepared_posts.append(page)
            section_home_languages.add(
                (section_name, requirement_language)
            )

        section_home_pages: dict[tuple[str, str], _Page] = {}
        for page in prepared_posts:
            if page.homepage_section is None:
                continue
            requirement_language = (
                page.language if i18n is not None else "und"
            )
            section_home_pages[
                (page.homepage_section, requirement_language)
            ] = page

        prepared_posts.sort(
            key=lambda page: (
                page.output_dir.as_posix(),
                page.source_path.as_posix(),
            )
        )

        outputs: dict[Path, Path] = {}
        for page in prepared_posts:
            if page.output_dir in outputs:
                raise GeneratorError(
                    f"{outputs[page.output_dir]} and {page.source_path} both "
                    f"map to output directory "
                    f"'{page.output_dir.as_posix()}' (index.html collision)"
                )
            outputs[page.output_dir] = page.source_path

        date_resolver = GitDateResolver(source_root)
        for page in prepared_posts:
            if page.is_homepage:
                continue
            dates = date_resolver.resolve(page.source_path)
            page.published_at = dates.published_at
            page.updated_at = dates.updated_at

        token_store = TokenStore()
        markdown = create_markdown_parser()
        latex_posts: list[_Page] = []

        for page in prepared_posts:
            if page.generated_homepage:
                continue
            if page.source_format == "markdown":
                tokens, references = parse_markdown_with_references(
                    markdown, page.markdown_body
                )
                if (
                    page.metadata.writing_mode == "vertical-rl"
                    and page.language == "ko"
                ):
                    normalize_vertical_korean_punctuation(tokens)
                if (
                    page.metadata.writing_mode == "vertical-rl"
                    and page.language in {"ko", "jp", "ja"}
                ):
                    apply_vertical_typography(tokens)
                extracted_title = _extract_markdown_title(
                    tokens,
                    page.source_path,
                    required=not page.title,
                )
                if extracted_title is not None:
                    page.title, page.title_html = extracted_title
                    references = collect_markdown_references(tokens)
                page.tokens = tokens
                page.references = references

                rendered = render_markdown_tokens(
                    markdown, tokens, token_store, page.page_id
                )
                tokenized = tokenize_relative_urls(
                    rendered, page.page_id, token_store
                )
                section_index = build_section_index(tokenized, "markdown")
                page.content_html = section_index.html
                page.section_index = section_index
            elif page.source_format == "latex":
                latex_posts.append(page)
            else:
                page.content_html = page.raw_html or ""

        _detect_embed_cycles(pages, i18n, alias_config)

        generated_images = _render_latex_posts(
            latex_posts,
            source_root,
            token_store,
        )

        out_counts = _reference_counts(pages, i18n, alias_config)
        virtual_info: dict[str, _ResolvedReference] = {}
        for page in prepared_posts:
            for reference in page.references:
                resolved = _resolve_reference_target(
                    reference,
                    page,
                    pages,
                    i18n,
                    warnings=warnings,
                    alias_config=alias_config,
                )
                if resolved.concrete_id not in pages:
                    virtual_info.setdefault(
                        resolved.concrete_id, resolved
                    )
        virtual_ids = sorted(virtual_info)
        virtual_titles: dict[str, str] = {}
        for target_id, resolved in virtual_info.items():
            if i18n is not None and alias_config is not None:
                virtual_titles[target_id] = alias_config.title_for(
                    resolved.logical_id,
                    resolved.language,
                    i18n.default_language,
                    i18n.language_codes,
                )
            else:
                virtual_titles[target_id] = (
                    resolved.logical_id
                    if i18n is not None
                    else target_id
                )
        (
            compressed_inlinks,
            compressed_inlink_scores,
        ) = _build_compressed_inlinks(
            prepared_posts,
            virtual_info,
            out_counts,
        )

        project_configs = ProjectConfigLoader(source_root)
        try:
            section_home_data = _build_section_home_data(
                section_home_pages=section_home_pages,
                pages=pages,
                prepared_posts=prepared_posts,
                virtual_info=virtual_info,
                virtual_titles=virtual_titles,
                out_counts=out_counts,
                structure=structure,
                i18n=i18n,
                project_configs=project_configs,
            )
        except ValueError as exc:
            raise GeneratorError(str(exc)) from exc
        warnings.extend(project_configs.warnings)
        section_home_context: dict[str, dict[str, Any]] = {}
        for data in section_home_data.values():
            warnings.extend(data.warnings)
            homepage = data.homepage
            if data.section_type == "project":
                if i18n is not None:
                    group_labels = {
                        "active": i18n.ui_string(
                            homepage.language,
                            "projects_active",
                            "Active projects",
                        ),
                        "complete": i18n.ui_string(
                            homepage.language,
                            "projects_complete",
                            "Complete projects",
                        ),
                        "thinking": i18n.ui_string(
                            homepage.language,
                            "projects_thinking",
                            "Thinking projects",
                        ),
                        "uncategorized": i18n.ui_string(
                            homepage.language,
                            "projects_uncategorized",
                            "Uncategorized",
                        ),
                    }
                else:
                    group_labels = {
                        "active": "Active projects",
                        "complete": "Complete projects",
                        "thinking": "Thinking projects",
                        "uncategorized": "Uncategorized",
                    }
                project_html = _render_project_groups_block(
                    data.project_groups,
                    group_labels,
                )
                blocks = [
                    ("<!-- ieum:project-groups -->", project_html),
                ]
                if homepage.generated_homepage:
                    homepage.content_html = project_html
                elif homepage.raw_html is not None:
                    homepage.raw_html = _inject_home_blocks(
                        homepage.raw_html,
                        blocks,
                    )
                else:
                    homepage.content_html = _inject_home_blocks(
                        homepage.content_html,
                        blocks,
                    )
                section_home_context[homepage.page_id] = {
                    "project_groups": data.project_groups,
                    "all_project_tags": data.all_project_tags,
                }
                continue

            recent_ids = {entry.target_id for entry in data.recent}
            cover_entries = [
                entry
                for entry in data.cover
                if entry.target_id not in recent_ids
            ]
            if i18n is not None:
                recent_heading = i18n.ui_string(
                    homepage.language,
                    "recent_posts",
                    "Recent posts",
                )
                cover_heading = i18n.ui_string(
                    homepage.language,
                    "more_posts",
                    "More posts",
                )
            else:
                recent_heading = "Recent posts"
                cover_heading = "More posts"
            recent_html = _render_home_links_block(
                "recent-posts",
                recent_heading,
                data.recent,
            )
            cover_html = _render_home_links_block(
                "cover-posts",
                cover_heading,
                cover_entries,
            )
            blocks = [
                ("<!-- ieum:recent-posts -->", recent_html),
                ("<!-- ieum:cover-posts -->", cover_html),
            ]
            if homepage.generated_homepage:
                homepage.content_html = "\n".join(
                    part
                    for part in (recent_html, cover_html)
                    if part
                )
            elif homepage.raw_html is not None:
                homepage.raw_html = _inject_home_blocks(
                    homepage.raw_html,
                    blocks,
                )
            else:
                homepage.content_html = _inject_home_blocks(
                    homepage.content_html,
                    blocks,
                )
            section_home_context[homepage.page_id] = {
                "recent_posts": [
                    {
                        "title": entry.title,
                        "url": entry.href,
                        "target_id": entry.target_id,
                        "published_at": entry.published_at,
                        "language": entry.language,
                        "requested_language": entry.requested_language,
                        "is_language_fallback": (
                            entry.is_language_fallback
                        ),
                        "available_languages": list(
                            entry.available_languages
                        ),
                        "fallback_label": entry.fallback_label,
                    }
                    for entry in data.recent
                ],
                "cover_posts": [
                    {
                        "title": entry.title,
                        "url": entry.href,
                        "target_id": entry.target_id,
                        "published_at": entry.published_at,
                        "language": entry.language,
                        "requested_language": entry.requested_language,
                        "is_language_fallback": (
                            entry.is_language_fallback
                        ),
                        "available_languages": list(
                            entry.available_languages
                        ),
                        "fallback_label": entry.fallback_label,
                    }
                    for entry in cover_entries
                ],
            }

        inlink_counts = _inlink_page_counts(out_counts)
        resolved_content: dict[str, str] = {}
        for page in prepared_posts:
            expanded = _expand_embeds_for_page(
                page,
                pages,
                token_store,
                i18n,
                alias_config,
            )
            resolved_content[page.page_id] = token_store.resolve_all(
                expanded,
                lambda stored, host=page: _resolve_reference_for_host(
                    stored,
                    host,
                    pages,
                    i18n,
                    virtual_titles,
                    alias_config,
                    inlink_counts=inlink_counts,
                ),
                lambda stored, host=page: _resolve_url_for_host(
                    stored, host, pages
                ),
            )

        page_outputs: list[tuple[_Page, Path, str]] = []
        for page in sorted(
            prepared_posts,
            key=lambda page: page.output_dir.as_posix(),
        ):
            if page.raw_html is not None:
                page_html = page.raw_html
            else:
                if page.homepage_section is not None:
                    inlinks_html = ""
                elif page.page_id in compressed_inlinks:
                    inlinks_html = _build_inlinks_html(
                        page.page_id,
                        page.output_dir,
                        pages,
                        out_counts,
                        i18n,
                        page.language,
                        source_ids=compressed_inlinks[page.page_id],
                        source_scores=compressed_inlink_scores.get(
                            page.page_id
                        ),
                        alias_config=alias_config,
                    )
                else:
                    inlinks_html = _build_inlinks_html(
                        page.page_id,
                        page.output_dir,
                        pages,
                        out_counts,
                        i18n,
                        page.language,
                        alias_config=alias_config,
                    )
                page_html = _render_final_page(
                    page.title,
                    page.metadata,
                    resolved_content[page.page_id],
                    inlinks_html,
                    language=page.language,
                    logical_id=page.logical_id,
                    page_id=page.page_id,
                    is_virtual=False,
                    template_manager=template_manager,
                    source_label=str(page.source_path),
                    section_home_url=_section_home_url_for(
                        page.output_dir,
                        page.logical_id,
                        page.language,
                        is_homepage=page.is_homepage,
                        i18n=i18n,
                        section_home_pages=section_home_pages,
                    ),
                    extra_context=_page_extra_context(
                        page.page_id,
                        page.logical_id,
                        is_section_home=page.homepage_section is not None,
                        homepage_section=page.homepage_section,
                        structure=structure,
                        section_home_context=section_home_context,
                    ),
                    title_html=page.title_html,
                    published_at=page.published_at,
                    updated_at=page.updated_at,
                )
            output_path = (
                output_root / page.output_dir / "index.html"
            )
            page_outputs.append((page, output_path, page_html))

        virtual_outputs: list[tuple[Path, str]] = []
        for target_id in virtual_ids:
            target_output_dir = Path(target_id)
            resolved = virtual_info[target_id]
            virtual_language = (
                resolved.language if i18n is not None else "und"
            )
            metadata = PostMetadata(
                lang=virtual_language,
            )
            if target_id in compressed_inlinks:
                inlinks_html = _build_inlinks_html(
                    target_id,
                    target_output_dir,
                    pages,
                    out_counts,
                    i18n,
                    virtual_language,
                    source_ids=compressed_inlinks[target_id],
                    source_scores=compressed_inlink_scores.get(
                        target_id
                    ),
                    alias_config=alias_config,
                )
            else:
                inlinks_html = _build_inlinks_html(
                    target_id,
                    target_output_dir,
                    pages,
                    out_counts,
                    i18n,
                    virtual_language,
                    alias_config=alias_config,
                )
            page_html = _render_final_page(
                virtual_titles[target_id],
                metadata,
                "",
                inlinks_html,
                language=virtual_language,
                logical_id=resolved.logical_id,
                page_id=target_id,
                is_virtual=True,
                template_manager=template_manager,
                source_label=target_id,
                section_home_url=_section_home_url_for(
                    target_output_dir,
                    resolved.logical_id,
                    virtual_language,
                    is_homepage=False,
                    i18n=i18n,
                    section_home_pages=section_home_pages,
                ),
                extra_context=_page_extra_context(
                    target_id,
                    resolved.logical_id,
                    is_section_home=False,
                    homepage_section=None,
                    structure=structure,
                    section_home_context=section_home_context,
                ),
            )
            output_path = (
                output_root / target_output_dir / "index.html"
            )
            virtual_outputs.append((output_path, page_html))

        output_root.mkdir(parents=True, exist_ok=True)

        generated_posts: list[GeneratedPost] = []
        for page, output_path, page_html in page_outputs:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(page_html, encoding="utf-8")
            generated_posts.append(
                GeneratedPost(
                    source_path=page.source_path,
                    output_path=output_path,
                    metadata=page.metadata,
                    title=page.title,
                    source_format=page.source_format,
                    language=page.language,
                    logical_id=page.logical_id,
                )
            )

        virtual_page_paths: list[Path] = []
        for output_path, page_html in virtual_outputs:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(page_html, encoding="utf-8")
            virtual_page_paths.append(output_path)

        redirect_page_paths: list[Path] = []
        if static_i18n_redirects and i18n is not None:
            redirect_page_paths = _write_static_i18n_redirects(
                output_root,
                prepared_posts,
                i18n,
                {Path(target_id) for target_id in virtual_ids},
            )

        source_images = _find_source_images(source_root, excluded)
        copied_images: dict[Path, None] = {}
        for source_image in source_images:
            relative_image = source_image.relative_to(source_root)
            destination = output_root / relative_image
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_image, destination)
            copied_images[destination] = None

        # Pages that move into a filename-based subdirectory also need their
        # source-directory images beside the generated index.html.
        for page in prepared_posts:
            if page.is_homepage:
                continue
            if page.output_dir == page.source_dir:
                continue
            page_source_dir = source_root / page.source_dir
            for source_image in _find_source_images(page_source_dir):
                relative_image = source_image.relative_to(page_source_dir)
                destination = (
                    output_root / page.output_dir / relative_image
                )
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source_image, destination)
                copied_images[destination] = None

        for page in prepared_posts:
            if page.assets_dir is None:
                continue
            for asset in sorted(page.assets_dir.rglob("*")):
                if not asset.is_file() or asset == page.source_path:
                    continue
                relative_asset = asset.relative_to(page.assets_dir)
                destination = (
                    output_root / page.output_dir / relative_asset
                )
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(asset, destination)
                copied_images[destination] = None

        for relative_image, image_bytes in sorted(
            generated_images.items(),
            key=lambda item: item[0].as_posix(),
        ):
            destination = output_root / relative_image
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(image_bytes)
            copied_images[destination] = None

        return GenerationResult(
            posts=generated_posts,
            images=list(copied_images),
            warnings=warnings,
            virtual_pages=virtual_page_paths,
            redirect_pages=redirect_page_paths,
        )


def main(argv: Optional[Sequence[str]] = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        description="Generate an ieum static site."
    )
    parser.add_argument("source")
    parser.add_argument("output")
    parser.add_argument(
        "--static-i18n-redirects",
        action="store_true",
        help="emit static root and missing-language redirect pages",
    )
    args = parser.parse_args(argv)
    SiteGenerator.generate(
        args.source,
        args.output,
        static_i18n_redirects=args.static_i18n_redirects,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
