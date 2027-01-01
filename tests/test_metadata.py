import tempfile
import unittest
from pathlib import Path

from ieum.parser import MetadataError, MetadataReader, PostMetadata


class MarkdownMetadataTests(unittest.TestCase):
    def test_parses_front_matter_and_returns_body(self):
        source = (
            "---\n"
            'title: "이음으로 블로그 쓰기"\n'
            'description: "설명"\n'
            "tags: [blog, latex]\n"
            "lang: KO\n"
            "---\n"
            "\n"
            "본문\n"
        )

        result = MetadataReader.parse_markdown(source, "post.md")

        self.assertEqual(
            result.metadata,
            PostMetadata(
                title="이음으로 블로그 쓰기",
                lang="ko",
                description="설명",
                tags=["blog", "latex"],
            ),
        )
        self.assertEqual(result.body, "\n본문\n")
        self.assertEqual(result.source_format, "markdown")
        self.assertEqual(result.warnings, [])

    def test_accepts_crlf_front_matter(self):
        source = "---\r\ntitle: T\r\nlang: en\r\n---\r\nbody\r\n"

        result = MetadataReader.parse_markdown(source, "post.md")

        self.assertEqual(result.metadata, PostMetadata(title="T", lang="en"))
        self.assertEqual(result.body, "body\r\n")

    def test_rejects_missing_front_matter(self):
        with self.assertRaises(MetadataError) as ctx:
            MetadataReader.parse_markdown("# Title\n", "post.md")

        self.assertIn("post.md", str(ctx.exception))
        self.assertIn("missing Markdown metadata front matter", str(ctx.exception))

    def test_rejects_unclosed_front_matter(self):
        source = "---\ntitle: T\nlang: en\n"

        with self.assertRaisesRegex(
            MetadataError, r"post\.md.*unclosed Markdown metadata front matter"
        ):
            MetadataReader.parse_markdown(source, "post.md")

    def test_requires_exact_delimiters(self):
        source = "--- \ntitle: T\nlang: en\n---\nbody\n"

        with self.assertRaises(MetadataError):
            MetadataReader.parse_markdown(source, "post.md")


