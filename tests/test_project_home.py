import os
import re
import tempfile
import unittest
from pathlib import Path

import yaml

from ieum.generator import GeneratorError, SiteGenerator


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


def write_structure(project: Path) -> None:
    config = project / "config"
    config.mkdir(parents=True, exist_ok=True)
    (config / "structure.yaml").write_text(
        "sections:\n"
        "  projects:\n"
        "    type: project\n",
        encoding="utf-8",
    )


def write_project(
    source: Path,
    name: str,
    *,
    status: str = "",
    tags: dict[str, list[str]] | None = None,
    descriptions: dict[str, str] | None = None,
    languages: tuple[str, ...] = ("ko",),
    updated_at: int = 100,
) -> Path:
    project_dir = source / "projects" / name
    project_dir.mkdir(parents=True, exist_ok=True)
    config: dict[str, object] = {}
    if status:
        config["status"] = status
    if tags is not None:
        config["tags"] = tags
    if descriptions is not None:
        config["description"] = descriptions
    (project_dir / "config.yaml").write_text(
        yaml.safe_dump(config, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )

    first_path = None
    for language in languages:
        path = project_dir / f"{language}.md"
        path.write_text(f"# {name} {language}\n", encoding="utf-8")
        os.utime(path, (updated_at, updated_at))
        if first_path is None:
            first_path = path
    assert first_path is not None
    return first_path


def project_group_keys(page_html: str) -> list[str]:
    return re.findall(
        r'<section class="project-group" data-status="([^"]+)">',
        page_html,
    )


class ProjectHomeTests(unittest.TestCase):
    def test_project_home_groups_by_shared_config_status(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_i18n_config(project)
            write_structure(project)

            write_project(
                source,
                "old-active",
                status="active",
                updated_at=100,
            )
            write_project(
                source,
                "new-active",
                status="active",
                descriptions={"ko": "관리 중"},
                tags={"ko": ["파이썬", "웹"]},
                updated_at=300,
            )
            write_project(
                source,
                "done",
                status="complete",
                languages=("ko", "en"),
                updated_at=200,
            )
            write_project(
                source,
                "idea",
                status="thinking",
                updated_at=250,
            )
            write_project(source, "unfiled", updated_at=150)

            result = SiteGenerator.generate(source, output)

            home = (
                output / "ko" / "projects" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertEqual(
                project_group_keys(home),
                ["active", "complete", "thinking", "uncategorized"],
            )
            self.assertNotIn("Recent posts", home)
            self.assertNotIn("More posts", home)
            self.assertNotIn("data-tags", home)

            active_start = home.index('data-status="active"')
            active_end = home.index("</section>", active_start)
            active_html = home[active_start:active_end]
            self.assertLess(
                active_html.index("new-active"),
                active_html.index("old-active"),
            )
            self.assertIn("관리 중", active_html)
            self.assertIn(
                '<li class="project-tag">파이썬</li>',
                active_html,
            )
            self.assertIn(
                '<li class="project-tag">웹</li>',
                active_html,
            )
            self.assertIn(
                "project status is missing; placed under 'uncategorized'",
                "\n".join(result.warnings),
            )

            en_home = (
                output / "en" / "projects" / "index.html"
            ).read_text(encoding="utf-8")
            done_start = en_home.index('data-status="complete"')
            done_end = en_home.index("</section>", done_start)
            self.assertIn("done en", en_home[done_start:done_end])
            self.assertNotIn("project-tag", en_home[done_start:done_end])

    def test_project_config_localizes_tags_and_description(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_i18n_config(project)
            write_structure(project)
            write_project(
                source,
                "managed",
                status="active",
                languages=("ko", "en"),
                tags={
                    "ko": ["파이썬", "웹"],
                    "en": ["python", "web"],
                },
                descriptions={
                    "ko": "관리 중",
                    "en": "Currently managed",
                },
            )

            SiteGenerator.generate(source, output)

            ko_home = (
                output / "ko" / "projects" / "index.html"
            ).read_text(encoding="utf-8")
            en_home = (
                output / "en" / "projects" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn("관리 중", ko_home)
            self.assertIn("파이썬", ko_home)
            self.assertIn("Currently managed", en_home)
            self.assertIn("python", en_home)
            self.assertNotIn("파이썬", en_home)

    def test_html_project_pages_are_copied_verbatim(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_i18n_config(project)
            write_structure(project)

            project_dir = source / "projects" / "type-lab"
            project_dir.mkdir(parents=True)
            (project_dir / "config.yaml").write_text(
                "status: active\n"
                "tags:\n"
                "  ko: [typography]\n"
                "description:\n"
                "  ko: 타이포그래피 실험실\n",
                encoding="utf-8",
            )
            html = (
                "<!doctype html>\n"
                '<html lang="ko">\n'
                "<head><title>Type Lab</title></head>\n"
                "<body><h1>Type Lab</h1></body>\n"
                "</html>\n"
            )
            (project_dir / "ko.html").write_text(html, encoding="utf-8")

            SiteGenerator.generate(source, output)

            page = (
                output / "ko" / "projects" / "type-lab" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertEqual(page, html)

            home = (
                output / "ko" / "projects" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn("Type Lab", home)
            self.assertIn("타이포그래피 실험실", home)
            self.assertIn("typography", home)

    def test_project_template_gets_grouped_context(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_i18n_config(project)
            write_structure(project)
            write_project(
                source,
                "managed",
                status="active",
                tags={"ko": ["파이썬", "웹"]},
                descriptions={"ko": "관리 중"},
            )
            templates = project / "config" / "templates"
            templates.mkdir(parents=True)
            (templates / "projects.html").write_text(
                '<html data-type="{{ section_type }}" '
                'data-home="{{ is_section_home }}">\n'
                "{% for group in project_groups %}"
                '<section data-group="{{ group.key }}">'
                "{% for item in group.projects %}"
                '<a data-local-tags="{{ item.tags | join(\',\') }}">'
                "{{ item.title }}</a>"
                "{% endfor %}</section>"
                "{% endfor %}\n"
                '<p class="all-tags">{{ all_project_tags | join(",") }}</p>\n'
                "{{ content }}\n"
                "</html>\n",
                encoding="utf-8",
            )

            SiteGenerator.generate(source, output)

            home = (
                output / "ko" / "projects" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn('data-type="project"', home)
            self.assertIn('data-home="True"', home)
            self.assertIn('data-group="active"', home)
            self.assertIn('data-local-tags="파이썬,웹"', home)
            self.assertIn(
                '<p class="all-tags">파이썬,웹</p>',
                home,
            )

            post = (
                output
                / "ko"
                / "projects"
                / "managed"
                / "index.html"
            ).read_text(encoding="utf-8")
            self.assertIn('data-type="project"', post)
            self.assertIn('data-home="False"', post)
            self.assertNotIn('data-group="active"', post)

    def test_hybrid_project_home_respects_project_groups_marker(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_i18n_config(project)
            write_structure(project)
            write_project(source, "managed", status="active")
            manual = source / "projects" / "home" / "ko.md"
            manual.parent.mkdir(parents=True)
            manual.write_text(
                "# Project Archive\n"
                "\n"
                "Intro paragraph.\n"
                "\n"
                "<!-- ieum:project-groups -->\n"
                "\n"
                "Footer paragraph.\n",
                encoding="utf-8",
            )

            SiteGenerator.generate(source, output)

            home = (
                output / "ko" / "projects" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertLess(
                home.index("Intro paragraph."),
                home.index('class="project-groups"'),
            )
            self.assertLess(
                home.index('class="project-groups"'),
                home.index("Footer paragraph."),
            )
            self.assertNotIn("<!-- ieum:project-groups -->", home)

    def test_rejects_invalid_project_config(self):
        cases = [
            ("invalid status", {"status": "archived"}),
            ("non-list tags", {"tags": "python"}),
            ("invalid description", {"description": 3}),
        ]
        for name, config in cases:
            with self.subTest(name=name):
                with tempfile.TemporaryDirectory() as temp_dir:
                    project = Path(temp_dir)
                    source = project / "content"
                    output = project / "dist"
                    write_i18n_config(project)
                    write_structure(project)
                    write_project(source, "managed")
                    config_path = (
                        source / "projects" / "managed" / "config.yaml"
                    )
                    config_path.write_text(
                        yaml.safe_dump(config),
                        encoding="utf-8",
                    )

                    with self.assertRaises(GeneratorError):
                        SiteGenerator.generate(source, output)

    def test_unknown_project_config_fields_warn(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            output = project / "dist"
            write_i18n_config(project)
            write_structure(project)
            write_project(source, "managed", status="active")
            config_path = source / "projects" / "managed" / "config.yaml"
            config_data = yaml.safe_load(
                config_path.read_text(encoding="utf-8")
            )
            config_data["extra"] = True
            config_path.write_text(
                yaml.safe_dump(config_data),
                encoding="utf-8",
            )

            result = SiteGenerator.generate(source, output)

            self.assertIn(
                "unknown project config field 'extra'",
                "\n".join(result.warnings),
            )


if __name__ == "__main__":
    unittest.main()
