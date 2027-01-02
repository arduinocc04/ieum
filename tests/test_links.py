import base64
import html
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from ieum.generator import GeneratorError, SiteGenerator
from ieum.generator.references import (
    Reference,
    create_markdown_parser,
    parse_markdown_with_references,
    parse_reference,
)


PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def write_markdown(
    source_root: Path, relative_path: str, title: str, body: str
) -> Path:
    path = source_root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    escaped_title = title.replace("<", "\\<").replace(">", "\\>")
    path.write_text(
        "---\n"
        "lang: en\n"
        "---\n\n"
        f"# {escaped_title}\n\n"
        f"{body}\n",
        encoding="utf-8",
    )
    return path


def read_page(output_root: Path, page_id: str) -> str:
    return (output_root / page_id / "index.html").read_text(encoding="utf-8")


def inlink_titles(page_html: str) -> list[str]:
    marker = '<section class="inlinks">'
    if marker not in page_html:
        return []
    section = page_html.split(marker, 1)[1].split("</section>", 1)[0]
    return [
        html.unescape(title)
        for title in re.findall(
            r'<li><a href="[^"]+">([^<]+)</a>', section
        )
    ]


class ReferenceParsingTests(unittest.TestCase):
    def test_parses_all_reference_forms(self):
        self.assertEqual(
            parse_reference("blog/foo"),
            Reference(kind="link", target="blog/foo"),
        )
        self.assertEqual(
            parse_reference("blog/foo|Read more"),
            Reference(kind="link", target="blog/foo", label="Read more"),
        )
        self.assertEqual(
            parse_reference("blog/foo#section"),
            Reference(
                kind="link",
                target="blog/foo",
                headings=((1, "section"),),
            ),
        )
        self.assertEqual(
            parse_reference("blog/foo#section##subsection"),
            Reference(
                kind="link",
                target="blog/foo",
                headings=((1, "section"), (2, "subsection")),
            ),
        )
        self.assertEqual(
            parse_reference("@blog/foo"),
            Reference(kind="embed", target="blog/foo"),
        )
        self.assertEqual(
            parse_reference("@blog/foo#section##subsection$same"),
            Reference(
                kind="embed",
                target="blog/foo",
                headings=((1, "section"), (2, "subsection")),
                cutoff="same",
            ),
        )
        self.assertEqual(
            parse_reference("@blog/foo#section$high").cutoff,
            "high",
        )
        self.assertEqual(
            parse_reference("@blog/foo#section").cutoff,
            "low",
        )

    def test_rejects_invalid_references(self):
        invalid = [
            "",
            "@",
            "@@blog/foo",
            "/blog/foo",
            "../blog/foo",
            "blog/foo/",
            "blog//foo",
            "blog/./foo",
            "blog/foo#",
            "blog/foo#section##",
            "blog/foo#section$same",
            "@blog/foo$same",
        ]
        for content in invalid:
            with self.subTest(content=content):
                self.assertIsNone(parse_reference(content))

    def test_markdown_ignores_code_math_links_and_escapes(self):
        markdown = create_markdown_parser()
        source = (
            "[[blog/outside]]\n\n"
            "`[[blog/code]]`\n\n"
            "$[[blog/math]]$\n\n"
            "[text [[blog/label]]](https://example.com)\n\n"
            "[[blog/linked]](https://example.com)\n\n"
            "```\n[[blog/fence]]\n```\n\n"
            "\\[[blog/escaped]]\n"
        )

        _, references = parse_markdown_with_references(markdown, source)

        self.assertEqual(
            references,
            [Reference(kind="link", target="blog/outside")],
        )