class LatexMetadataTests(unittest.TestCase):
    def test_parses_comment_block_and_returns_body(self):
        source = (
            "  % ieum:metadata  \n"
            '% title: "LaTeX 제목"\n'
            "% description: 설명\n"
            "% tags:\n"
            "%   - blog\n"
            "%   - latex\n"
            "%   - blog\n"
            "%   - '  '\n"
            "% lang: en-US\n"
            "% ieum:end\n"
            "\\documentclass{oblivoir}\n"
            "\\begin{document}\n"
            "본문\n"
            "\\end{document}\n"
        )

        result = MetadataReader.parse_latex(source, "post.tex")

        self.assertEqual(
            result.metadata,
            PostMetadata(
                title="LaTeX 제목",
                lang="en-US",
                description="설명",
                tags=["blog", "latex"],
            ),
        )
        self.assertEqual(
            result.body,
            "\\documentclass{oblivoir}\n"
            "\\begin{document}\n"
            "본문\n"
            "\\end{document}\n",
        )
        self.assertEqual(result.source_format, "latex")
        self.assertEqual(result.warnings, [])

    def test_comment_line_allows_no_space_after_percent(self):
        source = (
            "% ieum:metadata\n"
            "%title: T\n"
            "%lang: ko\n"
            "% ieum:end\n"
            "\\documentclass{article}\n"
        )

        result = MetadataReader.parse_latex(source, "post.tex")

        self.assertEqual(result.metadata, PostMetadata(title="T", lang="ko"))

    def test_rejects_block_after_documentclass(self):
        source = (
            "\\documentclass{article}\n"
            "% ieum:metadata\n"
            "% title: T\n"
            "% lang: en\n"
            "% ieum:end\n"
            "\\begin{document}\n"
            "\\end{document}\n"
        )

        with self.assertRaises(MetadataError) as ctx:
            MetadataReader.parse_latex(source, "post.tex")

        self.assertIn("post.tex", str(ctx.exception))
        self.assertIn("before \\documentclass", str(ctx.exception))

    def test_rejects_missing_block(self):
        source = "\\documentclass{article}\n\\begin{document}\n\\end{document}\n"

        with self.assertRaisesRegex(
            MetadataError, r"post\.tex.*missing LaTeX metadata block"
        ):
            MetadataReader.parse_latex(source, "post.tex")

    def test_rejects_unclosed_block(self):
        source = (
            "% ieum:metadata\n"
            "% title: T\n"
            "% lang: en\n"
            "\\documentclass{article}\n"
        )

        with self.assertRaisesRegex(
            MetadataError, r"post\.tex.*unclosed LaTeX metadata block"
        ):
            MetadataReader.parse_latex(source, "post.tex")

    def test_rejects_multiple_blocks(self):
        source = (
            "% ieum:metadata\n"
            "% title: T\n"
            "% lang: en\n"
            "% ieum:end\n"
            "% ieum:metadata\n"
            "% title: T2\n"
            "% lang: en\n"
            "% ieum:end\n"
            "\\documentclass{article}\n"
        )

        with self.assertRaisesRegex(
            MetadataError, r"post\.tex:5: multiple LaTeX metadata blocks"
        ):
            MetadataReader.parse_latex(source, "post.tex")

    def test_rejects_end_marker_before_start_marker(self):
        source = (
            "% ieum:end\n"
            "% ieum:metadata\n"
            "% title: T\n"
            "% lang: en\n"
            "% ieum:end\n"
            "\\documentclass{article}\n"
        )

        with self.assertRaisesRegex(
            MetadataError, r"post\.tex:1: unexpected LaTeX metadata end marker"
        ):
            MetadataReader.parse_latex(source, "post.tex")

    def test_rejects_non_comment_line_inside_block(self):
        source = (
            "% ieum:metadata\n"
            "title: T\n"
            "% lang: en\n"
            "% ieum:end\n"
            "\\documentclass{article}\n"
        )

        with self.assertRaisesRegex(
            MetadataError,
            r"post\.tex:2: lines inside LaTeX metadata block must be '%' comments",
        ):
            MetadataReader.parse_latex(source, "post.tex")

    def test_rejects_blank_line_inside_block(self):
        source = (
            "% ieum:metadata\n"
            "% title: T\n"
            "\n"
            "% lang: en\n"
            "% ieum:end\n"
            "\\documentclass{article}\n"
        )

        with self.assertRaisesRegex(MetadataError, r"post\.tex:3:"):
            MetadataReader.parse_latex(source, "post.tex")


