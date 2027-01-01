import tempfile
import unittest
from pathlib import Path

from ieum.generator import GeneratorError, SiteGenerator


def write_i18n_config(project: Path) -> None:
    path = project / "config" / "i18n.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "default: ko\n"
        "languages:\n"
        "  ko: {}\n"
        "  en: {}\n"
        "  jp: {}\n",
        encoding="utf-8",
    )


class HomepageGenerationTests(unittest.TestCase):
    def test_i18n_homepages_support_markdown_html_and_language_dirs(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_i18n_config(project)
            home = project / "config" / "home"
            home.mkdir(parents=True)
            (home / "ko.md").write_text(
                "# 안녕하세요\n\n한국어 홈입니다.\n",
                encoding="utf-8",
            )
            (home / "en.html").write_text(
                "<!doctype html><html><body>English home</body></html>\n",
                encoding="utf-8",
            )
            jp_dir = home / "jp"
            jp_dir.mkdir()
            (jp_dir / "landing.md").write_text(
                "日本語ホーム\n",
                encoding="utf-8",
            )
            (jp_dir / "style.css").write_text(
                "body { color: red; }\n",
                encoding="utf-8",
            )
            source.mkdir()

            result = SiteGenerator.generate(source, output)

            ko_page = (output / "ko" / "index.html").read_text(
                encoding="utf-8"
            )
            self.assertIn('<html lang="ko">', ko_page)
            self.assertIn(">안녕하세요</h1>", ko_page)
            self.assertEqual(
                (output / "en" / "index.html").read_text(encoding="utf-8"),
                "<!doctype html><html><body>English home</body></html>\n",
            )
            jp_page = (output / "jp" / "index.html").read_text(
                encoding="utf-8"
            )
            self.assertIn("日本語ホーム", jp_page)
            self.assertEqual(
                (output / "jp" / "style.css").read_text(encoding="utf-8"),
                "body { color: red; }\n",
            )
            self.assertEqual(
                {post.logical_id for post in result.posts},
                {""},
            )
            self.assertEqual(
                {post.language for post in result.posts},
                {"ko", "en", "jp"},
            )

    def test_i18n_homepage_directory_layout_does_not_become_regular_page(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            write_i18n_config(project)
            home = project / "config" / "home"
            home.mkdir(parents=True)
            (home / "ko.md").write_text("Home\n", encoding="utf-8")
            post = project / "blog" / "post.md"
            post.parent.mkdir(parents=True)
            post.write_text(
                "---\nlang: ko\n---\n# Post\n\nBody.\n",
                encoding="utf-8",
            )
            with tempfile.TemporaryDirectory() as output_dir:
                output = Path(output_dir) / "dist"
                SiteGenerator.generate(project, output)

                self.assertFalse(
                    (
                        output
                        / "ko"
                        / "config"
                        / "home"
                        / "index.html"
                    ).exists()
                )
                self.assertTrue((output / "ko" / "index.html").is_file())
                self.assertTrue(
                    (
                        output
                        / "ko"
                        / "blog"
                        / "post"
                        / "index.html"
                    ).is_file()
                )

    def test_rejects_conflicting_homepage_sources(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            write_i18n_config(project)
            home = project / "config" / "home"
            language_dir = home / "ko"
            language_dir.mkdir(parents=True)
            (home / "ko.md").write_text("File home\n", encoding="utf-8")
            (language_dir / "index.html").write_text(
                "<html></html>\n",
                encoding="utf-8",
            )
            source = project / "content"
            source.mkdir()

            with self.assertRaisesRegex(
                GeneratorError, "multiple homepage files"
            ):
                SiteGenerator.generate(source, project / "dist")

    def test_rejects_unknown_homepage_language(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            write_i18n_config(project)
            home = project / "config" / "home"
            home.mkdir(parents=True)
            (home / "fr.md").write_text("Bonjour\n", encoding="utf-8")
            source = project / "content"
            source.mkdir()

            with self.assertRaisesRegex(
                GeneratorError, "not listed in the i18n config"
            ):
                SiteGenerator.generate(source, project / "dist")

    def test_non_i18n_homepage_outputs_root_index(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            source.mkdir()
            home = project / "config" / "home"
            home.mkdir(parents=True)
            (home / "index.md").write_text(
                "Welcome to the site.\n",
                encoding="utf-8",
            )
            output = project / "dist"

            result = SiteGenerator.generate(source, output)

            page = (output / "index.html").read_text(encoding="utf-8")
            self.assertIn('<html lang="und">', page)
            self.assertIn("Welcome to the site.", page)
            self.assertEqual(len(result.posts), 1)
            self.assertEqual(result.posts[0].source_format, "markdown")

    def test_homepage_collision_with_regular_page_is_an_error(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            write_i18n_config(project)
            source = project / "content"
            source.mkdir()
            (source / "ko.md").write_text(
                "---\nlang: ko\n---\n# Root\n\nBody.\n",
                encoding="utf-8",
            )
            home = project / "config" / "home"
            home.mkdir(parents=True)
            (home / "ko.md").write_text("Home\n", encoding="utf-8")

            with self.assertRaisesRegex(
                GeneratorError, "index.html collision"
            ):
                SiteGenerator.generate(source, project / "dist")

    def test_i18n_section_homepages_for_article_and_project(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_i18n_config(project)
            config = project / "config"
            (config / "structure.yaml").write_text(
                "sections:\n"
                "  about:\n"
                "    type: page\n"
                "  blog:\n"
                "    type: article\n"
                "  projects:\n"
                "    type: project\n",
                encoding="utf-8",
            )

            blog_post = source / "blog" / "post.md"
            blog_post.parent.mkdir(parents=True)
            blog_post.write_text(
                "---\nlang: ko\n---\n# Post\n\nBody.\n",
                encoding="utf-8",
            )
            blog_home = source / "blog" / "home"
            blog_home.mkdir()
            (blog_home / "ko.md").write_text(
                "- [Post](post/)\n",
                encoding="utf-8",
            )

            project_page = source / "projects" / "app" / "en.md"
            project_page.parent.mkdir(parents=True)
            project_page.write_text(
                "---\n---\n# App\n\nProject body.\n",
                encoding="utf-8",
            )
            project_home = source / "projects" / "home" / "en"
            project_home.mkdir(parents=True)
            (project_home / "landing.html").write_text(
                "<!doctype html><html><body>Projects home</body></html>\n",
                encoding="utf-8",
            )
            (project_home / "style.css").write_text(
                "body { color: blue; }\n",
                encoding="utf-8",
            )

            about = source / "about" / "en.md"
            about.parent.mkdir(parents=True)
            about.write_text("About body.\n", encoding="utf-8")

            result = SiteGenerator.generate(source, output)

            blog_page = (output / "ko" / "blog" / "index.html").read_text(
                encoding="utf-8"
            )
            self.assertIn("Post", blog_page)
            self.assertIn('href="post/"', blog_page)
            self.assertFalse(
                (output / "ko" / "blog" / "home").exists()
            )

            project_page_html = (
                output / "en" / "projects" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn("Projects home", project_page_html)
            self.assertIn(
                'href="app/index.html"',
                project_page_html,
            )
            self.assertEqual(
                (
                    output / "en" / "projects" / "style.css"
                ).read_text(encoding="utf-8"),
                "body { color: blue; }\n",
            )

            pages = {
                (post.logical_id, post.language): post
                for post in result.posts
            }
            self.assertIn(("blog", "ko"), pages)
            self.assertIn(("projects", "en"), pages)

    def test_article_section_gets_generated_homepage_for_active_language(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_i18n_config(project)
            (project / "config" / "structure.yaml").write_text(
                "sections:\n"
                "  blog:\n"
                "    type: article\n",
                encoding="utf-8",
            )
            post = source / "blog" / "post.md"
            post.parent.mkdir(parents=True)
            post.write_text(
                "---\nlang: ko\n---\n# Post\n\nBody.\n",
                encoding="utf-8",
            )

            SiteGenerator.generate(source, output)

            homepage = (
                output / "ko" / "blog" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn("Recent posts", homepage)
            self.assertIn(">Post</a>", homepage)
            self.assertIn('href="post/index.html"', homepage)

    def test_section_rejects_multiple_homepage_sources(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            write_i18n_config(project)
            (project / "config" / "structure.yaml").write_text(
                "sections:\n"
                "  blog:\n"
                "    type: article\n",
                encoding="utf-8",
            )
            post = source / "blog" / "post.md"
            post.parent.mkdir(parents=True)
            post.write_text(
                "---\nlang: ko\n---\n# Post\n\nBody.\n",
                encoding="utf-8",
            )
            home = source / "blog" / "home"
            language_dir = home / "ko"
            language_dir.mkdir(parents=True)
            (home / "ko.md").write_text("Home\n", encoding="utf-8")
            (language_dir / "index.html").write_text(
                "<html></html>\n",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(
                GeneratorError, "multiple homepage files"
            ):
                SiteGenerator.generate(source, project / "dist")

    def test_non_i18n_section_homepage_uses_index_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            (project / "config").mkdir()
            (project / "config" / "structure.yaml").write_text(
                "sections:\n"
                "  blog:\n"
                "    type: article\n",
                encoding="utf-8",
            )
            post = source / "blog" / "post.md"
            post.parent.mkdir(parents=True)
            post.write_text(
                "---\nlang: en\n---\n# Post\n\nBody.\n",
                encoding="utf-8",
            )
            home = source / "blog" / "home"
            home.mkdir()
            (home / "index.md").write_text(
                "- [Post](post/)\n",
                encoding="utf-8",
            )

            SiteGenerator.generate(source, output)

            section_page = (
                output / "blog" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn('href="post/"', section_page)
            self.assertFalse((output / "blog" / "home").exists())


if __name__ == "__main__":
    unittest.main()
