import base64
import shutil
import tempfile
import unittest
from pathlib import Path

from ieum.generator import GeneratorError, SiteGenerator
from ieum.parser import MetadataError, PostMetadata


PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class MarkdownGenerationTests(unittest.TestCase):
    def test_generates_wrapped_html_copies_images_and_overwrites(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            output = root / "output"
            post_dir = source / "post-a"
            post_dir.mkdir(parents=True)

            post_path = post_dir / "post.md"
            post_path.write_text(
                "---\n"
                'description: \'A "quoted" description\'\n'
                "tags: [blog, test]\n"
                "lang: ko\n"
                "unknown_key: ignored\n"
                "---\n"
                "\n"
                "# \\<Post\\> & Title\n"
                "\n"
                "## Section\n"
                "\n"
                "Hello **world**.\n"
                "\n"
                "![Example](pic.png)\n",
                encoding="utf-8",
            )
            (post_dir / "pic.png").write_bytes(b"fake-png")
            (source / "shared").mkdir()
            (source / "shared" / "icon.svg").write_text(
                "<svg></svg>\n", encoding="utf-8"
            )

            (output / "post-a" / "post").mkdir(parents=True)
            (output / "post-a" / "post" / "index.html").write_text(
                "old output", encoding="utf-8"
            )
            (output / "keep.txt").write_text("keep", encoding="utf-8")

            result = SiteGenerator.generate(source, output)

            page = (output / "post-a" / "post" / "index.html").read_text(
                encoding="utf-8"
            )
            self.assertTrue(page.startswith("<!DOCTYPE html>\n"))
            self.assertIn('<html lang="ko">', page)
            self.assertIn("<title>&lt;Post&gt; &amp; Title</title>", page)
            self.assertIn(
                '<meta name="description" '
                'content="A &quot;quoted&quot; description">',
                page,
            )
            self.assertIn("<h1>&lt;Post&gt; &amp; Title</h1>", page)
            self.assertIn('<h2 id="section">Section</h2>', page)
            self.assertIn("<strong>world</strong>", page)
            self.assertIn('<img src="pic.png" alt="Example" />', page)
            self.assertNotIn("unknown_key", page)
            self.assertEqual(
                (output / "post-a" / "pic.png").read_bytes(), b"fake-png"
            )
            self.assertEqual(
                (output / "post-a" / "post" / "pic.png").read_bytes(),
                b"fake-png",
            )
            self.assertEqual(
                (output / "shared" / "icon.svg").read_text(encoding="utf-8"),
                "<svg></svg>\n",
            )
            self.assertEqual(
                (output / "keep.txt").read_text(encoding="utf-8"), "keep"
            )

            self.assertEqual(len(result.posts), 1)
            generated = result.posts[0]
            self.assertEqual(generated.source_path, post_path.resolve())
            self.assertEqual(
                generated.output_path,
                (output / "post-a" / "post" / "index.html").resolve(),
            )
            self.assertEqual(generated.source_format, "markdown")
            self.assertEqual(generated.title, "<Post> & Title")
            self.assertEqual(
                generated.metadata,
                PostMetadata(
                    lang="ko",
                    description='A "quoted" description',
                    tags=["blog", "test"],
                ),
            )
            self.assertEqual(
                result.warnings,
                [f"{post_path.resolve()}: unknown metadata field 'unknown_key'"],
            )
            self.assertEqual(
                set(result.images),
                {
                    (output / "post-a" / "pic.png").resolve(),
                    (output / "post-a" / "post" / "pic.png").resolve(),
                    (output / "shared" / "icon.svg").resolve(),
                },
            )
            self.assertEqual(
                {path.name for path in post_dir.iterdir()},
                {"post.md", "pic.png"},
            )

    def test_generates_raw_html_pages_verbatim(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            output = root / "output"
            source.mkdir()
            html = (
                "<!doctype html>\n"
                "<html><head><title>Raw &amp; Portable</title></head>\n"
                "<body><h1>Raw &amp; Portable</h1></body></html>\n"
            )
            (source / "lab.html").write_text(html, encoding="utf-8")

            result = SiteGenerator.generate(source, output)

            page = (output / "lab" / "index.html").read_text(
                encoding="utf-8"
            )
            self.assertEqual(page, html)
            self.assertEqual(len(result.posts), 1)
            self.assertEqual(result.posts[0].source_format, "html")
            self.assertEqual(result.posts[0].title, "Raw & Portable")

    def test_supports_root_and_nested_post_directories(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            output = root / "output"
            source.mkdir()
            (source / "post.md").write_text(
                "---\nlang: en\n---\n# Root\n\nRoot body\n",
                encoding="utf-8",
            )
            nested = source / "nested" / "post"
            nested.mkdir(parents=True)
            (nested / "nested.md").write_text(
                "---\nlang: en\n---\n# Nested\n\nNested body\n",
                encoding="utf-8",
            )

            result = SiteGenerator.generate(source, output)

            self.assertEqual(
                {path.output_path for path in result.posts},
                {
                    (output / "post" / "index.html").resolve(),
                    (
                        output
                        / "nested"
                        / "post"
                        / "nested"
                        / "index.html"
                    ).resolve(),
                },
            )
            self.assertIn(
                "Root body",
                (output / "post" / "index.html").read_text(encoding="utf-8"),
            )
            self.assertIn(
                "Nested body",
                (
                    output / "nested" / "post" / "nested" / "index.html"
                ).read_text(encoding="utf-8"),
            )


class GeneratorValidationTests(unittest.TestCase):
    def test_multiple_markdown_files_generate_separate_subdirectories(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            output = root / "output"
            notes = source / "notes"
            notes.mkdir(parents=True)
            (notes / "first.md").write_text(
                "---\nlang: en\n---\n# First\n\nFirst body\n",
                encoding="utf-8",
            )
            (notes / "second.md").write_text(
                "---\nlang: en\n---\n# Second\n\nSecond body\n",
                encoding="utf-8",
            )
            (notes / "diagram.svg").write_text(
                "<svg></svg>\n", encoding="utf-8"
            )

            result = SiteGenerator.generate(source, output)

            first_page = output / "notes" / "first" / "index.html"
            second_page = output / "notes" / "second" / "index.html"
            self.assertIn(
                "First body", first_page.read_text(encoding="utf-8")
            )
            self.assertIn(
                "Second body", second_page.read_text(encoding="utf-8")
            )
            self.assertEqual(
                (output / "notes" / "first" / "diagram.svg").read_text(
                    encoding="utf-8"
                ),
                "<svg></svg>\n",
            )
            self.assertEqual(
                (output / "notes" / "second" / "diagram.svg").read_text(
                    encoding="utf-8"
                ),
                "<svg></svg>\n",
            )
            self.assertEqual(
                {post.output_path for post in result.posts},
                {first_page.resolve(), second_page.resolve()},
            )

    def test_rejects_markdown_output_colliding_with_latex_directory(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            source.mkdir()
            (source / "post.md").write_text(
                "---\nlang: en\n---\n# A\n", encoding="utf-8"
            )
            tex_dir = source / "post"
            tex_dir.mkdir()
            (tex_dir / "main.tex").write_text("", encoding="utf-8")

            with self.assertRaisesRegex(
                GeneratorError, "index.html collision"
            ):
                SiteGenerator.generate(source, root / "output")

    def test_rejects_output_inside_source(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            source.mkdir()

            with self.assertRaisesRegex(
                GeneratorError, "must not be inside the source directory"
            ):
                SiteGenerator.generate(source, source / "output")

    def test_rejects_missing_source_directory(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)

            with self.assertRaisesRegex(
                GeneratorError, "source directory does not exist"
            ):
                SiteGenerator.generate(root / "missing", root / "output")

    def test_propagates_metadata_errors_before_creating_output(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            source.mkdir()
            (source / "post.md").write_text(
                "---\nlang: en\n---\nbody\n",
                encoding="utf-8",
            )
            output = root / "output"

            with self.assertRaises(MetadataError):
                SiteGenerator.generate(source, output)

            self.assertFalse(output.exists())

    def test_omitted_lang_uses_und(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            source.mkdir()
            (source / "post.md").write_text(
                "---\n---\n# No language\n\nbody\n",
                encoding="utf-8",
            )
            output = root / "output"

            result = SiteGenerator.generate(source, output)

            page = (output / "post" / "index.html").read_text(
                encoding="utf-8"
            )
            self.assertIn('<html lang="und">', page)
            self.assertEqual(result.posts[0].metadata.lang, "und")

    def test_multiple_non_main_tex_files_are_not_treated_as_posts(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            fragments = source / "fragments"
            fragments.mkdir(parents=True)
            (fragments / "chapter1.tex").write_text(
                "\\section{One}\n", encoding="utf-8"
            )
            (fragments / "chapter2.tex").write_text(
                "\\section{Two}\n", encoding="utf-8"
            )
            (fragments / "post.md").write_text(
                "---\nlang: en\n---\n# Markdown\n\nMarkdown body\n",
                encoding="utf-8",
            )

            result = SiteGenerator.generate(source, root / "output")

            self.assertEqual(len(result.posts), 1)
            self.assertEqual(result.posts[0].source_format, "markdown")
            self.assertTrue(
                (
                    root / "output" / "fragments" / "post" / "index.html"
                ).is_file()
            )


@unittest.skipUnless(
    shutil.which("lualatex") and shutil.which("lwarpmk"),
    "lualatex and lwarpmk are required for the LaTeX integration test",
)
class LatexGenerationTests(unittest.TestCase):
    def test_generates_wrapped_html_and_preserves_source_tree(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            output = root / "output"
            post_dir = source / "latex-post"
            post_dir.mkdir(parents=True)

            main_tex = post_dir / "main.tex"
            main_tex_source = (
                "% ieum:metadata\n"
                '% description: "From LaTeX"\n'
                "% tags: [latex]\n"
                "% lang: en\n"
                "% ieum:end\n"
                "\\documentclass{oblivoir}\n"
                "\\title{LaTeX \\& Post}\n"
                "\\usepackage{graphicx}\n"
                "\\begin{document}\n"
                "\\section{Introduction}\n"
                "Hello from LaTeX.\n"
                "\n"
                "\\includegraphics[width=1cm]{dot.png}\n"
                "\\end{document}\n"
            )
            main_tex.write_text(main_tex_source, encoding="utf-8")
            dot_png = post_dir / "dot.png"
            dot_png.write_bytes(PNG_BYTES)
            companion = post_dir / "companion.md"
            companion.write_text(
                "---\nlang: en\n---\n# Companion\n\nCompanion body\n",
                encoding="utf-8",
            )
            source_entries_before = {
                path.relative_to(post_dir)
                for path in post_dir.rglob("*")
            }

            result = SiteGenerator.generate(source, output)

            source_entries_after = {
                path.relative_to(post_dir)
                for path in post_dir.rglob("*")
            }
            self.assertEqual(source_entries_after, source_entries_before)
            self.assertEqual(main_tex.read_text(encoding="utf-8"), main_tex_source)
            self.assertEqual(dot_png.read_bytes(), PNG_BYTES)

            page_path = output / "latex-post" / "index.html"
            page = page_path.read_text(encoding="utf-8")
            self.assertIn('<html lang="en">', page)
            self.assertIn("<title>LaTeX &amp; Post</title>", page)
            self.assertIn("<h1>LaTeX &amp; Post</h1>", page)
            self.assertIn("Introduction", page)
            self.assertIn("Hello from LaTeX.", page)
            self.assertIn("dot.png", page)
            self.assertNotIn("lwarp.css", page)
            self.assertNotIn('id="MathJax-script"', page)
            self.assertEqual(page.count("<html"), 1)
            self.assertEqual(page.count("<body>"), 1)
            self.assertEqual((output / "latex-post" / "dot.png").read_bytes(), PNG_BYTES)
            companion_page = (
                output / "latex-post" / "companion" / "index.html"
            )
            self.assertIn(
                "Companion body",
                companion_page.read_text(encoding="utf-8"),
            )
            self.assertEqual(len(result.posts), 2)
            self.assertEqual(
                {post.source_format for post in result.posts},
                {"latex", "markdown"},
            )

    def test_generates_article_post_with_non_oblivoir_polisher(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            output = root / "output"
            post_dir = source / "article-post"
            post_dir.mkdir(parents=True)

            main_tex = post_dir / "main.tex"
            main_tex_source = (
                "% ieum:metadata\n"
                "% lang: en\n"
                "% ieum:end\n"
                "\\documentclass{article}\n"
                "\\title{Article Post}\n"
                "\\usepackage{graphicx}\n"
                "\\begin{document}\n"
                "\\maketitle\n"
                "\\section{Overview}\n"
                "Hello from article.\n"
                "\n"
                "\\includegraphics[width=1cm]{dot.png}\n"
                "\\end{document}\n"
            )
            main_tex.write_text(main_tex_source, encoding="utf-8")
            dot_png = post_dir / "dot.png"
            dot_png.write_bytes(PNG_BYTES)

            result = SiteGenerator.generate(source, output)

            self.assertEqual(
                main_tex.read_text(encoding="utf-8"), main_tex_source
            )
            page = (
                output / "article-post" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn('<html lang="en">', page)
            self.assertIn("<title>Article Post</title>", page)
            self.assertIn("<h1>Article Post</h1>", page)
            self.assertEqual(page.count("<h1"), 1)
            self.assertNotIn("<h1>Article Post</h1>\n<h1", page)
            self.assertIn("Overview", page)
            self.assertIn("Hello from article.", page)
            self.assertIn("dot.png", page)
            self.assertEqual(
                (output / "article-post" / "dot.png").read_bytes(),
                PNG_BYTES,
            )
            self.assertEqual(len(result.posts), 1)
            self.assertEqual(result.posts[0].source_format, "latex")

    def test_generates_single_non_main_tex_file_as_post(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            output = root / "output"
            post_dir = source / "single-tex"
            post_dir.mkdir(parents=True)

            article_tex = post_dir / "article.tex"
            article_source = (
                "% ieum:metadata\n"
                "% lang: en\n"
                "% ieum:end\n"
                "\\documentclass{article}\n"
                "\\title{Single TeX}\n"
                "\\usepackage{graphicx}\n"
                "\\begin{document}\n"
                "Hello from a single non-main TeX file.\n"
                "\n"
                "\\includegraphics[width=1cm]{dot.png}\n"
                "\\end{document}\n"
            )
            article_tex.write_text(article_source, encoding="utf-8")
            (post_dir / "dot.png").write_bytes(PNG_BYTES)

            result = SiteGenerator.generate(source, output)

            self.assertEqual(
                article_tex.read_text(encoding="utf-8"), article_source
            )
            page_path = output / "single-tex" / "article" / "index.html"
            page = page_path.read_text(encoding="utf-8")
            self.assertIn("<title>Single TeX</title>", page)
            self.assertIn(
                "Hello from a single non-main TeX file.", page
            )
            self.assertIn("dot.png", page)
            self.assertEqual(
                (
                    output / "single-tex" / "article" / "dot.png"
                ).read_bytes(),
                PNG_BYTES,
            )
            self.assertEqual(
                (output / "single-tex" / "dot.png").read_bytes(),
                PNG_BYTES,
            )
            self.assertEqual(len(result.posts), 1)
            self.assertEqual(
                result.posts[0].source_path, article_tex.resolve()
            )
            self.assertEqual(result.posts[0].output_path, page_path.resolve())


if __name__ == "__main__":
    unittest.main()
