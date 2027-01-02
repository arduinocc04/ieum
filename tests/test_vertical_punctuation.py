import tempfile
import unittest
from pathlib import Path

from ieum.generator import SiteGenerator


SOURCE = (
    '# "제목" 읽고..\n\n'
    '그는 "좋다."라고 말했다. 정말? (p.362)과 `"코드."`를 남겼다.. '
    "첫째, 둘째. '작은' 인용.\n\n"
    '> "인용"입니다.\n\n'
    "| 항목 | 값 |\n"
    "| --- | --- |\n"
    '| "표" | 1.5 |\n\n'
    "대시 — 물결 ~, 각괄호 《책》, 대괄호 [메모], 말줄임 …… 끝.\n"
)


def write_i18n_config(project: Path) -> None:
    config = project / "config"
    config.mkdir(parents=True, exist_ok=True)
    (config / "i18n.yaml").write_text(
        "default: ko\n"
        "languages:\n"
        "  ko: {}\n"
        "  en: {}\n",
        encoding="utf-8",
    )
    (config / "structure.yaml").write_text(
        "sections:\n"
        "  blog:\n"
        "    type: article\n",
        encoding="utf-8",
    )


class VerticalKoreanPunctuationTests(unittest.TestCase):
    def test_normalizes_only_vertical_korean_markdown(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_i18n_config(project)

            vertical = source / "blog" / "vertical"
            horizontal = source / "blog" / "horizontal"
            vertical.mkdir(parents=True)
            horizontal.mkdir(parents=True)
            (vertical / "ko.md").write_text(
                "---\nwriting_mode: vertical-rl\n---\n" + SOURCE,
                encoding="utf-8",
            )
            (horizontal / "ko.md").write_text(SOURCE, encoding="utf-8")
            horizontal_en = source / "blog" / "horizontal-en"
            horizontal_en.mkdir(parents=True)
            (horizontal_en / "en.md").write_text(SOURCE, encoding="utf-8")

            SiteGenerator.generate(source, output)

            vertical_html = (
                output / "ko" / "blog" / "vertical" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn(
                "<h1>『제목』 읽고⋮</h1>",
                vertical_html,
            )
            self.assertIn(
                "그는 『좋다。』라고 말했다。 정말？ "
                "︵p.362︶과 <code>&quot;코드.&quot;</code>를 "
                "남겼다⋮ 첫째、 둘째。 「작은」 인용。",
                vertical_html,
            )
            self.assertIn(
                "<blockquote>\n<p>『인용』입니다。</p>\n</blockquote>",
                vertical_html,
            )
            self.assertIn("<td>『표』</td>", vertical_html)
            self.assertIn("<td>1.5</td>", vertical_html)
            self.assertIn(
                "대시 ｜ 물결 ⌇、 각괄호 ︽책︾、 "
                "대괄호 ︹메모︺、 말줄임 ⋮⋮ 끝。",
                vertical_html,
            )

            horizontal_html = (
                output / "ko" / "blog" / "horizontal" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn("<h1>&quot;제목&quot; 읽고..</h1>", horizontal_html)
            self.assertIn("&quot;좋다.&quot;라고", horizontal_html)

            en_html = (
                output
                / "en"
                / "blog"
                / "horizontal-en"
                / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn("<h1>&quot;제목&quot; 읽고..</h1>", en_html)
            self.assertIn("&quot;좋다.&quot;라고", en_html)


if __name__ == "__main__":
    unittest.main()
