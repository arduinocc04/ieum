import tempfile
import unittest
from pathlib import Path

from ieum.generator import SiteGenerator
from ieum.parser import MetadataError, MetadataReader, PostMetadata


def parse_markdown_metadata(yaml_text: str) -> PostMetadata:
    source = f"---\n{yaml_text}---\nbody\n"
    return MetadataReader.parse_markdown(source, "post.md").metadata


class WritingModeMetadataTests(unittest.TestCase):
    def test_defaults_to_horizontal_lr(self):
        metadata = parse_markdown_metadata("lang: ja\n")

        self.assertEqual(metadata.writing_mode, "horizontal-lr")
        self.assertEqual(PostMetadata().writing_mode, "horizontal-lr")

    def test_accepts_vertical_rl_in_markdown_and_latex(self):
        markdown_metadata = parse_markdown_metadata(
            "lang: ja\nwriting_mode: vertical-rl\n"
        )
        latex_source = (
            "% ieum:metadata\n"
            "% lang: ja\n"
            "% writing_mode: vertical-rl\n"
            "% ieum:end\n"
            "\\documentclass{article}\n"
        )
        latex_metadata = MetadataReader.parse_latex(
            latex_source, "post.tex"
        ).metadata

        self.assertEqual(markdown_metadata.writing_mode, "vertical-rl")
        self.assertEqual(latex_metadata.writing_mode, "vertical-rl")

    def test_rejects_invalid_writing_modes(self):
        cases = [
            ("unknown mode", "writing_mode: vertical\n"),
            ("non-string mode", "writing_mode: 1\n"),
            ("list mode", "writing_mode: [vertical-rl]\n"),
            ("null mode", "writing_mode:\n"),
        ]

        for name, yaml_text in cases:
            with self.subTest(name=name):
                with self.assertRaises(MetadataError) as ctx:
                    parse_markdown_metadata(yaml_text)
                error_text = str(ctx.exception)
                self.assertIn("writing_mode", error_text)
                self.assertIn("post.md", error_text)


class WritingModeGenerationTests(unittest.TestCase):
    @staticmethod
    def _generate(
        source_text: str,
        *,
        template: str = "",
    ) -> tuple[tempfile.TemporaryDirectory, Path, str]:
        temp_dir = tempfile.TemporaryDirectory()
        root = Path(temp_dir.name)
        source = root / "source"
        output = root / "output"
        source.mkdir()
        (source / "post.md").write_text(source_text, encoding="utf-8")
        if template:
            templates = root / "config" / "templates"
            templates.mkdir(parents=True)
            (templates / "default.html").write_text(
                template, encoding="utf-8"
            )

        SiteGenerator.generate(source, output)
        page = (output / "post" / "index.html").read_text(encoding="utf-8")
        return temp_dir, output, page

    def test_default_builtin_page_stays_horizontal(self):
        temp_dir, _, page = self._generate("# 横書き\n\n本文。\n")
        try:
            self.assertNotIn("writing-mode", page)
        finally:
            temp_dir.cleanup()

    def test_vertical_rl_applies_writing_mode_in_builtin_page(self):
        temp_dir, _, page = self._generate(
            "---\n"
            "lang: ja\n"
            "writing_mode: vertical-rl\n"
            "---\n"
            "# 縦書き\n\n本文。\n"
        )
        try:
            self.assertIn(
                "<style>\n"
                "html { writing-mode: vertical-rl; }\n"
                "</style>\n",
                page,
            )
        finally:
            temp_dir.cleanup()

    def test_template_receives_writing_mode_context(self):
        temp_dir, _, page = self._generate(
            "---\n"
            "lang: ja\n"
            "writing_mode: vertical-rl\n"
            "---\n"
            "# 縦書き\n\n本文。\n",
            template=(
                '<html lang="{{ lang }}">'
                '<body data-writing-mode="{{ writing_mode }}" '
                'data-metadata-writing-mode="{{ metadata.writing_mode }}">'
                "{{ content }}"
                "</body></html>\n"
            ),
        )
        try:
            self.assertIn('data-writing-mode="vertical-rl"', page)
            self.assertIn(
                'data-metadata-writing-mode="vertical-rl"', page
            )
        finally:
            temp_dir.cleanup()


if __name__ == "__main__":
    unittest.main()
