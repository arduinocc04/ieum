import html
import os
import re
import tempfile
import unittest
from pathlib import Path

from ieum.generator import SiteGenerator


def write_i18n_config(
    project: Path,
    *,
    languages: tuple[str, ...] = ("ko", "en", "jp"),
    ui_strings: dict[str, dict[str, str]] | None = None,
) -> None:
    config = project / "config"
    config.mkdir(parents=True, exist_ok=True)
    lines = ["default: ko", "languages:"]
    for language in languages:
        strings = (ui_strings or {}).get(language, {})
        if not strings:
            lines.append(f"  {language}: {{}}")
            continue
        lines.append(f"  {language}:")
        for key, value in strings.items():
            lines.append(f'    {key}: "{value}"')
    (config / "i18n.yaml").write_text(
        "\n".join(lines) + "\n",
        encoding="utf-8",
    )


def write_structure(project: Path, sections: str) -> None:
    config = project / "config"
    config.mkdir(parents=True, exist_ok=True)
    (config / "structure.yaml").write_text(
        f"sections:\n{sections}",
        encoding="utf-8",
    )


def write_post(
    source: Path,
    relative_path: str,
    title: str,
    body: str = "",
    *,
    mtime: int | None = None,
) -> Path:
    path = source / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    content = f"# {title}\n"
    if body:
        content += f"\n{body}\n"
    path.write_text(content, encoding="utf-8")
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def write_project(
    source: Path,
    name: str,
    *,
    languages: tuple[str, ...] = ("ko",),
    config: str = "status: active\n",
) -> None:
    project_dir = source / "projects" / name
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "config.yaml").write_text(config, encoding="utf-8")
    for language in languages:
        write_post(
            source,
            f"projects/{name}/{language}.md",
            f"{name} {language}",
        )


def home_items(page_html: str, css_class: str) -> list[str]:
    marker = f'<section class="{css_class}">'
    if marker not in page_html:
        return []
    section = page_html.split(marker, 1)[1].split("</section>", 1)[0]
    return re.findall(r"<li>.*?</li>", section, re.DOTALL)


def home_links(page_html: str, css_class: str) -> list[tuple[str, str]]:
    return [
        (
            item_href,
            html.unescape(item_title),
        )
        for item_href, item_title in (
            re.search(
                r'<li><a href="([^"]+)"[^>]*>([^<]+)</a>',
                item,
            ).groups()
            for item in home_items(page_html, css_class)
        )
    ]


