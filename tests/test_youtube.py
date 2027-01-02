import tempfile
import unittest
from pathlib import Path

from ieum.generator import SiteGenerator
from ieum.generator.youtube import parse_youtube_url


class YouTubeUrlTests(unittest.TestCase):
    def test_parses_supported_youtube_url_forms(self):
        cases = {
            "https://www.youtube.com/watch?v=5QYVQhVd_-M": (
                "5QYVQhVd_-M",
                0,
            ),
            "https://youtu.be/Y1mi8Usy1zA?si=abc&t=232": (
                "Y1mi8Usy1zA",
                232,
            ),
            "https://youtube.com/shorts/abcdefghijk": (
                "abcdefghijk",
                0,
            ),
            "https://www.youtube.com/embed/abcdefghijk?start=1m30s": (
                "abcdefghijk",
                90,
            ),
        }
        for url, expected in cases.items():
            with self.subTest(url=url):
                self.assertEqual(parse_youtube_url(url), expected)

    def test_rejects_non_youtube_and_invalid_ids(self):
        self.assertIsNone(
            parse_youtube_url("https://example.com/watch?v=abcdefghijk")
        )
        self.assertIsNone(
            parse_youtube_url("https://youtu.be/short")
        )


class YouTubeMarkdownTests(unittest.TestCase):
    def test_bare_youtube_urls_are_embedded(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            output = root / "output"
            source.mkdir()
            (source / "post.md").write_text(
                "# Videos\n"
                "\n"
                "https://www.youtube.com/watch?v=5QYVQhVd_-M\n"
                "\n"
                "https://youtu.be/Y1mi8Usy1zA?si=abc&t=232\n"
                "\n"
                "https://youtube.com/shorts/abcdefghijk\n",
                encoding="utf-8",
            )

            SiteGenerator.generate(source, output)

            html = (output / "post" / "index.html").read_text(
                encoding="utf-8"
            )
            self.assertEqual(html.count("<iframe"), 3)
            self.assertIn(
                "https://www.youtube.com/embed/5QYVQhVd_-M",
                html,
            )
            self.assertIn(
                "https://www.youtube.com/embed/Y1mi8Usy1zA?start=232",
                html,
            )
            self.assertIn(
                "https://www.youtube.com/embed/abcdefghijk",
                html,
            )
            self.assertIn('class="youtube-embed"', html)

    def test_code_and_explicit_links_are_not_embedded(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            output = root / "output"
            source.mkdir()
            (source / "post.md").write_text(
                "# Videos\n"
                "\n"
                "`https://youtu.be/codeonly123`\n"
                "\n"
                "[watch](https://www.youtube.com/watch?v=linkonly123)\n",
                encoding="utf-8",
            )

            SiteGenerator.generate(source, output)

            html = (output / "post" / "index.html").read_text(
                encoding="utf-8"
            )
            self.assertNotIn("<iframe", html)
            self.assertIn("https://youtu.be/codeonly123", html)
            self.assertIn(
                '<a href="https://www.youtube.com/watch?v=linkonly123">'
                "watch</a>",
                html,
            )


if __name__ == "__main__":
    unittest.main()
