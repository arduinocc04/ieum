from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Optional, Union
from urllib.parse import quote

from ieum.converter.latex import polish_tex
from ieum.generator.references import (
    Reference,
    StoredReference,
    StoredUrl,
    TokenStore,
    create_markdown_parser,
    parse_markdown_with_references,
    relative_page_url,
    render_markdown_tokens,
    resolve_raw_url,
    tokenize_relative_urls,
)
from ieum.generator.sections import SectionIndex, build_section_index
from ieum.parser import MetadataReader, PostMetadata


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
    source_format: Literal["markdown", "latex"]


@dataclass
class GenerationResult:
    posts: list[GeneratedPost] = field(default_factory=list)
    images: list[Path] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    virtual_pages: list[Path] = field(default_factory=list)


@dataclass(frozen=True)
class _DiscoveredPost:
    source_dir: Path
    output_dir: Path
    source_path: Path
    source_format: Literal["markdown", "latex"]


@dataclass
class _Page:
    page_id: str
    source_dir: Path
    output_dir: Path
    source_path: Path
    source_format: Literal["markdown", "latex"]
    metadata: PostMetadata
    markdown_body: str = ""
    tokens: Optional[list[Any]] = None
    references: list[Reference] = field(default_factory=list)
    content_html: str = ""
    section_index: Optional[SectionIndex] = None


def _page_id_from_output_dir(output_dir: Path) -> str:
    value = output_dir.as_posix()
    return "" if value == "." else value


