from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from jinja2 import (
    Environment,
    FileSystemLoader,
    StrictUndefined,
    TemplateError,
    TemplateNotFound,
    select_autoescape,
)


class TemplateRenderError(RuntimeError):
    """Raised when a user template cannot be loaded or rendered."""


class TemplateManager:
    def __init__(self, template_dir: Path) -> None:
        self.template_dir = template_dir
        self.environment = Environment(
            loader=FileSystemLoader(str(template_dir)),
            autoescape=select_autoescape(
                enabled_extensions=("html",),
                default_for_string=True,
                default=True,
            ),
            undefined=StrictUndefined,
            auto_reload=False,
        )

    def render_if_available(
        self,
        section: str,
        context: dict[str, Any],
    ) -> str | None:
        selected = self._select_template(section)
        if selected is None:
            return None

        try:
            template = self.environment.get_template(selected)
            return template.render(**context)
        except TemplateError as exc:
            raise TemplateRenderError(
                f"{self.template_dir / selected}: {exc}"
            ) from exc

    def _has_template(self, name: str) -> bool:
        if not name or Path(name).name != name or "/" in name or "\\" in name:
            return False
        try:
            self.environment.loader.get_source(self.environment, name)
        except TemplateNotFound:
            return False
        return True

    def _select_template(self, section: str) -> str | None:
        if section:
            section_template = f"{section}.html"
            if self._has_template(section_template):
                return section_template

        if self._has_template("default.html"):
            return "default.html"
        return None


def find_template_dir(
    source_root: Path,
    config_path: Optional[Path] = None,
) -> Optional[Path]:
    candidates: list[Path] = []
    if config_path is not None:
        candidates.append(config_path.parent / "templates")
    candidates.extend(
        [
            source_root.parent / "config" / "templates",
            source_root / "config" / "templates",
            Path.cwd() / "config" / "templates",
        ]
    )

    seen: set[Path] = set()
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        if resolved.is_dir():
            return resolved
    return None
