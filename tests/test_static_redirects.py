import tempfile
import unittest
from pathlib import Path

from ieum.generator import SiteGenerator


def write_project(project: Path) -> Path:
    source = project / "content"
    source.mkdir()
    config = project / "config"
    config.mkdir()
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
        "  about:\n"
        "    type: page\n"
        "  blog:\n"
        "    type: article\n"
        "  projects:\n"
        "    type: project\n",
        encoding="utf-8",
    )
    home = config / "home"
    home.mkdir()
    (home / "ko.md").write_text("Global home.\n", encoding="utf-8")

    post = source / "blog" / "post.md"
    post.parent.mkdir(parents=True)
    post.write_text(
        "---\ntitle: Post\nlang: ko\n---\nPost body.\n",
        encoding="utf-8",
    )
    blog_home = source / "blog" / "home"
    blog_home.mkdir()
    (blog_home / "ko.md").write_text(
        "Blog home.\n",
        encoding="utf-8",
    )

    project_page = source / "projects" / "app" / "en.md"
    project_page.parent.mkdir(parents=True)
    project_page.write_text(
        "---\ntitle: App\n---\nProject body.\n",
        encoding="utf-8",
    )
    projects_home = source / "projects" / "home"
    projects_home.mkdir()
    (projects_home / "en.md").write_text(
        "Projects home.\n",
        encoding="utf-8",
    )

    about = source / "about" / "en.md"
    about.parent.mkdir(parents=True)
    about.write_text("About body.\n", encoding="utf-8")
    return source


class StaticRedirectTests(unittest.TestCase):
    def test_emits_root_and_missing_language_redirects(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = write_project(project)
            output = project / "dist"

            result = SiteGenerator.generate(
                source,
                output,
                static_i18n_redirects=True,
            )

            root_page = (output / "index.html").read_text(encoding="utf-8")
            self.assertIn(
                'content="0; url=ko/index.html"',
                root_page,
            )
            self.assertIn('{"ko": "ko/index.html"}', root_page)

            en_blog_home = (
                output / "en" / "blog" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn(
                'window.location.replace("../../ko/blog/index.html")',
                en_blog_home,
            )

            ko_projects_home = (
                output / "ko" / "projects" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn(
                'window.location.replace("../../en/projects/index.html")',
                ko_projects_home,
            )

            ko_about = (
                output / "ko" / "about" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn(
                'window.location.replace("../../en/about/index.html")',
                ko_about,
            )

            en_post = (
                output / "en" / "blog" / "post" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn(
                'window.location.replace('
                '"../../../ko/blog/post/index.html")',
                en_post,
            )

            real_blog_home = (
                output / "ko" / "blog" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn("Blog home.", real_blog_home)
            self.assertNotIn("window.location.replace", real_blog_home)

            relative_redirects = {
                path.relative_to(output).as_posix()
                for path in result.redirect_pages
            }
            self.assertIn("index.html", relative_redirects)
            self.assertIn("en/index.html", relative_redirects)
            self.assertIn("jp/index.html", relative_redirects)
            self.assertIn("en/blog/index.html", relative_redirects)
            self.assertIn("ko/projects/index.html", relative_redirects)
            self.assertIn("ko/about/index.html", relative_redirects)
            self.assertIn(
                "en/blog/post/index.html",
                relative_redirects,
            )

    def test_static_redirects_are_opt_in(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = write_project(project)
            output = project / "dist"

            result = SiteGenerator.generate(source, output)

            self.assertFalse((output / "index.html").exists())
            self.assertFalse((output / "en" / "blog" / "index.html").exists())
            self.assertEqual(result.redirect_pages, [])


if __name__ == "__main__":
    unittest.main()
