import tempfile
import unittest
from pathlib import Path

from ieum.generator import SiteGenerator
from ieum.generator.site import _extract_latex_title
from ieum.parser import MetadataError


class MarkdownTitleTests(unittest.TestCase):
    @staticmethod
    def _generate(content: str):
        temp_dir = tempfile.TemporaryDirectory()
        root = Path(temp_dir.name)
        source = root / "source"
        source.mkdir()
        (source / "post.md").write_text(content, encoding="utf-8")
        result = SiteGenerator.generate(source, root / "output")
        page = (root / "output" / "post" / "index.html").read_text(
            encoding="utf-8"
        )
        return temp_dir, result, page

    def test_extracts_first_h1_as_plain_text_and_removes_it(self):
        temp_dir, result, page = self._generate(
            "# **Hello** `world`\n\nBody text.\n"
        )
        try:
            self.assertEqual(result.posts[0].title, "Hello world")
            self.assertEqual(page.count("<h1"), 1)
            self.assertIn("<h1>Hello world</h1>", page)
            self.assertIn("<p>Body text.</p>", page)
            self.assertNotIn("**Hello**", page)
        finally:
            temp_dir.cleanup()

    def test_ignores_h1_inside_code_fence(self):
        temp_dir, result, page = self._generate(
            "```md\n"
            "# Not the title\n"
            "```\n"
            "\n"
            "# Real Title\n"
            "\n"
            "Body.\n"
        )
        try:
            self.assertEqual(result.posts[0].title, "Real Title")
            self.assertEqual(page.count("<h1"), 1)
            self.assertIn("<h1>Real Title</h1>", page)
            self.assertIn("# Not the title", page)
        finally:
            temp_dir.cleanup()

    def test_title_heading_references_are_not_rendered(self):
        temp_dir, result, page = self._generate(
            "# [[missing|Title Label]]\n\nBody.\n"
        )
        try:
            self.assertEqual(result.posts[0].title, "Title Label")
            self.assertEqual(result.virtual_pages, [])
            self.assertIn("<h1>Title Label</h1>", page)
            self.assertNotIn("missing/index.html", page)
        finally:
            temp_dir.cleanup()

    def test_missing_h1_is_an_error(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            source.mkdir()
            post = source / "post.md"
            post.write_text("No heading here.\n", encoding="utf-8")

            with self.assertRaisesRegex(
                MetadataError,
                "expected a level-1 Markdown heading",
            ):
                SiteGenerator.generate(source, root / "output")


class LatexTitleTests(unittest.TestCase):
    def test_extracts_and_plain_text_converts_title(self):
        source = (
            "\\documentclass{article}\n"
            "\\title[Short]{Sample \\LaTeX{} \\textbf{Document}}\n"
        )

        self.assertEqual(
            _extract_latex_title(source, Path("post.tex")),
            "Sample LaTeX Document",
        )

    def test_supports_multiline_and_nested_title_braces(self):
        source = (
            "\\documentclass{article}\n"
            "\\title{A {nested} title\n"
            "over two lines}\n"
        )

        self.assertEqual(
            _extract_latex_title(source, Path("post.tex")),
            "A nested title over two lines",
        )

    def test_ignores_commented_title(self):
        source = (
            "\\documentclass{article}\n"
            "% \\title{Commented out}\n"
        )

        with self.assertRaisesRegex(MetadataError, "missing LaTeX title"):
            _extract_latex_title(source, Path("post.tex"))


if __name__ == "__main__":
    unittest.main()
