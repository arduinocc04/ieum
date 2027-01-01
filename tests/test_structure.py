import tempfile
import unittest
from pathlib import Path

from ieum.generator import GeneratorError, SiteGenerator
from ieum.parser import MetadataError, PostMetadata


def write_structure_config(project: Path, content: str) -> Path:
    path = project / "config" / "structure.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def write_metadata_markdown(
    source_root: Path,
    relative_path: str,
    title: str,
    body: str,
) -> Path:
    path = source_root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        "lang: en\n"
        "---\n"
        f"# {title}\n"
        "\n"
        f"{body}\n",
        encoding="utf-8",
    )
    return path


class StructureConfigTests(unittest.TestCase):
    def test_page_section_skips_metadata_parsing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_structure_config(
                project,
                "default_type: article\n"
                "sections:\n"
                "  about:\n"
                "    type: page\n"
                "  blog:\n"
                "    type: article\n",
            )

            about = source / "about" / "about.md"
            about.parent.mkdir(parents=True)
            about.write_text(
                "# About\n\nNo front matter here.\n",
                encoding="utf-8",
            )
            write_metadata_markdown(
                source,
                "blog/post.md",
                "Post",
                "Post body.",
            )
            section_home = source / "blog" / "home"
            section_home.mkdir(parents=True)
            (section_home / "index.md").write_text(
                "- [Post](post/)\n",
                encoding="utf-8",
            )

            result = SiteGenerator.generate(source, output)

            about_page = (
                output / "about" / "about" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn('<html lang="und">', about_page)
            self.assertEqual(about_page.count("<h1"), 1)
            self.assertIn("<h1>About</h1>", about_page)
            self.assertIn("No front matter here.", about_page)

            by_source = {
                post.source_path.name: post for post in result.posts
            }
            self.assertEqual(
                by_source["about.md"].metadata,
                PostMetadata(lang="und"),
            )
            self.assertEqual(by_source["about.md"].title, "About")
            self.assertEqual(
                by_source["post.md"].metadata,
                PostMetadata(lang="en"),
            )
            self.assertEqual(by_source["post.md"].title, "Post")

    def test_page_section_does_not_parse_malformed_front_matter(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_structure_config(
                project,
                "sections:\n"
                "  about:\n"
                "    type: page\n",
            )

            about = source / "about" / "index.md"
            about.parent.mkdir(parents=True)
            about.write_text(
                "---\n"
                "title: [broken\n"
                "---\n"
                "Body text.\n",
                encoding="utf-8",
            )

            SiteGenerator.generate(source, output)

            page = (output / "about" / "index" / "index.html").read_text(
                encoding="utf-8"
            )
            self.assertIn("Body text.", page)
            self.assertIn("title: [broken", page)

    def test_default_type_applies_to_unlisted_sections(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_structure_config(
                project,
                "sections:\n"
                "  blog:\n"
                "    type: article\n",
            )

            page_path = source / "about" / "team.md"
            page_path.parent.mkdir(parents=True)
            page_path.write_text("Team page.\n", encoding="utf-8")

            result = SiteGenerator.generate(source, output)

            self.assertEqual(
                result.posts[0].metadata,
                PostMetadata(lang="und"),
            )
            self.assertEqual(result.posts[0].title, "team")

    def test_non_page_sections_still_require_metadata(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_structure_config(
                project,
                "sections:\n"
                "  blog:\n"
                "    type: article\n",
            )
            post = source / "blog" / "post.md"
            post.parent.mkdir(parents=True)
            post.write_text("Body without metadata.\n", encoding="utf-8")
            section_home = source / "blog" / "home"
            section_home.mkdir()
            (section_home / "index.md").write_text(
                "- [Post](post/)\n",
                encoding="utf-8",
            )

            with self.assertRaises(MetadataError):
                SiteGenerator.generate(source, output)

            self.assertFalse(output.exists())

    def test_page_section_in_i18n_layout_skips_metadata(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            config = project / "config"
            config.mkdir(parents=True)
            (config / "i18n.yaml").write_text(
                "default: ko\n"
                "languages:\n"
                "  ko: {}\n"
                "  en: {}\n",
                encoding="utf-8",
            )
            write_structure_config(
                project,
                "default_type: article\n"
                "sections:\n"
                "  about:\n"
                "    type: page\n",
            )
            about = source / "about" / "ko.md"
            about.parent.mkdir(parents=True)
            about.write_text("소개 본문.\n", encoding="utf-8")

            result = SiteGenerator.generate(source, output)

            page = (output / "ko" / "about" / "index.html").read_text(
                encoding="utf-8"
            )
            self.assertIn('<html lang="ko">', page)
            self.assertIn("<h1>about</h1>", page)
            self.assertIn("소개 본문.", page)
            self.assertEqual(result.posts[0].metadata.lang, "ko")

    def test_rejects_invalid_structure_configs(self):
        cases = [
            (
                "bad default type",
                "default_type: note\nsections: {}\n",
            ),
            ("missing sections", "default_type: page\n"),
            ("non-mapping sections", "sections: []\n"),
            (
                "missing section type",
                "sections:\n"
                "  about: {}\n",
            ),
            (
                "unknown section type",
                "sections:\n"
                "  about:\n"
                "    type: note\n",
            ),
        ]

        for name, config_text in cases:
            with self.subTest(name=name):
                with tempfile.TemporaryDirectory() as temp_dir:
                    project = Path(temp_dir)
                    source = project / "content"
                    source.mkdir()
                    output = project / "dist"
                    write_structure_config(project, config_text)

                    with self.assertRaises(GeneratorError):
                        SiteGenerator.generate(source, output)

                    self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
