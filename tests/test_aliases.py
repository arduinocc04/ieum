import tempfile
import unittest
from pathlib import Path

from ieum.generator import GeneratorError, SiteGenerator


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


def write_aliases(project: Path, content: str) -> None:
    config = project / "config"
    config.mkdir(parents=True, exist_ok=True)
    (config / "aliases.yaml").write_text(content, encoding="utf-8")


def write_markdown(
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


class AliasConfigTests(unittest.TestCase):
    def test_aliases_create_shared_logical_virtual_pages(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "source"
            output = project / "output"
            write_i18n_config(project)
            write_aliases(
                project,
                "ai:\n"
                "  ko: [인공지능, AI]\n"
                "  en: [AI, artificial intelligence]\n",
            )
            write_markdown(
                source,
                "blog/ko.md",
                "한국어 글",
                "[[인공지능]]",
            )
            write_markdown(
                source,
                "blog/en.md",
                "English Post",
                "[[AI]]",
            )

            SiteGenerator.generate(source, output)

            ko_virtual = output / "ko" / "ai" / "index.html"
            en_virtual = output / "en" / "ai" / "index.html"
            self.assertTrue(ko_virtual.is_file())
            self.assertTrue(en_virtual.is_file())
            self.assertFalse((output / "ko" / "인공지능").exists())
            self.assertFalse((output / "en" / "AI").exists())

            ko_html = ko_virtual.read_text(encoding="utf-8")
            en_html = en_virtual.read_text(encoding="utf-8")
            self.assertIn("<h1>인공지능</h1>", ko_html)
            self.assertIn("<h1>AI</h1>", en_html)

            ko_source = (
                output / "ko" / "blog" / "index.html"
            ).read_text(encoding="utf-8")
            en_source = (
                output / "en" / "blog" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn('href="../ai/index.html"', ko_source)
            self.assertIn('href="../ai/index.html"', en_source)

    def test_real_pages_win_over_aliases(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "source"
            output = project / "output"
            write_i18n_config(project)
            write_aliases(
                project,
                "ai:\n"
                "  ko: [인공지능]\n"
                "  en: [AI]\n",
            )
            write_markdown(
                source,
                "blog/asdf/ai/ko.md",
                "REAL AI",
            )
            write_markdown(
                source,
                "blog/source/en.md",
                "Source",
                "[[AI]]",
            )

            SiteGenerator.generate(source, output)

            self.assertFalse((output / "ko" / "ai").exists())
            self.assertFalse((output / "en" / "ai").exists())
            self.assertTrue(
                (output / "ko" / "blog" / "asdf" / "ai").is_dir()
            )
            source_html = (
                output / "en" / "blog" / "source" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn("ko/blog/asdf/ai/index.html", source_html)
            self.assertIn(">REAL AI</a>", source_html)

    def test_explicit_language_aliases_resolve_to_that_language(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "source"
            output = project / "output"
            write_i18n_config(project)
            write_aliases(
                project,
                "ai:\n"
                "  ko: [인공지능]\n"
                "  en: [AI]\n",
            )
            write_markdown(
                source,
                "blog/source/en.md",
                "Source",
                "[[AI/ko]] [[인공지능/en]]",
            )

            SiteGenerator.generate(source, output)

            self.assertTrue(
                (output / "ko" / "ai" / "index.html").is_file()
            )
            self.assertTrue(
                (output / "en" / "ai" / "index.html").is_file()
            )
            source_html = (
                output / "en" / "blog" / "source" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn("ko/ai/index.html", source_html)
            self.assertIn('href="../../ai/index.html"', source_html)
            self.assertIn(">인공지능</a>", source_html)
            self.assertIn(">AI</a>", source_html)

    def test_alias_link_keeps_typed_text_while_virtual_page_uses_title(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "source"
            output = project / "output"
            write_i18n_config(project)
            write_aliases(
                project,
                "pretty:\n"
                "  ko: [예쁘다, 예뻐]\n",
            )
            write_markdown(
                source,
                "blog/ko.md",
                "Post",
                "[[예뻐]]",
            )

            SiteGenerator.generate(source, output)

            source_html = (
                output / "ko" / "blog" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn(
                'href="../pretty/index.html" '
                'class="mention mention-single-inlink">예뻐</a>',
                source_html,
            )
            virtual_html = (
                output / "ko" / "pretty" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn("<h1>예쁘다</h1>", virtual_html)

    def test_ambiguous_aliases_warn_and_fall_back_to_raw_virtual_page(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "source"
            output = project / "output"
            write_i18n_config(project)
            write_aliases(
                project,
                "ai:\n"
                "  ko: [AI]\n"
                "ml:\n"
                "  ko: [AI]\n",
            )
            write_markdown(
                source,
                "blog/ko.md",
                "Post",
                "[[AI]]",
            )

            result = SiteGenerator.generate(source, output)

            self.assertTrue(
                (output / "ko" / "AI" / "index.html").is_file()
            )
            self.assertFalse((output / "ko" / "ai").exists())
            self.assertFalse((output / "ko" / "ml").exists())
            self.assertIn(
                "ambiguous alias 'AI' matches ai, ml",
                "\n".join(result.warnings),
            )

    def test_invalid_alias_configs_are_errors(self):
        cases = [
            (
                "unknown language",
                "ai:\n"
                "  fr: [AI]\n",
                "not listed in the i18n config",
            ),
            (
                "empty alias list",
                "ai:\n"
                "  ko: []\n",
                "must not be empty",
            ),
            (
                "invalid canonical ID",
                "../ai:\n"
                "  ko: [AI]\n",
                "invalid canonical alias ID",
            ),
        ]
        for name, aliases, message in cases:
            with self.subTest(name=name):
                with tempfile.TemporaryDirectory() as temp_dir:
                    project = Path(temp_dir)
                    source = project / "source"
                    output = project / "output"
                    source.mkdir()
                    write_i18n_config(project)
                    write_aliases(project, aliases)

                    with self.assertRaisesRegex(GeneratorError, message):
                        SiteGenerator.generate(source, output)


if __name__ == "__main__":
    unittest.main()
