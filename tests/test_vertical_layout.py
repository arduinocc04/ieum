import tempfile
import unittest
from pathlib import Path

from ieum.generator import SiteGenerator


SOURCE = (
    "# 24년 AI\n\n"
    "24년 12월 3월 10개 2026년 1234 AI TV UN IT KBS USA ICPC HTML CSS "
    "p.362 14.5px A학점 B형 X선 A1 4K tmi Sinchon Web `24` 안녕.\n"
)
JP_SOURCE = (
    "# 24年 AI\n\n"
    "24年 12月 3月 10個 2026年 1234 AI TV UN IT KBS USA ICPC HTML CSS "
    "p.362 14.5px A科目 B型 X線 A1 4K tmi Sinchon Web `24` こんにちは.\n"
)


def write_i18n_config(project: Path) -> None:
    config = project / "config"
    config.mkdir(parents=True, exist_ok=True)
    (config / "i18n.yaml").write_text(
        "default: ko\n"
        "languages:\n"
        "  ko: {}\n"
        "  en: {}\n"
        "  jp: {}\n",
        encoding="utf-8",
    )
    (config / "structure.yaml").write_text(
        "sections:\n"
        "  blog:\n"
        "    type: article\n",
        encoding="utf-8",
    )


class VerticalLayoutTests(unittest.TestCase):
    def test_wraps_vertical_korean_and_japanese_only(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_i18n_config(project)

            cases = [
                ("vertical-ko", "ko", "vertical-rl", SOURCE),
                (
                    "vertical-jp",
                    "jp",
                    "vertical-rl",
                    JP_SOURCE,
                ),
                ("vertical-en", "en", "vertical-rl", SOURCE),
                ("horizontal-ko", "ko", "horizontal-lr", SOURCE),
                ("horizontal-jp", "jp", "horizontal-lr", SOURCE),
            ]
            for slug, language, writing_mode, body in cases:
                directory = source / "blog" / slug
                directory.mkdir(parents=True)
                metadata = (
                    f"---\nwriting_mode: {writing_mode}\n---\n"
                    if writing_mode == "vertical-rl"
                    else ""
                )
                (directory / f"{language}.md").write_text(
                    metadata + body,
                    encoding="utf-8",
                )

            SiteGenerator.generate(source, output)

            vertical_ko = (
                output / "ko" / "blog" / "vertical-ko" / "index.html"
            ).read_text(encoding="utf-8")
            expected_fragments = [
                '<h1><span class="tcy">24</span>년 '
                '<span class="tcy">AI</span></h1>',
                '<span class="tcy">24</span>년',
                '<span class="tcy">12</span>월',
                '<span class="tcy">3</span>월',
                '<span class="tcy">10</span>개',
                "2026년",
                "1234",
                '<span class="tcy">AI</span>',
                '<span class="tcy">TV</span>',
                '<span class="tcy">UN</span>',
                '<span class="tcy">IT</span>',
                '<span class="upright">KBS</span>',
                '<span class="upright">USA</span>',
                "ICPC",
                "HTML",
                '<span class="upright">CSS</span>',
                "p.362",
                "14.5px",
                '<span class="upright">A</span>학점',
                '<span class="upright">B</span>형',
                '<span class="upright">X</span>선',
                '<span class="tcy">A1</span>',
                '<span class="tcy">4K</span>',
                "tmi",
                "Sinchon",
                "Web",
                "<code>24</code>",
                "안녕。",
            ]
            for fragment in expected_fragments:
                with self.subTest(fragment=fragment):
                    self.assertIn(fragment, vertical_ko)
            self.assertNotIn('<span class="tcy">2026</span>', vertical_ko)
            self.assertNotIn('<span class="upright">ICPC</span>', vertical_ko)
            self.assertNotIn('<span class="upright">AI</span>', vertical_ko)
            self.assertNotIn('<span class="tcy">p.362</span>', vertical_ko)

            vertical_jp = (
                output / "jp" / "blog" / "vertical-jp" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn(
                '<h1><span class="tcy">24</span>年 '
                '<span class="tcy">AI</span></h1>',
                vertical_jp,
            )
            self.assertIn('<span class="upright">KBS</span>', vertical_jp)
            self.assertIn("<code>24</code>", vertical_jp)
            self.assertIn("こんにちは.", vertical_jp)

            for language, slug in (
                ("en", "vertical-en"),
                ("ko", "horizontal-ko"),
                ("jp", "horizontal-jp"),
            ):
                with self.subTest(language=language, slug=slug):
                    page = (
                        output / language / "blog" / slug / "index.html"
                    ).read_text(encoding="utf-8")
                    self.assertNotIn('class="tcy"', page)
                    self.assertNotIn('class="upright"', page)


if __name__ == "__main__":
    unittest.main()
