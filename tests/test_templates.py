from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from ieum.generator import GeneratorError, SiteGenerator


BLOG_TEMPLATE = """<!doctype html>
<html lang="{{ lang }}" data-section="{{ section }}" data-page="{{ page_id }}"
      data-logical="{{ logical_id }}" data-virtual="{{ is_virtual }}">
<head>
  <title>{{ title }}</title>
  <meta name="description" content="{{ description }}">
</head>
<body>
  <h1 class="custom">{{ title }}</h1>
  <main>{{ content }}</main>
  <aside>{{ inlinks }}</aside>
</body>
</html>
"""


DEFAULT_TEMPLATE = """<!doctype html>
<html lang="{{ lang }}" data-template="default">
<body>
  <h1>{{ title }}</h1>
  {{ content }}
  {{ inlinks }}
</body>
</html>
"""


def write_template(root: Path, name: str, content: str) -> Path:
    path = root / "config" / "templates" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def write_markdown(
    source_root: Path,
    relative_path: str,
    title: str,
    body: str,
    *,
    description: str = "",
    lang: str = "en",
) -> Path:
    path = source_root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    description_line = (
        f"description: {json.dumps(description)}\n" if description else ""
    )
    path.write_text(
        "---\n"
        f"{description_line}"
        f"lang: {lang}\n"
        "---\n\n"
        f"# {title}\n\n"
        f"{body}\n",
        encoding="utf-8",
    )
    return path


def read_page(output_root: Path, page_id: str) -> str:
    return (output_root / page_id / "index.html").read_text(encoding="utf-8")


