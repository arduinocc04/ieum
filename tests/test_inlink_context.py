import html
import re
import tempfile
import unittest
from pathlib import Path

from ieum.generator import SiteGenerator


def contexts(page_html: str) -> list[str]:
    return [
        html.unescape(context)
        for context in re.findall(
            r'<blockquote class="inlink-context">(.*?)</blockquote>',
            page_html,
            re.DOTALL,
        )
    ]


class InlinkSentenceContextTests(unittest.TestCase):
    def test_inlinks_show_deduplicated_mention_sentences(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            output = root / "output"
            blog = source / "blog"
            blog.mkdir(parents=True)
            (blog / "target.md").write_text("# Target\n", encoding="utf-8")
            (blog / "source.md").write_text(
                "# Source\n"
                "\n"
                "First sentence mentions [[blog/target]] here. "
                "Second sentence has [[blog/target|Target]] again.\n"
                "\n"
                "Third paragraph repeats [[blog/target]] and "
                "[[blog/target|Target]].\n"
                "\n"
                "A **formatted** mention [[blog/target]] & more.\n",
                encoding="utf-8",
            )

            SiteGenerator.generate(source, output)

            target_html = (
                output / "blog" / "target" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertEqual(
                contexts(target_html),
                [
                    "First sentence mentions <strong>blog/target</strong> here.",
                    "Second sentence has <strong>Target</strong> again.",
                    "Third paragraph repeats <strong>blog/target</strong> "
                    "and <strong>Target</strong>.",
                    "A formatted mention <strong>blog/target</strong> "
                    "& more.",
                ],
            )
            self.assertIn("&amp; more.", target_html)

    def test_korean_sentence_boundaries_are_supported(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            output = root / "output"
            blog = source / "blog"
            blog.mkdir(parents=True)
            (blog / "target.md").write_text("# 대상\n", encoding="utf-8")
            (blog / "source.md").write_text(
                "# 출처\n"
                "\n"
                "앞 문장입니다. [[blog/target]]를 언급합니다! 다음 문장입니다.\n",
                encoding="utf-8",
            )

            SiteGenerator.generate(source, output)

            target_html = (
                output / "blog" / "target" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertEqual(
                contexts(target_html),
                ["<strong>blog/target</strong>를 언급합니다!"],
            )


if __name__ == "__main__":
    unittest.main()