def _discover_posts(source_root: Path) -> list[_DiscoveredPost]:
    posts: list[_DiscoveredPost] = []

    for dirpath, dirnames, filenames in os.walk(source_root):
        dirnames.sort()
        directory = Path(dirpath)
        source_dir = directory.relative_to(source_root)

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
            if path.suffix.lower() == ".md":
                posts.append(
                    _DiscoveredPost(
                        source_dir=source_dir,
                        output_dir=source_dir / path.stem,
                        source_path=path,
                        source_format="markdown",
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


def _find_source_images(source_root: Path) -> list[Path]:
    images: list[Path] = []

    for dirpath, dirnames, filenames in os.walk(source_root):
        dirnames.sort()
        directory = Path(dirpath)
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
    metadata: PostMetadata,
    body_html: str,
    inlinks_html: str = "",
) -> str:
    escaped_title = html.escape(metadata.title)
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

    return (
        "<!DOCTYPE html>\n"
        f'<html lang="{escaped_lang}">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escaped_title}</title>"
        f"{description_meta}\n"
        "</head>\n"
        "<body>\n"
        "<article>\n"
        "<header>\n"
        f"<h1>{escaped_title}</h1>\n"
        "</header>\n"
        f"{body_block}"
        "</article>\n"
        "</body>\n"
        "</html>\n"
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


def _detect_embed_cycles(pages: dict[str, _Page]) -> None:
    adjacency: dict[str, list[str]] = {}
    for page_id, page in pages.items():
        adjacency[page_id] = [
            reference.target
            for reference in page.references
            if reference.kind == "embed" and reference.target in pages
        ]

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


def _target_title(page_id: str, pages: dict[str, _Page]) -> str:
    if page_id in pages:
        return pages[page_id].metadata.title
    return page_id


def _expand_embeds_for_page(
    host_page: _Page,
    pages: dict[str, _Page],
    token_store: TokenStore,
) -> str:
    def expand(html_text: str, stack: list[str]) -> str:
        def resolve_embed(stored: StoredReference) -> str:
            reference = stored.reference
            target_id = reference.target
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


def _reference_counts(pages: dict[str, _Page]) -> dict[str, dict[str, int]]:
    counts: dict[str, dict[str, int]] = {}

    for page_id, page in pages.items():
        page_counts: dict[str, int] = {}
        for reference in page.references:
            if reference.target == page_id:
                continue
            page_counts[reference.target] = (
                page_counts.get(reference.target, 0) + 1
            )
        counts[page_id] = page_counts

    return counts


def _build_inlinks_html(
    target_id: str,
    target_output_dir: Path,
    pages: dict[str, _Page],
    out_counts: dict[str, dict[str, int]],
) -> str:
    entries: list[tuple[float, str, str, str, str]] = []
    target_counts = out_counts.get(target_id, {})

    for source_id, source in pages.items():
        if source_id == target_id:
            continue
        back_count = out_counts.get(source_id, {}).get(target_id, 0)
        if back_count == 0:
            continue

        reciprocal_count = target_counts.get(source_id, 0)
        relation_score = (
            back_count
            + reciprocal_count
            + min(back_count, reciprocal_count)
        )
        title = source.metadata.title
        href = relative_page_url(target_output_dir, source.output_dir)
        entries.append(
            (
                -float(relation_score),
                title.casefold(),
                source_id,
                title,
                href,
            )
        )

    if not entries:
        return ""

    entries.sort(key=lambda entry: (entry[0], entry[1], entry[2]))
    items = "\n".join(
        f'<li><a href="{html.escape(entry[4], quote=True)}">'
        f"{html.escape(entry[3])}</a></li>"
        for entry in entries
    )
    return (
        "<hr>\n"
        '<section class="inlinks">\n'
        "<h2>Inlinks</h2>\n"
        "<ul>\n"
        f"{items}\n"
        "</ul>\n"
        "</section>"
    )


def _resolve_reference_for_host(
    stored: StoredReference,
    host_page: _Page,
    pages: dict[str, _Page],
) -> str:
    reference = stored.reference
    if reference.kind == "embed":
        return ""

    target_id = reference.target
    fragment = ""

    if reference.headings and target_id in pages:
        target = pages[target_id]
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
    label = reference.label or _target_title(target_id, pages)
    return (
        f'<a href="{html.escape(href, quote=True)}">'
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
        source_dir: Union[str, Path], output_dir: Union[str, Path]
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

        discovered_posts = _discover_posts(source_root)
        warnings: list[str] = []
        pages: dict[str, _Page] = {}
        prepared_posts: list[_Page] = []

        for discovered in discovered_posts:
            read_result = MetadataReader.read_file(discovered.source_path)
            warnings.extend(read_result.warnings)
            page_id = _page_id_from_output_dir(discovered.output_dir)
            page = _Page(
                page_id=page_id,
                source_dir=discovered.source_dir,
                output_dir=discovered.output_dir,
                source_path=discovered.source_path,
                source_format=discovered.source_format,
                metadata=read_result.metadata,
                markdown_body=(
                    read_result.body
                    if discovered.source_format == "markdown"
                    else ""
                ),
            )
            pages[page_id] = page
            prepared_posts.append(page)

        token_store = TokenStore()
        markdown = create_markdown_parser()
        latex_posts: list[_Page] = []

        for page in prepared_posts:
            if page.source_format == "markdown":
                tokens, references = parse_markdown_with_references(
                    markdown, page.markdown_body
                )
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
            else:
                latex_posts.append(page)

        _detect_embed_cycles(pages)

        generated_images = _render_latex_posts(
            latex_posts,
            source_root,
            token_store,
        )

        out_counts = _reference_counts(pages)
        virtual_ids = sorted(
            {
                reference.target
                for page in prepared_posts
                for reference in page.references
                if reference.target not in pages
            }
        )

        resolved_content: dict[str, str] = {}
        for page in prepared_posts:
            expanded = _expand_embeds_for_page(
                page, pages, token_store
            )
            resolved_content[page.page_id] = token_store.resolve_all(
                expanded,
                lambda stored, host=page: _resolve_reference_for_host(
                    stored, host, pages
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
            inlinks_html = _build_inlinks_html(
                page.page_id,
                page.output_dir,
                pages,
                out_counts,
            )
            page_html = _render_page(
                page.metadata,
                resolved_content[page.page_id],
                inlinks_html,
            )
            output_path = (
                output_root / page.output_dir / "index.html"
            )
            page_outputs.append((page, output_path, page_html))

        virtual_outputs: list[tuple[Path, str]] = []
        for target_id in virtual_ids:
            target_output_dir = Path(target_id)
            metadata = PostMetadata(title=target_id, lang="und")
            inlinks_html = _build_inlinks_html(
                target_id,
                target_output_dir,
                pages,
                out_counts,
            )
            page_html = _render_page(metadata, "", inlinks_html)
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
                    source_format=page.source_format,
                )
            )

        virtual_page_paths: list[Path] = []
        for output_path, page_html in virtual_outputs:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(page_html, encoding="utf-8")
            virtual_page_paths.append(output_path)

        source_images = _find_source_images(source_root)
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
        )


if __name__ == "__main__":
    import sys

    SiteGenerator.generate(sys.argv[1], sys.argv[2])