class TemplateGenerationTests(unittest.TestCase):
    def test_section_template_default_fallback_and_context(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"

            write_template(project, "blog.html", BLOG_TEMPLATE)
            write_template(project, "default.html", DEFAULT_TEMPLATE)
            decoy = project / "templates" / "blog.html"
            decoy.parent.mkdir(parents=True)
            decoy.write_text("ROOT_TEMPLATES_MUST_NOT_BE_USED", encoding="utf-8")

            write_markdown(
                source,
                "blog/post.md",
                'Blog & "Post"',
                "## Heading\n\nHello **world**.\n\n[[projects/other]]",
                description='A "quoted" description',
            )
            write_markdown(
                source,
                "projects/other.md",
                "Other Project",
                "Project body.\n\n[[blog/post]]",
            )
            write_markdown(
                source,
                "about/about.md",
                "About",
                "About body.",
            )

            SiteGenerator.generate(source, output)

            blog_html = read_page(output, "blog/post")
            self.assertIn('<html lang="en" data-section="blog"', blog_html)
            self.assertIn('data-page="blog/post"', blog_html)
            self.assertIn('data-logical="blog/post"', blog_html)
            self.assertIn('data-virtual="False"', blog_html)
            self.assertIn(
                '<h1 class="custom">Blog &amp; &#34;Post&#34;</h1>',
                blog_html,
            )
            self.assertIn(
                '<meta name="description" '
                'content="A &#34;quoted&#34; description">',
                blog_html,
            )
            self.assertIn('<h2 id="heading">Heading</h2>', blog_html)
            self.assertIn("<strong>world</strong>", blog_html)
            self.assertIn(
                '<a href="../../projects/other/index.html">'
                "Other Project</a>",
                blog_html,
            )
            self.assertIn(
                '<aside><hr>\n<section class="inlinks">', blog_html
            )
            self.assertIn(
                '<a href="../../projects/other/index.html">'
                "Other Project</a>",
                blog_html,
            )
            self.assertIn(
                '<blockquote class="inlink-context">'
                "<strong>blog/post</strong></blockquote>",
                blog_html,
            )
            self.assertNotIn("ROOT_TEMPLATES_MUST_NOT_BE_USED", blog_html)
            self.assertNotIn("<header>\n<h1>", blog_html)

            project_html = read_page(output, "projects/other")
            self.assertIn(
                '<html lang="en" data-template="default">', project_html
            )
            self.assertIn(
                '<a href="../../blog/post/index.html">'
                "Blog &amp; &quot;Post&quot;</a>",
                project_html,
            )
            self.assertNotIn('data-section="blog"', project_html)

            about_html = read_page(output, "about/about")
            self.assertIn(
                '<html lang="en" data-template="default">', about_html
            )

    def test_jinja_inheritance_and_include(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"

            write_template(
                project,
                "base.html",
                "<html><body>{% include \"partial.html\" %}"
                "{% block main %}{% endblock %}</body></html>",
            )
            write_template(
                project,
                "partial.html",
                '<nav data-section="{{ section }}">{{ title }}</nav>',
            )
            write_template(
                project,
                "blog.html",
                '{% extends "base.html" %}'
                "{% block main %}<main>{{ content }}{{ inlinks }}</main>"
                "{% endblock %}",
            )
            write_markdown(
                source,
                "blog/post.md",
                "Inherited",
                "Body text.",
            )

            SiteGenerator.generate(source, output)

            page = read_page(output, "blog/post")
            self.assertIn(
                '<nav data-section="blog">Inherited</nav>', page
            )
            self.assertIn("<main><p>Body text.</p>", page)

    def test_template_receives_page_dates(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_template(
                project,
                "default.html",
                '<html data-published="{{ published_at }}" '
                'data-updated="{{ updated_at }}" '
                'data-published-date="{{ published_date }}" '
                'data-updated-date="{{ updated_date }}">'
                "{{ content }}</html>",
            )
            post = write_markdown(
                source,
                "blog/post.md",
                "Dated",
                "Body text.",
            )
            timestamp = 1_700_000_000
            os.utime(post, (timestamp, timestamp))

            SiteGenerator.generate(source, output)

            page = read_page(output, "blog/post")
            self.assertIn('data-published="1700000000.0"', page)
            self.assertIn('data-updated="1700000000.0"', page)
            self.assertIn('data-published-date="2023-11-14"', page)
            self.assertIn('data-updated-date="2023-11-14"', page)

    def test_section_template_is_not_selected_from_metadata(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"

            write_template(project, "blog.html", BLOG_TEMPLATE)
            write_template(
                project,
                "projects.html",
                "<html><body>WRONG TEMPLATE</body></html>",
            )
            post = source / "blog" / "post.md"
            post.parent.mkdir(parents=True)
            post.write_text(
                "---\n"
                "section: projects\n"
                "type: project\n"
                "---\n"
                "# Path wins\n"
                "\n"
                "Body.\n",
                encoding="utf-8",
            )

            result = SiteGenerator.generate(source, output)

            page = read_page(output, "blog/post")
            self.assertIn('<html lang="und"', page)
            self.assertIn('data-section="blog"', page)
            self.assertNotIn("WRONG TEMPLATE", page)
            warnings = "\n".join(result.warnings)
            self.assertIn("unknown metadata field 'section'", warnings)
            self.assertIn("unknown metadata field 'type'", warnings)

    def test_i18n_and_virtual_pages_use_section_templates(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            config = project / "config" / "i18n.yaml"
            config.parent.mkdir(parents=True, exist_ok=True)
            config.write_text(
                "default: ko\n"
                "languages:\n"
                "  ko:\n"
                '    inlinks: "참조"\n'
                "  en: {}\n",
                encoding="utf-8",
            )
            write_template(project, "blog.html", BLOG_TEMPLATE)
            write_template(project, "default.html", DEFAULT_TEMPLATE)

            source = project / "content"
            output = project / "dist"
            write_markdown(
                source,
                "blog/post/ko.md",
                "한국어 글",
                "[[blog/missing]]",
                lang="ko",
            )
            write_markdown(
                source,
                "blog/post/en.md",
                "English Post",
                "Body.",
                lang="en",
            )

            result = SiteGenerator.generate(source, output)

            ko_page = read_page(output, "ko/blog/post")
            self.assertIn('data-section="blog"', ko_page)
            self.assertIn('data-page="ko/blog/post"', ko_page)
            self.assertIn('data-logical="blog/post"', ko_page)
            self.assertIn('<html lang="ko"', ko_page)

            en_page = read_page(output, "en/blog/post")
            self.assertIn('data-section="blog"', en_page)
            self.assertIn('data-page="en/blog/post"', en_page)
            self.assertIn('<html lang="en"', en_page)

            virtual_page = read_page(output, "ko/blog/missing")
            self.assertIn('data-section="blog"', virtual_page)
            self.assertIn('data-page="ko/blog/missing"', virtual_page)
            self.assertIn('data-logical="blog/missing"', virtual_page)
            self.assertIn('data-virtual="True"', virtual_page)
            self.assertIn("<h1 class=\"custom\">blog/missing</h1>", virtual_page)
            self.assertIn("한국어 글", virtual_page)
            self.assertEqual(
                [path.relative_to(output).as_posix() for path in result.virtual_pages],
                ["ko/blog/missing/index.html"],
            )

    def test_template_without_inlinks_placeholder_excludes_them(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_template(
                project,
                "blog.html",
                "<html><body>{{ content }}</body></html>",
            )
            write_markdown(
                source, "blog/a.md", "A", "Body.\n\n[[blog/b]]"
            )
            write_markdown(source, "blog/b.md", "B", "Body.")

            SiteGenerator.generate(source, output)

            b_page = read_page(output, "blog/b")
            self.assertNotIn("Inlinks", b_page)
            self.assertNotIn('class="inlinks"', b_page)
            self.assertIn("<p>Body.</p>", b_page)

    def test_only_config_templates_are_used(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            decoy = project / "templates" / "blog.html"
            decoy.parent.mkdir(parents=True)
            decoy.write_text("DECOY_TEMPLATE", encoding="utf-8")
            write_markdown(source, "blog/post.md", "Post", "Body.")

            SiteGenerator.generate(source, output)

            page = read_page(output, "blog/post")
            self.assertNotIn("DECOY_TEMPLATE", page)
            self.assertIn("<header>\n<h1>Post</h1>\n</header>", page)

    def test_template_errors_become_generator_errors(self):
        cases = [
            ("{% if %}", "Expected an expression"),
            ("{{ missing_variable }}", "missing_variable"),
            ("{% include \"../outside.txt\" %}", "outside.txt"),
        ]
        for template_text, message in cases:
            with self.subTest(template=template_text):
                with tempfile.TemporaryDirectory() as temp_dir:
                    project = Path(temp_dir)
                    source = project / "content"
                    output = project / "dist"
                    write_template(project, "blog.html", template_text)
                    (project / "config" / "outside.txt").write_text(
                        "SECRET", encoding="utf-8"
                    )
                    write_markdown(
                        source, "blog/post.md", "Post", "Body."
                    )

                    with self.assertRaises(GeneratorError) as ctx:
                        SiteGenerator.generate(source, output)

                    error_text = str(ctx.exception)
                    self.assertIn("template error", error_text)
                    self.assertIn(
                        str(project / "config" / "templates" / "blog.html"),
                        error_text,
                    )
                    self.assertIn(message, error_text)
                    self.assertNotIn("SECRET", error_text)
                    self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
