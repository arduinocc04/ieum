import tempfile
import unittest
from pathlib import Path

from ieum.generator import SiteGenerator
from ieum.generator.references import (
    TokenStore,
    create_markdown_parser,
    parse_markdown_with_references,
    render_markdown_tokens,
)


def render_markdown(source: str) -> str:
    markdown = create_markdown_parser()
    tokens, _ = parse_markdown_with_references(markdown, source)
    return render_markdown_tokens(
        markdown,
        tokens,
        TokenStore(),
        "test",
    )


class RubyMarkdownTests(unittest.TestCase):
    def test_braced_ruby_syntax_renders_ruby_html(self):
        rendered = render_markdown(
            "これは {漢字|かんじ} と "
            "{東京 タワー|とうきょう たわー} です。\n"
        )

        self.assertIn(
            "<p>これは <ruby>漢字<rt>かんじ</rt></ruby> と "
            "<ruby>東京 タワー<rt>とうきょう たわー</rt></ruby> "
            "です。</p>",
            rendered,
        )

    def test_ruby_escapes_html_and_ignores_invalid_or_literal_contexts(self):
        rendered = render_markdown(
            "`{code|ruby}`\n\n"
            "$x|y$\n\n"
            "{missing}\n\n"
            "{|reading}\n\n"
            "{base|}\n\n"
            "{base|one|two}\n\n"
            "\\{escaped|ruby}\n\n"
            "{<A&B>|<reading>}\n"
        )

        self.assertNotIn("<ruby>code", rendered)
        self.assertNotIn("<ruby>x", rendered)
        self.assertIn("{missing}", rendered)
        self.assertIn("{|reading}", rendered)
        self.assertIn("{base|}", rendered)
        self.assertIn("{base|one|two}", rendered)
        self.assertIn("{escaped|ruby}", rendered)
        self.assertIn(
            "<ruby>&lt;A&amp;B&gt;"
            "<rt>&lt;reading&gt;</rt></ruby>",
            rendered,
        )

    def test_ruby_syntax_works_in_table_cells_with_escaped_pipe(self):
        rendered = render_markdown(
            "| Word | Note |\n"
            "| --- | --- |\n"
            "| {漢字\\|かんじ} | x |\n"
        )

        self.assertIn(
            "<td><ruby>漢字<rt>かんじ</rt></ruby></td>",
            rendered,
        )

    def test_generator_uses_base_text_for_titles_headings_and_inlinks(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            output = root / "output"
            blog = source / "blog"
            blog.mkdir(parents=True)
            (blog / "target.md").write_text(
                "# Target\n\nTarget body.\n",
                encoding="utf-8",
            )
            (blog / "source.md").write_text(
                "# {漢字|かんじ}\n"
                "\n"
                "## {見出し|みだし}\n"
                "\n"
                "これは {漢字|かんじ} と [[blog/target]] の文です。\n",
                encoding="utf-8",
            )

            SiteGenerator.generate(source, output)

            source_html = (
                output / "blog" / "source" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn("<title>漢字</title>", source_html)
            self.assertIn(
                "<h1><ruby>漢字<rt>かんじ</rt></ruby></h1>",
                source_html,
            )
            self.assertIn(
                '<h2 id="見出し"><ruby>見出し<rt>みだし</rt></ruby></h2>',
                source_html,
            )
            self.assertIn(
                "<ruby>漢字<rt>かんじ</rt></ruby>",
                source_html,
            )

            target_html = (
                output / "blog" / "target" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn(
                '<blockquote class="inlink-context">'
                "これは 漢字 と <strong>blog/target</strong> "
                "の文です。</blockquote>",
                target_html,
            )
            self.assertNotIn("かんじ", target_html)

    def test_template_can_render_ruby_title_html_inside_h1(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            output = root / "output"
            templates = root / "config" / "templates"
            templates.mkdir(parents=True)
            (templates / "default.html").write_text(
                "<!doctype html><html><head>"
                "<title>{{ title }}</title></head><body>"
                "<h1>{{ title_html }}</h1>"
                "{{ content }}"
                "</body></html>\n",
                encoding="utf-8",
            )
            source.mkdir()
            (source / "post.md").write_text(
                "# {曺|チョウ}ダニエル\n\n本文。\n",
                encoding="utf-8",
            )

            result = SiteGenerator.generate(source, output)

            page = (output / "post" / "index.html").read_text(
                encoding="utf-8"
            )
            self.assertEqual(result.posts[0].title, "曺ダニエル")
            self.assertIn("<title>曺ダニエル</title>", page)
            self.assertIn(
                "<h1><ruby>曺<rt>チョウ</rt></ruby>ダニエル</h1>",
                page,
            )


if __name__ == "__main__":
    unittest.main()