class LinkGenerationTests(unittest.TestCase):
    def test_direct_links_labels_anchors_and_inlinks(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            output = root / "output"

            write_markdown(
                source,
                "blog/source.md",
                "Source Page",
                "See [[blog/target]], [[blog/target|Custom & Label]], "
                "and [[blog/target#Details]].",
            )
            write_markdown(
                source,
                "blog/target.md",
                "Target <Title>",
                "## Details\n\nTarget body.",
            )

            result = SiteGenerator.generate(source, output)

            source_html = read_page(output, "blog/source")
            self.assertIn(
                '<a href="../target/index.html" '
                'class="mention mention-single-inlink">'
                "Target &lt;Title&gt;</a>",
                source_html,
            )
            self.assertIn(
                '<a href="../target/index.html" '
                'class="mention mention-single-inlink">'
                "Custom &amp; Label</a>",
                source_html,
            )
            self.assertIn(
                '<a href="../target/index.html#details" '
                'class="mention mention-single-inlink">'
                "Target &lt;Title&gt;</a>",
                source_html,
            )

            target_html = read_page(output, "blog/target")
            self.assertIn('<h2 id="details">Details</h2>', target_html)
            self.assertEqual(inlink_titles(target_html), ["Source Page"])
            self.assertIn(
                '<a href="../source/index.html">Source Page</a>',
                target_html,
            )
            self.assertEqual(result.virtual_pages, [])

    def test_nested_heading_path_and_missing_section_fallback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            output = root / "output"

            write_markdown(
                source,
                "blog/target.md",
                "Target",
                "# Top\n\n## Child\n\nText.\n\n# Other\n",
            )
            write_markdown(
                source,
                "blog/source.md",
                "Source",
                "[[blog/target#Top##Child]] "
                "[[blog/target#Nope|Fallback]]",
            )

            SiteGenerator.generate(source, output)

            source_html = read_page(output, "blog/source")
            self.assertIn(
                '<a href="../target/index.html#child" '
                'class="mention mention-single-inlink">Target</a>',
                source_html,
            )
            self.assertIn(
                '<a href="../target/index.html" '
                'class="mention mention-single-inlink">Fallback</a>',
                source_html,
            )

    def test_mention_links_mark_single_and_multiple_inlinks(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            output = root / "output"

            write_markdown(
                source,
                "blog/source.md",
                "Source",
                "[[blog/single]] [[blog/single|again]] "
                "[[blog/multi]] [external](https://example.com).",
            )
            write_markdown(
                source,
                "blog/single.md",
                "Single",
                "Only referenced from the source page.",
            )
            write_markdown(
                source,
                "blog/multi.md",
                "Multi",
                "Referenced from multiple pages.",
            )
            write_markdown(
                source,
                "blog/other.md",
                "Other",
                "[[blog/multi]]",
            )

            SiteGenerator.generate(source, output)

            source_html = read_page(output, "blog/source")
            self.assertIn(
                '<a href="../single/index.html" '
                'class="mention mention-single-inlink">Single</a>',
                source_html,
            )
            self.assertIn(
                '<a href="../single/index.html" '
                'class="mention mention-single-inlink">again</a>',
                source_html,
            )
            self.assertIn(
                '<a href="../multi/index.html" '
                'class="mention mention-multi-inlink">Multi</a>',
                source_html,
            )
            self.assertIn(
                '<a href="https://example.com">external</a>',
                source_html,
            )

    def test_all_inlinks_shown_once_and_sorted_by_relation_score(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            output = root / "output"

            write_markdown(
                source,
                "t.md",
                "Target",
                "## Sec\n\nText.\n\n[[a]] and [[c]].",
            )
            write_markdown(
                source,
                "a.md",
                "Alpha",
                "[[t]] [[t]] [[@t]]",
            )
            write_markdown(source, "b.md", "Beta", "[[t]]")
            write_markdown(
                source,
                "c.md",
                "Gamma",
                "[[t#Sec]]",
            )
            write_markdown(
                source,
                "d.md",
                "Delta",
                "[[t]] [[t]]",
            )

            SiteGenerator.generate(source, output)

            target_html = read_page(output, "t")
            self.assertEqual(
                inlink_titles(target_html),
                ["Alpha", "Gamma", "Delta", "Beta"],
            )

    def test_link_cycles_are_allowed(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            output = root / "output"

            write_markdown(source, "a.md", "A", "[[b]]")
            write_markdown(source, "b.md", "B", "[[a]]")

            SiteGenerator.generate(source, output)

            self.assertEqual(inlink_titles(read_page(output, "a")), ["B"])
            self.assertEqual(inlink_titles(read_page(output, "b")), ["A"])


class EmbedGenerationTests(unittest.TestCase):
    def test_cutoff_modes_and_nested_section_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            output = root / "output"

            write_markdown(
                source,
                "t.md",
                "Target",
                "## Section B\n\nalpha\n\n"
                "### Subsection C\n\nbeta\n\n"
                "## Section D\n\ngamma\n\n"
                "# Section E\n\ndelta",
            )
            write_markdown(source, "low.md", "Low", "[[@t#Section B]]")
            write_markdown(
                source, "same.md", "Same", "[[@t#Section B$same]]"
            )
            write_markdown(
                source, "high.md", "High", "[[@t#Section B$high]]"
            )
            write_markdown(
                source,
                "nested.md",
                "Nested",
                "[[@t#Section B##Subsection C$low]]",
            )

            SiteGenerator.generate(source, output)

            low_html = read_page(output, "low")
            self.assertIn("alpha", low_html)
            for text in (
                "beta",
                "gamma",
                "delta",
                "Subsection C",
                "Section D",
                "Section E",
            ):
                self.assertNotIn(text, low_html)

            same_html = read_page(output, "same")
            self.assertIn("alpha", same_html)
            self.assertIn("Subsection C", same_html)
            self.assertIn("beta", same_html)
            self.assertNotIn("gamma", same_html)
            self.assertNotIn("Section D", same_html)
            self.assertNotIn("Section E", same_html)

            high_html = read_page(output, "high")
            self.assertIn("alpha", high_html)
            self.assertIn("Subsection C", high_html)
            self.assertIn("gamma", high_html)
            self.assertNotIn("delta", high_html)
            self.assertNotIn("Section E", high_html)

            nested_html = read_page(output, "nested")
            self.assertIn("beta", nested_html)
            self.assertNotIn("alpha", nested_html)
            self.assertNotIn("gamma", nested_html)
            self.assertNotIn("delta", nested_html)

    def test_explicit_anchor_and_duplicate_heading_resolution(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            output = root / "output"

            write_markdown(
                source,
                "t.md",
                "Target",
                "## Repeated\n\nfirst\n\n"
                "## Repeated\n\nsecond\n\n"
                "## Custom Heading {#chosen}\n\ncustom body",
            )
            write_markdown(
                source, "duplicate.md", "Duplicate", "[[@t#Repeated$same]]"
            )
            write_markdown(
                source, "anchor.md", "Anchor", "[[@t#chosen]]"
            )
            write_markdown(
                source, "link.md", "Link", "[[t#chosen]]"
            )

            SiteGenerator.generate(source, output)

            target_html = read_page(output, "t")
            self.assertIn('<h2 id="repeated">Repeated</h2>', target_html)
            self.assertIn('<h2 id="repeated-2">Repeated</h2>', target_html)
            self.assertIn(
                '<h2 id="chosen">Custom Heading</h2>', target_html
            )
            self.assertNotIn("{#chosen}", target_html)

            duplicate_html = read_page(output, "duplicate")
            self.assertIn("first", duplicate_html)
            self.assertNotIn("second", duplicate_html)
            self.assertNotIn("custom body", duplicate_html)

            anchor_html = read_page(output, "anchor")
            self.assertIn("custom body", anchor_html)
            self.assertNotIn("Custom Heading", anchor_html)

            self.assertIn(
                '<a href="../t/index.html#chosen" '
                'class="mention mention-multi-inlink">Target</a>',
                read_page(output, "link"),
            )

    def test_whole_embed_excludes_title_inlinks_and_rebases_urls(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            output = root / "output"

            target_path = write_markdown(
                source,
                "blog/target.md",
                "Target Title",
                "## Target Body\n\n"
                "Target text links [[blog/other]] and "
                "[asset](asset.txt) and [jump](#target-body).\n\n"
                'Literal text href="keep.txt" is not an attribute.\n\n'
                "![Target image](pic.png)",
            )
            (target_path.parent / "pic.png").write_bytes(b"target-image")
            write_markdown(source, "blog/other.md", "Other", "Other body.")
            write_markdown(
                source,
                "blog/referrer.md",
                "Referrer",
                "[[blog/target]]",
            )
            write_markdown(
                source,
                "projects/host.md",
                "Host",
                "Before\n\n[[@blog/target]]\n\nAfter",
            )

            SiteGenerator.generate(source, output)

            host_html = read_page(output, "projects/host")
            self.assertIn("Target Body", host_html)
            self.assertIn("Target text", host_html)
            self.assertNotIn("Target Title", host_html)
            self.assertNotIn("<h1>Target Title</h1>", host_html)
            self.assertNotIn('class="inlinks"', host_html)
            self.assertIn(
                '<a href="../../blog/other/index.html" '
                'class="mention mention-single-inlink">Other</a>',
                host_html,
            )
            self.assertIn(
                'href="../../blog/target/asset.txt"', host_html
            )
            self.assertIn(
                'href="../../blog/target/index.html#target-body"',
                host_html,
            )
            self.assertIn(
                'src="../../blog/target/pic.png"', host_html
            )
            self.assertIn(
                "Literal text href=&quot;keep.txt&quot; is not an attribute.",
                host_html,
            )

            target_html = read_page(output, "blog/target")
            self.assertEqual(
                inlink_titles(target_html), ["Host", "Referrer"]
            )
            self.assertIn('<img src="pic.png" alt="Target image" />', target_html)

            other_html = read_page(output, "blog/other")
            self.assertEqual(inlink_titles(other_html), ["Target Title"])


class MissingTargetAndCycleTests(unittest.TestCase):
    def test_missing_targets_create_virtual_pages_and_render_leniently(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            output = root / "output"

            write_markdown(
                source,
                "blog/target.md",
                "Target",
                "Real target body.",
            )
            write_markdown(
                source,
                "blog/source.md",
                "Source",
                "[[blog/missing]] [[blog/missing|Custom Missing]] "
                "[[@blog/missing]] [[blog/missing#Nope]]\n\n"
                "[[blog/target#NoSuchSection]] "
                "[[@blog/target#NoSuchSection]]\n\n"
                "Literal [[../escape]] stays literal.",
            )

            result = SiteGenerator.generate(source, output)

            source_html = read_page(output, "blog/source")
            self.assertIn(
                '<a href="../missing/index.html" '
                'class="mention mention-single-inlink">'
                "blog/missing</a>",
                source_html,
            )
            self.assertIn(
                '<a href="../missing/index.html" '
                'class="mention mention-single-inlink">'
                "Custom Missing</a>",
                source_html,
            )
            self.assertIn(
                '<a href="../target/index.html" '
                'class="mention mention-single-inlink">Target</a>',
                source_html,
            )
            self.assertNotIn("Real target body.", source_html)
            self.assertIn("[[../escape]]", source_html)
            self.assertFalse((output / "escape").exists())
            self.assertFalse((output / "missing").exists())

            virtual_path = output / "blog" / "missing" / "index.html"
            self.assertEqual(result.virtual_pages, [virtual_path.resolve()])
            virtual_html = virtual_path.read_text(encoding="utf-8")
            self.assertIn('<html lang="und">', virtual_html)
            self.assertIn("<title>blog/missing</title>", virtual_html)
            self.assertIn("<h1>blog/missing</h1>", virtual_html)
            self.assertEqual(inlink_titles(virtual_html), ["Source"])
            self.assertNotIn("<p>", virtual_html)
            self.assertFalse((source / "blog" / "missing.md").exists())

            target_html = read_page(output, "blog/target")
            self.assertEqual(inlink_titles(target_html), ["Source"])

    def test_embed_cycles_raise_errors(self):
        cases = [
            (
                {"a.md": "[[@b]]", "b.md": "[[@a]]"},
                "embed cycle",
            ),
            (
                {"a.md": "[[@a]]"},
                "embed cycle",
            ),
            (
                {"a.md": "[[@b#Missing$same]]", "b.md": "[[@a]]"},
                "embed cycle",
            ),
        ]

        for files, message in cases:
            with self.subTest(files=files):
                with tempfile.TemporaryDirectory() as temp_dir:
                    root = Path(temp_dir)
                    source = root / "source"
                    output = root / "output"
                    for name, body in files.items():
                        write_markdown(
                            source, name, name.removesuffix(".md"), body
                        )

                    with self.assertRaisesRegex(GeneratorError, message):
                        SiteGenerator.generate(source, output)

                    self.assertFalse(output.exists())


@unittest.skipUnless(
    shutil.which("lualatex") and shutil.which("lwarpmk"),
    "lualatex and lwarpmk are required for the LaTeX link test",
)
class LatexLinkIntegrationTests(unittest.TestCase):
    def test_latex_target_can_be_linked_and_embedded(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            output = root / "output"
            post_dir = source / "projects" / "app"
            post_dir.mkdir(parents=True)

            main_tex_source = (
                "% ieum:metadata\n"
                "% lang: en\n"
                "% ieum:end\n"
                "\\documentclass{article}\n"
                "\\title{App Project}\n"
                "\\usepackage{graphicx}\n"
                "\\begin{document}\n"
                "\\section{Introduction}\n"
                "\\label{intro}\n"
                "Hello from LaTeX target.\n"
                "\n"
                "\\subsection{Details}\n"
                "Detail text.\n"
                "\n"
                "\\includegraphics[width=1cm]{dot.png}\n"
                "\n"
                "The literal [[blog/consumer]] is not a link.\n"
                "\\end{document}\n"
            )
            main_tex = post_dir / "main.tex"
            main_tex.write_text(main_tex_source, encoding="utf-8")
            (post_dir / "dot.png").write_bytes(PNG_BYTES)

            write_markdown(
                source,
                "blog/consumer.md",
                "Consumer",
                "Project: [[projects/app]]\n\n"
                "Label: [[projects/app#intro|Label link]]\n\n"
                "Text: [[projects/app#Introduction|Heading link]]\n\n"
                "[[@projects/app#Introduction$same]]",
            )

            SiteGenerator.generate(source, output)

            self.assertEqual(
                main_tex.read_text(encoding="utf-8"), main_tex_source
            )
            consumer_html = read_page(output, "blog/consumer")
            self.assertIn(
                '<a href="../../projects/app/index.html" '
                'class="mention mention-single-inlink">'
                "App Project</a>",
                consumer_html,
            )
            self.assertIn(
                '<a href="../../projects/app/index.html#intro" '
                'class="mention mention-single-inlink">'
                "Label link</a>",
                consumer_html,
            )
            self.assertRegex(
                consumer_html,
                r'<a href="\.\./\.\./projects/app/index\.html#autosec-\d+" '
                r'class="mention mention-single-inlink">'
                r"Heading link</a>",
            )
            self.assertIn("Hello from LaTeX target.", consumer_html)
            self.assertIn("Detail text.", consumer_html)
            self.assertNotIn("<h4", consumer_html)
            self.assertIn(
                'src="../../projects/app/dot.png"', consumer_html
            )
            self.assertNotIn("Introduction", consumer_html)

            app_html = read_page(output, "projects/app")
            self.assertEqual(inlink_titles(app_html), ["Consumer"])
            self.assertIn("literal [[blog/consumer]]", app_html)
            self.assertEqual(inlink_titles(consumer_html), [])
            self.assertEqual(
                (output / "projects" / "app" / "dot.png").read_bytes(),
                PNG_BYTES,
            )


if __name__ == "__main__":
    unittest.main()
