import html
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from ieum.generator import SiteGenerator


def write_structure(project: Path, sections: str) -> None:
    config = project / "config"
    config.mkdir(parents=True, exist_ok=True)
    (config / "structure.yaml").write_text(
        sections,
        encoding="utf-8",
    )


def write_post(
    source: Path,
    relative_path: str,
    title: str,
    body: str = "",
) -> Path:
    path = source / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    content = f"# {title}\n"
    if body:
        content += f"\n{body}\n"
    path.write_text(content, encoding="utf-8")
    return path


def set_mtime(path: Path, timestamp: int) -> None:
    os.utime(path, (timestamp, timestamp))


def section_links(page_html: str, css_class: str) -> list[tuple[str, str]]:
    marker = f'<section class="{css_class}">'
    if marker not in page_html:
        return []
    section = page_html.split(marker, 1)[1].split("</section>", 1)[0]
    return [
        (html.unescape(label), href)
        for href, label in re.findall(
            r'<li><a href="([^"]+)">([^<]+)</a></li>',
            section,
        )
    ]


def inlink_titles(page_html: str) -> list[str]:
    return [label for label, _ in section_links(page_html, "inlinks")]


class GeneratedSectionHomeTests(unittest.TestCase):
    def test_recent_three_and_minimum_cover_are_independent(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_structure(
                project,
                "sections:\n"
                "  blog:\n"
                "    type: article\n",
            )

            a = write_post(source, "blog/a.md", "A", "[[blog/b]]")
            b = write_post(source, "blog/b.md", "B")
            c = write_post(source, "blog/c.md", "C", "[[blog/b]]")
            d = write_post(source, "blog/d.md", "D", "[[blog/b]]")
            e = write_post(source, "blog/e.md", "E", "[[blog/b]]")
            for path, timestamp in [
                (b, 50),
                (a, 100),
                (c, 300),
                (d, 400),
                (e, 500),
            ]:
                set_mtime(path, timestamp)

            SiteGenerator.generate(source, output)

            home = (output / "blog" / "index.html").read_text(
                encoding="utf-8"
            )
            recent = section_links(home, "recent-posts")
            cover = section_links(home, "cover-posts")

            self.assertEqual(
                [title for title, _ in recent],
                ["E", "D", "C"],
            )
            self.assertEqual(cover, [("B", "b/index.html")])
            self.assertIn(
                '<section class="cover-posts">\n'
                "<h2>More posts</h2>",
                home,
            )

            b_html = (output / "blog" / "b" / "index.html").read_text(
                encoding="utf-8"
            )
            self.assertEqual(
                inlink_titles(b_html),
                ["A", "C", "D", "E"],
            )
            for page_name in ("a", "c", "d", "e"):
                page_html = (
                    output / "blog" / page_name / "index.html"
                ).read_text(encoding="utf-8")
                self.assertEqual(inlink_titles(page_html), [])

    def test_virtual_post_can_be_cover_without_being_required(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_structure(
                project,
                "sections:\n"
                "  blog:\n"
                "    type: article\n",
            )
            write_post(source, "blog/a.md", "A", "[[blog/missing]]")
            write_post(source, "blog/b.md", "B", "[[blog/missing]]")

            SiteGenerator.generate(source, output)

            home = (output / "blog" / "index.html").read_text(
                encoding="utf-8"
            )
            self.assertEqual(
                section_links(home, "cover-posts"),
                [("blog/missing", "missing/index.html")],
            )
            virtual_html = (
                output / "blog" / "missing" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertEqual(
                inlink_titles(virtual_html),
                ["A", "B"],
            )

    def test_virtual_post_is_not_forced_into_cover(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_structure(
                project,
                "sections:\n"
                "  blog:\n"
                "    type: article\n",
            )
            write_post(source, "blog/a.md", "A", "[[blog/missing]]")
            write_post(source, "blog/b.md", "B")

            SiteGenerator.generate(source, output)

            home = (output / "blog" / "index.html").read_text(
                encoding="utf-8"
            )
            self.assertEqual(
                section_links(home, "cover-posts"),
                [],
            )
            virtual_html = (
                output / "blog" / "missing" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertEqual(
                inlink_titles(virtual_html),
                ["A"],
            )

    def test_virtual_candidate_outside_section_path_can_cover_posts(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_structure(
                project,
                "sections:\n"
                "  blog:\n"
                "    type: article\n",
            )
            write_post(source, "blog/a.md", "A", "[[책]]")
            write_post(source, "blog/b.md", "B", "[[책]]")

            SiteGenerator.generate(source, output)

            home = (output / "blog" / "index.html").read_text(
                encoding="utf-8"
            )
            self.assertEqual(
                section_links(home, "cover-posts"),
                [("책", "../책/index.html")],
            )
            virtual_html = (output / "책" / "index.html").read_text(
                encoding="utf-8"
            )
            self.assertEqual(
                inlink_titles(virtual_html),
                ["A", "B"],
            )

    def test_hybrid_markdown_home_inserts_generated_blocks(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_structure(
                project,
                "sections:\n"
                "  blog:\n"
                "    type: article\n",
            )
            write_post(source, "blog/post.md", "Post")
            manual = source / "blog" / "home" / "index.md"
            manual.parent.mkdir(parents=True)
            manual.write_text(
                "# Custom Blog\n"
                "\n"
                "Custom introduction.\n"
                "\n"
                "<!-- ieum:recent-posts -->\n",
                encoding="utf-8",
            )

            SiteGenerator.generate(source, output)

            home = (output / "blog" / "index.html").read_text(
                encoding="utf-8"
            )
            self.assertIn("Custom introduction.", home)
            self.assertIn("<h1>Custom Blog</h1>", home)
            self.assertEqual(
                section_links(home, "recent-posts"),
                [("Post", "post/index.html")],
            )
            self.assertLess(
                home.index("Custom introduction."),
                home.index("Recent posts"),
            )

    def test_hybrid_html_home_injects_before_body_end(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_structure(
                project,
                "sections:\n"
                "  blog:\n"
                "    type: article\n",
            )
            write_post(source, "blog/post.md", "Post")
            manual = source / "blog" / "home" / "index.html"
            manual.parent.mkdir(parents=True)
            manual.write_text(
                "<!doctype html><html><body>"
                "<main>CUSTOM HTML</main>"
                "</body></html>\n",
                encoding="utf-8",
            )

            SiteGenerator.generate(source, output)

            home = (output / "blog" / "index.html").read_text(
                encoding="utf-8"
            )
            self.assertIn("<main>CUSTOM HTML</main>", home)
            self.assertIn("Recent posts", home)
            self.assertLess(
                home.index("Recent posts"),
                home.index("</body>"),
            )

    def test_section_home_url_is_available_in_templates(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_structure(
                project,
                "sections:\n"
                "  blog:\n"
                "    type: article\n",
            )
            templates = project / "config" / "templates"
            templates.mkdir(parents=True)
            (templates / "blog.html").write_text(
                '<html lang="{{ lang }}">'
                '<body data-home="{{ section_home_url or \'\' }}">'
                "<h1>{{ title }}</h1>{{ content }}{{ inlinks }}"
                "</body></html>",
                encoding="utf-8",
            )
            write_post(source, "blog/post.md", "Post")

            SiteGenerator.generate(source, output)

            post_html = (
                output / "blog" / "post" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn('data-home="../index.html"', post_html)


@unittest.skipUnless(shutil.which("git"), "git is required")
class RecentGitDateTests(unittest.TestCase):
    def test_recent_three_use_git_published_timestamps(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_structure(
                project,
                "sections:\n"
                "  blog:\n"
                "    type: article\n",
            )
            subprocess.run(
                ["git", "init", "-q", str(project)],
                check=True,
            )
            subprocess.run(
                ["git", "-C", str(project), "config", "user.name", "Test"],
                check=True,
            )
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(project),
                    "config",
                    "user.email",
                    "test@example.com",
                ],
                check=True,
            )
            subprocess.run(
                ["git", "-C", str(project), "add", "config/structure.yaml"],
                check=True,
            )
            subprocess.run(
                ["git", "-C", str(project), "commit", "-q", "-m", "config"],
                check=True,
                env={
                    **os.environ,
                    "GIT_AUTHOR_DATE": "2019-01-01T00:00:00Z",
                    "GIT_COMMITTER_DATE": "2019-01-01T00:00:00Z",
                },
            )

            dates = {
                "a": "2020-01-01T00:00:00Z",
                "b": "2021-01-01T00:00:00Z",
                "c": "2022-01-01T00:00:00Z",
                "d": "2023-01-01T00:00:00Z",
            }
            for name in ("a", "d", "b", "c"):
                write_post(source, f"blog/{name}.md", name.upper())
                subprocess.run(
                    ["git", "-C", str(project), "add", f"content/blog/{name}.md"],
                    check=True,
                )
                subprocess.run(
                    [
                        "git",
                        "-C",
                        str(project),
                        "commit",
                        "-q",
                        "-m",
                        name,
                    ],
                    check=True,
                    env={
                        **os.environ,
                        "GIT_AUTHOR_DATE": dates[name],
                        "GIT_COMMITTER_DATE": dates[name],
                    },
                )

            SiteGenerator.generate(source, output)

            home = (output / "blog" / "index.html").read_text(
                encoding="utf-8"
            )
            self.assertEqual(
                [title for title, _ in section_links(home, "recent-posts")],
                ["D", "C", "B"],
            )


if __name__ == "__main__":
    unittest.main()
