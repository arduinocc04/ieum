import html
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Optional, Union

from ieum.converter.latex import polish_tex
from ieum.converter.markdown.convert_md import MdConverter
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


@dataclass(frozen=True)
class _DiscoveredPost:
    source_dir: Path
    output_dir: Path
    source_path: Path
    source_format: Literal["markdown", "latex"]


@dataclass(frozen=True)
class _PreparedPost:
    source_dir: Path
    output_dir: Path
    source_path: Path
    source_format: Literal["markdown", "latex"]
    metadata: PostMetadata
    markdown_body: str = ""


@dataclass(frozen=True)
class _RenderedPage:
    post: _PreparedPost
    html_text: str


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


def _render_page(metadata: PostMetadata, body_html: str) -> str:
    escaped_title = html.escape(metadata.title)
    escaped_lang = html.escape(metadata.lang, quote=True)

    description_meta = ""
    if metadata.description:
        escaped_description = html.escape(metadata.description, quote=True)
        description_meta = (
            f'\n<meta name="description" content="{escaped_description}">'
        )

    body = body_html.strip()
    body_block = f"{body}\n" if body else ""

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
    posts: list[_PreparedPost],
    source_root: Path,
) -> tuple[list[_RenderedPage], dict[Path, bytes]]:
    pages: list[_RenderedPage] = []
    generated_images: dict[Path, bytes] = {}

    if not posts:
        return pages, generated_images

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
            pages.append(
                _RenderedPage(
                    post=post,
                    html_text=_render_page(post.metadata, body_html),
                )
            )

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

    pages.sort(key=lambda page: page.post.output_dir.as_posix())
    return pages, generated_images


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
        prepared_posts: list[_PreparedPost] = []
        warnings: list[str] = []

        for discovered in discovered_posts:
            read_result = MetadataReader.read_file(discovered.source_path)
            warnings.extend(read_result.warnings)
            prepared_posts.append(
                _PreparedPost(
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
            )

        source_images = _find_source_images(source_root)

        pages: list[_RenderedPage] = []
        latex_posts: list[_PreparedPost] = []

        for post in prepared_posts:
            if post.source_format == "markdown":
                pages.append(
                    _RenderedPage(
                        post=post,
                        html_text=_render_page(
                            post.metadata,
                            MdConverter.render(post.markdown_body),
                        ),
                    )
                )
            else:
                latex_posts.append(post)

        latex_pages, generated_images = _render_latex_posts(
            latex_posts,
            source_root,
        )
        pages.extend(latex_pages)
        pages.sort(key=lambda page: page.post.output_dir.as_posix())

        output_root.mkdir(parents=True, exist_ok=True)

        generated_posts: list[GeneratedPost] = []
        for page in pages:
            output_path = (
                output_root / page.post.output_dir / "index.html"
            )
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(page.html_text, encoding="utf-8")
            generated_posts.append(
                GeneratedPost(
                    source_path=page.post.source_path,
                    output_path=output_path,
                    metadata=page.post.metadata,
                    source_format=page.post.source_format,
                )
            )

        copied_images: dict[Path, None] = {}
        for source_image in source_images:
            relative_image = source_image.relative_to(source_root)
            destination = output_root / relative_image
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_image, destination)
            copied_images[destination] = None

        # Pages that move into a filename-based subdirectory also need their
        # source-directory images beside the generated index.html.
        for page in pages:
            if page.post.output_dir == page.post.source_dir:
                continue
            page_source_dir = source_root / page.post.source_dir
            for source_image in _find_source_images(page_source_dir):
                relative_image = source_image.relative_to(page_source_dir)
                destination = (
                    output_root / page.post.output_dir / relative_image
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
        )

if __name__ == "__main__":
    import sys
    SiteGenerator.generate(sys.argv[1], sys.argv[2])
