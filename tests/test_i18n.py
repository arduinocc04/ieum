from __future__ import annotations

import base64
import html
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from ieum.generator import GeneratorError, SiteGenerator
from ieum.generator.i18n import load_i18n_config
from ieum.generator.site import _discover_i18n_posts
from ieum.parser import MetadataError


PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def write_config(
    root: Path,
    *,
    default: str = "ko",
    languages: dict[str, dict[str, str]] | None = None,
) -> Path:
    path = root / "config" / "i18n.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    if languages is None:
        languages = {
            "ko": {"inlinks": "참조하는 페이지"},
            "en": {"inlinks": "Inlinks"},
        }

    lines = [f"default: {default}", "languages:"]
    for code, strings in languages.items():
        if strings:
            lines.append(f"  {code}:")
            for key, value in strings.items():
                lines.append(f"    {key}: {json.dumps(value)}")
        else:
            lines.append(f"  {code}: {{}}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_markdown(
    source_root: Path,
    relative_path: str,
    title: str,
    body: str,
    lang: str | None = None,
) -> Path:
    path = source_root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    lang_line = f"lang: {lang}\n" if lang is not None else ""
    metadata = f"---\n{lang_line}---\n\n" if lang_line else ""
    path.write_text(
        f"{metadata}"
        f"# {title}\n\n"
        f"{body}\n",
        encoding="utf-8",
    )
    return path


def read_page(output_root: Path, page_id: str) -> str:
    return (output_root / page_id / "index.html").read_text(encoding="utf-8")


def inlink_titles(page_html: str) -> list[str]:
    marker = '<section class="inlinks">'
    if marker not in page_html:
        return []
    section = page_html.split(marker, 1)[1].split("</section>", 1)[0]
    return [
        html.unescape(title)
        for title in re.findall(
            r'<li><a href="[^"]+">([^<]+)</a>', section
        )
    ]