class MetadataValidationTests(unittest.TestCase):
    @staticmethod
    def _parse_yaml(yaml_text: str):
        source = f"---\n{yaml_text}---\nbody\n"
        return MetadataReader.parse_markdown(source, "post.md")

    def test_optional_fields_use_defaults(self):
        result = self._parse_yaml("title: T\nlang: en\n")

        self.assertEqual(
            result.metadata,
            PostMetadata(title="T", lang="en", description="", tags=[]),
        )

    def test_lang_is_optional(self):
        result = self._parse_yaml("title: T\n")

        self.assertEqual(result.metadata, PostMetadata(title="T", lang=""))

    def test_normalizes_tags(self):
        result = self._parse_yaml(
            "title: T\n"
            "lang: en\n"
            "tags: [' blog ', '', 'latex', 'blog', '   ']\n"
        )

        self.assertEqual(result.metadata.tags, ["blog", "latex"])

    def test_preserves_non_primary_lang_subtags(self):
        result = self._parse_yaml("title: T\nlang: EN-US\n")

        self.assertEqual(result.metadata.lang, "en-US")

    def test_unknown_fields_are_warnings(self):
        result = self._parse_yaml(
            "title: T\nlang: en\ntag: [typo]\nextra: value\n"
        )

        self.assertEqual(
            result.warnings,
            [
                "post.md: unknown metadata field 'tag'",
                "post.md: unknown metadata field 'extra'",
            ],
        )

    def test_rejects_invalid_yaml(self):
        with self.assertRaises(MetadataError) as ctx:
            self._parse_yaml('title: "unclosed\nlang: en\n')

        self.assertIn("post.md", str(ctx.exception))
        self.assertIn("invalid metadata YAML", str(ctx.exception))

    def test_rejects_non_mapping_yaml(self):
        with self.assertRaisesRegex(
            MetadataError, r"post\.md.*metadata must be a YAML mapping"
        ):
            self._parse_yaml("- one\n- two\n")

    def test_rejects_invalid_fields(self):
        cases = [
            ("missing title", "lang: en\n", "title"),
            ("empty title", 'title: "   "\nlang: en\n', "title"),
            ("empty lang", 'title: T\nlang: "   "\n', "lang"),
            ("invalid lang", "title: T\nlang: en_US\n", "lang"),
            ("non-string title", "title: [T]\nlang: en\n", "title"),
            ("non-string lang", "title: T\nlang: 123\n", "lang"),
            (
                "non-string description",
                "title: T\nlang: en\ndescription: [x]\n",
                "description",
            ),
            ("non-list tags", "title: T\nlang: en\ntags: blog\n", "tags"),
            (
                "non-string tag",
                "title: T\nlang: en\ntags: [blog, 3]\n",
                "tags[1]",
            ),
            ("null tags", "title: T\nlang: en\ntags:\n", "tags"),
        ]

        for name, yaml_text, field in cases:
            with self.subTest(name=name):
                with self.assertRaises(MetadataError) as ctx:
                    self._parse_yaml(yaml_text)
                self.assertIn("post.md", str(ctx.exception))
                self.assertIn(field, str(ctx.exception))


class ReadFileTests(unittest.TestCase):
    def test_reads_markdown_and_latex_by_suffix_without_modifying_files(self):
        markdown_source = (
            "---\n"
            "title: Markdown post\n"
            "lang: en\n"
            "---\n"
            "Body\n"
        )
        latex_source = (
            "% ieum:metadata\n"
            "% title: LaTeX post\n"
            "% lang: ko\n"
            "% ieum:end\n"
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "Body\n"
            "\\end{document}\n"
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            md_path = root / "post.md"
            tex_path = root / "post.tex"
            md_path.write_text(markdown_source, encoding="utf-8")
            tex_path.write_text(latex_source, encoding="utf-8")

            md_result = MetadataReader.read_file(str(md_path))
            tex_result = MetadataReader.read_file(tex_path)

            self.assertEqual(
                md_result.metadata, PostMetadata(title="Markdown post", lang="en")
            )
            self.assertEqual(md_result.source_format, "markdown")
            self.assertEqual(
                tex_result.metadata, PostMetadata(title="LaTeX post", lang="ko")
            )
            self.assertEqual(tex_result.source_format, "latex")
            self.assertEqual(
                md_path.read_text(encoding="utf-8"), markdown_source
            )
            self.assertEqual(
                tex_path.read_text(encoding="utf-8"), latex_source
            )

    def test_accepts_uppercase_suffix(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "POST.MD"
            path.write_text(
                "---\ntitle: T\nlang: en\n---\nbody\n", encoding="utf-8"
            )

            result = MetadataReader.read_file(path)

        self.assertEqual(result.metadata, PostMetadata(title="T", lang="en"))

    def test_rejects_unsupported_suffix(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "post.txt"
            path.write_text("title: T\nlang: en\n", encoding="utf-8")

            with self.assertRaises(MetadataError) as ctx:
                MetadataReader.read_file(path)

        self.assertIn("unsupported source format", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