class LanguageFallbackHomepageTests(unittest.TestCase):
    def test_article_homepages_use_logical_posts_and_fallback_variants(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_i18n_config(project)
            write_structure(
                project,
                "  blog:\n"
                "    type: article\n",
            )
            write_post(source, "blog/a/ko.md", "한국어 A", mtime=100)
            write_post(source, "blog/b/en.md", "English B", mtime=200)
            write_post(source, "blog/common/ko.md", "공통 C", mtime=300)
            write_post(
                source,
                "blog/common/en.md",
                "Shared C",
                mtime=300,
            )

            SiteGenerator.generate(source, output)

            for language in ("ko", "en", "jp"):
                self.assertTrue(
                    (
                        output / language / "blog" / "index.html"
                    ).is_file()
                )

            ko_home = (
                output / "ko" / "blog" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertEqual(
                home_links(ko_home, "recent-posts"),
                [
                    ("common/index.html", "공통 C"),
                    ("../../en/blog/b/index.html", "English B"),
                    ("a/index.html", "한국어 A"),
                ],
            )
            ko_b = home_items(ko_home, "recent-posts")[1]
            self.assertIn(
                'lang="en" hreflang="en"',
                ko_b,
            )
            self.assertIn(
                'title="Not available in ko; showing en"',
                ko_b,
            )
            self.assertIn(">EN</span>", ko_b)
            self.assertNotIn("language-badge", home_items(
                ko_home, "recent-posts"
            )[0])

            en_home = (
                output / "en" / "blog" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertEqual(
                home_links(en_home, "recent-posts"),
                [
                    ("common/index.html", "Shared C"),
                    ("b/index.html", "English B"),
                    ("../../ko/blog/a/index.html", "한국어 A"),
                ],
            )
            self.assertEqual(en_home.count("Shared C"), 1)
            self.assertNotIn("공통 C", en_home)
            en_a = home_items(en_home, "recent-posts")[2]
            self.assertIn(">KO</span>", en_a)
            self.assertIn(
                'title="Not available in en; showing ko"',
                en_a,
            )

            jp_home = (
                output / "jp" / "blog" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertEqual(
                home_links(jp_home, "recent-posts")[0],
                ("../../ko/blog/common/index.html", "공통 C"),
            )
            self.assertNotIn("Shared C", jp_home)

    def test_recent_and_cover_include_all_logical_posts(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_i18n_config(project, languages=("ko", "en"))
            write_structure(
                project,
                "  blog:\n"
                "    type: article\n",
            )
            write_post(source, "blog/b/en.md", "B", mtime=100)
            write_post(
                source,
                "blog/a/ko.md",
                "A",
                "[[blog/b]]",
                mtime=200,
            )
            write_post(
                source,
                "blog/c/ko.md",
                "C",
                "[[blog/b]]",
                mtime=300,
            )
            write_post(
                source,
                "blog/d/ko.md",
                "D",
                "[[blog/b]]",
                mtime=400,
            )

            SiteGenerator.generate(source, output)

            ko_home = (
                output / "ko" / "blog" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertEqual(
                home_links(ko_home, "recent-posts"),
                [
                    ("d/index.html", "D"),
                    ("c/index.html", "C"),
                    ("a/index.html", "A"),
                ],
            )
            self.assertEqual(
                home_links(ko_home, "cover-posts"),
                [("../../en/blog/b/index.html", "B")],
            )
            self.assertIn(
                ">EN</span>",
                home_items(ko_home, "cover-posts")[0],
            )

            en_home = (
                output / "en" / "blog" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertEqual(
                home_links(en_home, "recent-posts"),
                [
                    ("../../ko/blog/d/index.html", "D"),
                    ("../../ko/blog/c/index.html", "C"),
                    ("../../ko/blog/a/index.html", "A"),
                ],
            )
            en_recent = home_items(en_home, "recent-posts")
            self.assertTrue(
                all(">KO</span>" in item for item in en_recent)
            )
            self.assertEqual(
                home_links(en_home, "cover-posts"),
                [("b/index.html", "B")],
            )
            self.assertNotIn(
                "language-badge",
                home_items(en_home, "cover-posts")[0],
            )

    def test_virtual_cover_uses_language_fallback_variant(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_i18n_config(project)
            write_structure(
                project,
                "  blog:\n"
                "    type: article\n",
            )
            for name, language, mtime in (
                ("a", "ko", 100),
                ("b", "ko", 200),
                ("c", "en", 300),
                ("d", "en", 400),
            ):
                write_post(
                    source,
                    f"blog/{name}/{language}.md",
                    name.upper(),
                    "[[missing]]",
                    mtime=mtime,
                )

            SiteGenerator.generate(source, output)

            jp_home = (
                output / "jp" / "blog" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertEqual(
                home_links(jp_home, "cover-posts"),
                [("../../ko/missing/index.html", "missing")],
            )
            self.assertIn(
                ">KO</span>",
                home_items(jp_home, "cover-posts")[0],
            )

            en_home = (
                output / "en" / "blog" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertEqual(
                home_links(en_home, "cover-posts"),
                [("../missing/index.html", "missing")],
            )
            self.assertNotIn(
                "language-badge",
                home_items(en_home, "cover-posts")[0],
            )

    def test_recent_and_cover_order_are_shared_across_language_homes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_i18n_config(project)
            write_structure(
                project,
                "  blog:\n"
                "    type: article\n",
            )
            for name, ko_time, en_time, body in (
                ("a", 200, 300, "[[blog/b]]"),
                ("b", 400, 100, ""),
                ("c", 300, 200, "[[blog/b]]"),
                ("d", 500, 500, "[[blog/b]]"),
            ):
                write_post(
                    source,
                    f"blog/{name}/ko.md",
                    name.upper(),
                    body,
                    mtime=ko_time,
                )
                write_post(
                    source,
                    f"blog/{name}/en.md",
                    name.upper(),
                    body,
                    mtime=en_time,
                )

            SiteGenerator.generate(source, output)

            for language in ("ko", "en", "jp"):
                home = (
                    output / language / "blog" / "index.html"
                ).read_text(encoding="utf-8")
                self.assertEqual(
                    [
                        title
                        for _, title in home_links(home, "recent-posts")
                    ],
                    ["D", "A", "C"],
                )
                self.assertEqual(
                    [
                        title
                        for _, title in home_links(home, "cover-posts")
                    ],
                    ["B"],
                )

    def test_project_homepages_include_fallback_projects(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_i18n_config(project)
            write_structure(
                project,
                "  projects:\n"
                "    type: project\n",
            )
            write_project(
                source,
                "ko-only",
                config=(
                    "status: active\n"
                    "tags:\n"
                    "  ko: [파이썬]\n"
                    "  en: [python]\n"
                    "description:\n"
                    "  ko: 관리 중\n"
                    "  en: Actively managed\n"
                ),
            )
            write_project(
                source,
                "shared",
                languages=("ko", "en"),
                config="status: complete\n",
            )
            write_project(source, "unfiled", config="{}\n")

            result = SiteGenerator.generate(source, output)

            for language in ("ko", "en", "jp"):
                self.assertTrue(
                    (
                        output / language / "projects" / "index.html"
                    ).is_file()
                )

            en_home = (
                output / "en" / "projects" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn(
                'href="../../ko/projects/ko-only/index.html"',
                en_home,
            )
            self.assertIn(">ko-only ko</a>", en_home)
            self.assertIn(">KO</span>", en_home)
            self.assertIn(
                'title="Not available in en; showing ko"',
                en_home,
            )
            self.assertIn("Actively managed", en_home)
            self.assertIn(">python</li>", en_home)
            self.assertIn(">shared en</a>", en_home)
            self.assertNotIn(">shared ko</a>", en_home)

            ko_home = (
                output / "ko" / "projects" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn(">shared ko</a>", ko_home)
            self.assertNotIn(">shared en</a>", ko_home)
            self.assertNotIn("language-badge", ko_home)
            self.assertIn(">python</li>", en_home + ko_home)

            jp_home = (
                output / "jp" / "projects" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn(">shared ko</a>", jp_home)
            self.assertIn(">KO</span>", jp_home)

            missing_status_warnings = [
                warning
                for warning in result.warnings
                if "project status is missing" in warning
            ]
            self.assertEqual(len(missing_status_warnings), 1)

    def test_section_home_templates_receive_fallback_metadata(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_i18n_config(project, languages=("ko", "en"))
            write_structure(
                project,
                "  blog:\n"
                "    type: article\n"
                "  projects:\n"
                "    type: project\n",
            )
            write_post(source, "blog/b/en.md", "B", mtime=100)
            write_post(
                source,
                "blog/a/ko.md",
                "A",
                "[[blog/b]]",
                mtime=200,
            )
            write_post(
                source,
                "blog/c/ko.md",
                "C",
                "[[blog/b]]",
                mtime=300,
            )
            write_post(
                source,
                "blog/d/ko.md",
                "D",
                "[[blog/b]]",
                mtime=400,
            )
            write_project(source, "p")
            templates = project / "config" / "templates"
            templates.mkdir()
            (templates / "blog.html").write_text(
                "<!doctype html><html><body>"
                "{% for post in recent_posts %}"
                '<p class="recent" data-language="{{ post.language }}" '
                'data-requested="{{ post.requested_language }}" '
                'data-fallback="{{ post.is_language_fallback }}" '
                'data-languages="{{ post.available_languages | join(\',\') }}" '
                'data-label="{{ post.fallback_label }}">'
                "{{ post.title }}</p>"
                "{% endfor %}"
                "{% for post in cover_posts %}"
                '<p class="cover" data-language="{{ post.language }}" '
                'data-requested="{{ post.requested_language }}" '
                'data-fallback="{{ post.is_language_fallback }}" '
                'data-languages="{{ post.available_languages | join(\',\') }}" '
                'data-label="{{ post.fallback_label }}">'
                "{{ post.title }}</p>"
                "{% endfor %}"
                "</body></html>\n",
                encoding="utf-8",
            )
            (templates / "projects.html").write_text(
                "<!doctype html><html><body>"
                "{% for group in project_groups %}"
                "{% for item in group.projects %}"
                '<p class="project" data-language="{{ item.language }}" '
                'data-requested="{{ item.requested_language }}" '
                'data-fallback="{{ item.is_language_fallback }}" '
                'data-languages="{{ item.available_languages | join(\',\') }}" '
                'data-label="{{ item.fallback_label }}">'
                "{{ item.title }}</p>"
                "{% endfor %}"
                "{% endfor %}"
                "</body></html>\n",
                encoding="utf-8",
            )

            SiteGenerator.generate(source, output)

            ko_blog = (
                output / "ko" / "blog" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn(
                '<p class="cover" data-language="en" '
                'data-requested="ko" data-fallback="True" '
                'data-languages="en" '
                'data-label="Not available in ko; showing en">B</p>',
                ko_blog,
            )

            en_blog = (
                output / "en" / "blog" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn(
                '<p class="recent" data-language="ko" '
                'data-requested="en" data-fallback="True" '
                'data-languages="ko" '
                'data-label="Not available in en; showing ko">D</p>',
                en_blog,
            )

            ko_projects = (
                output / "ko" / "projects" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn(
                '<p class="project" data-language="ko" '
                'data-requested="ko" data-fallback="False" '
                'data-languages="ko" data-label="">p ko</p>',
                ko_projects,
            )

            en_projects = (
                output / "en" / "projects" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn(
                '<p class="project" data-language="ko" '
                'data-requested="en" data-fallback="True" '
                'data-languages="ko" '
                'data-label="Not available in en; showing ko">p ko</p>',
                en_projects,
            )

    def test_cross_language_inlinks_show_source_language_badge(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_i18n_config(
                project,
                languages=("ko", "en"),
                ui_strings={
                    "ko": {
                        "inlink_language": "원문 언어: {language}",
                    },
                    "en": {
                        "inlink_language": "Source language: {language}",
                    },
                },
            )
            write_structure(
                project,
                "  blog:\n"
                "    type: article\n",
            )
            write_post(source, "blog/target/ko.md", "대상")
            write_post(
                source,
                "blog/ko-source/ko.md",
                "한국어 출처",
                "[[blog/target]]",
            )
            write_post(
                source,
                "blog/en-source/en.md",
                "English Source",
                "[[blog/target]]",
            )

            SiteGenerator.generate(source, output)

            target_html = (
                output / "ko" / "blog" / "target" / "index.html"
            ).read_text(encoding="utf-8")
            inlinks = target_html.split(
                '<section class="inlinks">', 1
            )[1].split("</section>", 1)[0]
            items = re.findall(r"<li>.*?</li>", inlinks, re.DOTALL)
            english_item = next(
                item
                for item in items
                if "English Source" in item
            )
            korean_item = next(
                item
                for item in items
                if "한국어 출처" in item
            )
            self.assertIn(
                '<span class="language-badge" lang="en" '
                'title="원문 언어: en" aria-label="원문 언어: en">'
                "EN</span>",
                english_item,
            )
            self.assertNotIn("language-badge", korean_item)


if __name__ == "__main__":
    unittest.main()