class I18nLayoutTests(unittest.TestCase):
    def test_tex_language_file_uses_section_logical_id(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            config_path = write_config(
                project,
                default="ko",
                languages={"ko": {}, "en": {}},
            )
            source = project / "content"
            tex_path = (
                source
                / "blog"
                / "math"
                / "advcal-1-4"
                / "solution"
                / "en.tex"
            )
            tex_path.parent.mkdir(parents=True)
            tex_path.write_text("\\documentclass{article}\n", encoding="utf-8")

            posts = _discover_i18n_posts(
                source,
                load_i18n_config(config_path),
            )

            self.assertEqual(len(posts), 1)
            self.assertEqual(
                posts[0].logical_id,
                "blog/math/advcal-1-4/solution",
            )
            self.assertEqual(posts[0].language, "en")
            self.assertEqual(posts[0].source_format, "latex")

    def test_unique_suffix_reference_and_ambiguous_virtual_fallback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            write_config(project, default="ko")
            source = project / "content"
            output = project / "dist"

            write_markdown(
                source,
                "blog/math/advcal-1-4/solution/en.md",
                "Solution",
                "Solution body.",
            )
            write_markdown(
                source,
                "blog/a/thing/ko.md",
                "Thing A",
                "A.",
            )
            write_markdown(
                source,
                "blog/b/thing/ko.md",
                "Thing B",
                "B.",
            )
            write_markdown(
                source,
                "blog/math/advcal-1-4/intuition/ko.md",
                "Intuition",
                "[[advcal-1-4/solution]] "
                "[[advcal-1-4/solution/en]] "
                "[[thing]]",
            )

            result = SiteGenerator.generate(source, output)

            source_html = read_page(
                output,
                "ko/blog/math/advcal-1-4/intuition",
            )
            self.assertIn(
                "en/blog/math/advcal-1-4/solution/index.html",
                source_html,
            )
            self.assertIn(">Solution</a>", source_html)
            self.assertNotIn(
                "ko/advcal-1-4/solution/index.html",
                source_html,
            )
            solution_html = read_page(
                output,
                "en/blog/math/advcal-1-4/solution",
            )
            self.assertEqual(inlink_titles(solution_html), ["Intuition"])
            self.assertTrue(
                (output / "ko" / "thing" / "index.html").is_file()
            )
            warnings = "\n".join(result.warnings)
            self.assertIn("ambiguous reference 'thing'", warnings)
            self.assertIn("ko:blog/a/thing", warnings)
            self.assertIn("ko:blog/b/thing", warnings)

    def test_language_file_and_language_folder_layouts(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            write_config(project)
            source = project / "content"
            output = project / "dist"

            write_markdown(
                source,
                "blog/post/ko.md",
                "Korean Post",
                "## 한국어 제목\n\n![shared](shared.png)",
            )
            write_markdown(
                source,
                "blog/post/en.md",
                "English Post",
                "English body.",
            )
            (source / "blog" / "post" / "shared.png").write_bytes(
                b"shared-image"
            )

            write_markdown(
                source,
                "notes/idea/ko/article.md",
                "Idea KO",
                "![local](local.png)",
            )
            (source / "notes" / "idea" / "ko" / "local.png").write_bytes(
                b"local-image"
            )

            result = SiteGenerator.generate(source, output)

            ko_post = read_page(output, "ko/blog/post")
            en_post = read_page(output, "en/blog/post")
            ko_idea = read_page(output, "ko/notes/idea")
            self.assertIn('<html lang="ko">', ko_post)
            self.assertIn("<h1>Korean Post</h1>", ko_post)
            self.assertIn('<h2 id="한국어-제목">한국어 제목</h2>', ko_post)
            self.assertIn('<html lang="en">', en_post)
            self.assertIn("<h1>English Post</h1>", en_post)
            self.assertIn("<h1>Idea KO</h1>", ko_idea)

            self.assertEqual(
                (output / "ko" / "blog" / "post" / "shared.png").read_bytes(),
                b"shared-image",
            )
            self.assertEqual(
                (output / "en" / "blog" / "post" / "shared.png").read_bytes(),
                b"shared-image",
            )
            self.assertEqual(
                (output / "ko" / "notes" / "idea" / "local.png").read_bytes(),
                b"local-image",
            )
            self.assertEqual(
                {post.output_path for post in result.posts},
                {
                    (output / "ko/blog/post/index.html").resolve(),
                    (output / "en/blog/post/index.html").resolve(),
                    (output / "ko/notes/idea/index.html").resolve(),
                },
            )

    def test_metadata_lang_matching_defaults_and_unlocalized_pages(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            write_config(project, default="ko")
            source = project / "content"
            output = project / "dist"

            write_markdown(
                source, "blog/old-default.md", "Old Default", "Body."
            )
            write_markdown(
                source,
                "blog/old-en.md",
                "Old EN",
                "Body.",
                lang="en",
            )
            write_markdown(
                source,
                "blog/localized/ko.md",
                "Localized",
                "Body.",
            )
            write_markdown(
                source,
                "blog/match/en.md",
                "Match",
                "Body.",
                lang="en",
            )

            SiteGenerator.generate(source, output)

            self.assertIn(
                '<html lang="ko">',
                read_page(output, "ko/blog/old-default"),
            )
            self.assertIn(
                '<html lang="en">',
                read_page(output, "en/blog/old-en"),
            )
            self.assertIn(
                '<html lang="ko">',
                read_page(output, "ko/blog/localized"),
            )
            self.assertIn(
                '<html lang="en">',
                read_page(output, "en/blog/match"),
            )

            write_markdown(
                source,
                "blog/mismatch/en.md",
                "Mismatch",
                "Body.",
                lang="ko",
            )
            with self.assertRaises(MetadataError):
                SiteGenerator.generate(source, output)

            (source / "blog" / "mismatch" / "en.md").unlink()
            write_markdown(
                source,
                "blog/fr.md",
                "Unknown",
                "Body.",
                lang="fr",
            )
            with self.assertRaises(MetadataError):
                SiteGenerator.generate(source, output)

    def test_language_folder_rejects_multiple_markdown_files(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            write_config(project)
            source = project / "content"

            write_markdown(
                source, "blog/post/ko/first.md", "First", "Body."
            )
            write_markdown(
                source, "blog/post/ko/second.md", "Second", "Body."
            )

            with self.assertRaisesRegex(
                GeneratorError, "multiple Markdown files"
            ):
                SiteGenerator.generate(source, project / "dist")

    def test_explicit_i18n_config_path_without_sibling_config(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            config = write_config(root, default="en")
            source = root / "content"
            output = root / "dist"
            write_markdown(source, "blog/post/ko.md", "Korean", "Body.")

            SiteGenerator.generate(source, output, i18n_config=config)

            self.assertTrue(
                (output / "ko" / "blog" / "post" / "index.html").is_file()
            )


class I18nReferenceTests(unittest.TestCase):
    def _make_project(self, root: Path) -> tuple[Path, Path]:
        write_config(root, default="ko")
        return root / "content", root / "dist"

    def test_reference_language_fallback_and_explicit_language(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source, output = self._make_project(Path(temp_dir))

            write_markdown(
                source,
                "blog/target/ko.md",
                "타깃",
                "Korean target.",
            )
            write_markdown(
                source,
                "blog/target/en.md",
                "Target",
                "English target.",
            )
            write_markdown(
                source,
                "blog/default-only/ko.md",
                "기본 언어",
                "Default only.",
            )
            write_markdown(
                source,
                "blog/source/ko.md",
                "출처",
                "[[blog/target]] [[blog/default-only]] "
                "[[blog/target/en]] [[blog/missing]] "
                "[[blog/missing/en]]",
            )
            write_markdown(
                source,
                "blog/source/en.md",
                "Source",
                "[[blog/target]] [[blog/default-only]] "
                "[[blog/target/ko]]",
            )

            result = SiteGenerator.generate(source, output)

            ko_source = read_page(output, "ko/blog/source")
            self.assertIn(
                '<a href="../target/index.html" '
                'class="mention mention-multi-inlink">타깃</a>',
                ko_source,
            )
            self.assertIn(
                '<a href="../default-only/index.html" '
                'class="mention mention-multi-inlink">기본 언어</a>',
                ko_source,
            )
            self.assertIn(
                '<a href="../../../en/blog/target/index.html" '
                'class="mention mention-multi-inlink">Target</a>',
                ko_source,
            )
            self.assertIn(
                '<a href="../missing/index.html" '
                'class="mention mention-single-inlink">blog/missing</a>',
                ko_source,
            )
            self.assertIn(
                '<a href="../../../en/blog/missing/index.html" '
                'class="mention mention-single-inlink">'
                "blog/missing</a>",
                ko_source,
            )

            en_source = read_page(output, "en/blog/source")
            self.assertIn(
                '<a href="../target/index.html" '
                'class="mention mention-multi-inlink">Target</a>',
                en_source,
            )
            self.assertIn(
                '<a href="../../../ko/blog/default-only/index.html" '
                'class="mention mention-multi-inlink">'
                "기본 언어</a>",
                en_source,
            )
            self.assertIn(
                '<a href="../../../ko/blog/target/index.html" '
                'class="mention mention-multi-inlink">타깃</a>',
                en_source,
            )

            virtual_relative = {
                path.relative_to(output).as_posix()
                for path in result.virtual_pages
            }
            self.assertEqual(
                virtual_relative,
                {
                    "ko/blog/missing/index.html",
                    "en/blog/missing/index.html",
                },
            )
            ko_missing = read_page(output, "ko/blog/missing")
            en_missing = read_page(output, "en/blog/missing")
            self.assertIn("<h1>blog/missing</h1>", ko_missing)
            self.assertIn('<html lang="ko">', ko_missing)
            self.assertIn("<h1>blog/missing</h1>", en_missing)
            self.assertIn('<html lang="en">', en_missing)

    def test_inlinks_include_cross_language_references(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source, output = self._make_project(Path(temp_dir))

            write_markdown(source, "blog/target/ko.md", "타깃", "Body.")
            write_markdown(source, "blog/target/en.md", "Target", "Body.")
            write_markdown(
                source,
                "blog/ko-source/ko.md",
                "한국어 출처",
                "[[blog/target]] [[blog/target/en]]",
            )
            write_markdown(
                source,
                "blog/en-source/en.md",
                "English Source",
                "[[blog/target]] [[blog/target/ko]]",
            )

            SiteGenerator.generate(source, output)

            ko_target = read_page(output, "ko/blog/target")
            en_target = read_page(output, "en/blog/target")
            self.assertIn("<h2>참조하는 페이지</h2>", ko_target)
            self.assertIn("<h2>Inlinks</h2>", en_target)
            self.assertEqual(
                inlink_titles(ko_target),
                ["English Source", "한국어 출처"],
            )
            self.assertEqual(
                inlink_titles(en_target),
                ["English Source", "한국어 출처"],
            )

            ko_source = read_page(output, "ko/blog/ko-source")
            self.assertIn(
                '<a href="../../../en/blog/target/index.html" '
                'class="mention mention-multi-inlink">Target</a>',
                ko_source,
            )

    def test_embeds_resolve_language_fallback_and_explicit_language(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source, output = self._make_project(Path(temp_dir))

            write_markdown(
                source,
                "blog/target/ko.md",
                "타깃",
                "Korean body only.",
            )
            write_markdown(
                source,
                "blog/target/en.md",
                "Target",
                "English body only.",
            )
            write_markdown(
                source,
                "blog/default-only/ko.md",
                "기본",
                "Default fallback body.",
            )
            write_markdown(
                source,
                "blog/host/ko.md",
                "호스트",
                "[[@blog/target]]\n\n[[@blog/target/en]]",
            )
            write_markdown(
                source,
                "blog/host/en.md",
                "Host",
                "[[@blog/default-only]]\n\n[[@blog/target/ko]]",
            )

            SiteGenerator.generate(source, output)

            ko_host = read_page(output, "ko/blog/host")
            self.assertIn("Korean body only.", ko_host)
            self.assertIn("English body only.", ko_host)
            en_host = read_page(output, "en/blog/host")
            self.assertIn("Default fallback body.", en_host)
            self.assertIn("Korean body only.", en_host)

    def test_cross_language_embed_cycle_is_detected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source, output = self._make_project(Path(temp_dir))

            write_markdown(
                source,
                "a/ko.md",
                "A KO",
                "[[@b/en]]",
            )
            write_markdown(
                source,
                "b/en.md",
                "B EN",
                "[[@a/ko]]",
            )

            with self.assertRaisesRegex(GeneratorError, "embed cycle"):
                SiteGenerator.generate(source, output)

            self.assertFalse(output.exists())


@unittest.skipUnless(
    shutil.which("lualatex") and shutil.which("lwarpmk"),
    "lualatex and lwarpmk are required for the LaTeX i18n test",
)
class I18nLatexIntegrationTests(unittest.TestCase):
    def test_latex_language_folder_with_includes_and_markdown_references(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            write_config(project, default="ko")
            source = project / "content"
            output = project / "dist"
            app_dir = source / "projects" / "app" / "ko"
            app_dir.mkdir(parents=True)

            (app_dir / "main.tex").write_text(
                "% ieum:metadata\n"
                "% ieum:end\n"
                "\\documentclass{article}\n"
                "\\title{앱 프로젝트}\n"
                "\\begin{document}\n"
                "\\section{소개}\n"
                "LaTeX project body.\n"
                "\\input{part.tex}\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            (app_dir / "part.tex").write_text(
                "Included part.\n", encoding="utf-8"
            )
            write_markdown(
                source,
                "blog/host/ko.md",
                "호스트",
                "[[projects/app]]\n\n[[@projects/app]]",
            )

            SiteGenerator.generate(source, output)

            app_page = read_page(output, "ko/projects/app")
            self.assertIn('<html lang="ko">', app_page)
            self.assertIn("<h1>앱 프로젝트</h1>", app_page)
            self.assertIn("Included part.", app_page)
            self.assertEqual(inlink_titles(app_page), ["호스트"])

            host_page = read_page(output, "ko/blog/host")
            self.assertIn(
                '<a href="../../projects/app/index.html" '
                'class="mention mention-single-inlink">'
                "앱 프로젝트</a>",
                host_page,
            )
            self.assertIn("LaTeX project body.", host_page)
            self.assertIn("Included part.", host_page)


if __name__ == "__main__":
    unittest.main()
