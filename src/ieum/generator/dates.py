from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass(frozen=True)
class PageDates:
    published_at: Optional[float] = None
    updated_at: Optional[float] = None


class GitDateResolver:
    def __init__(self, source_root: Path) -> None:
        self.source_root = source_root
        self.git_root: Optional[Path] = None
        self._cache: dict[Path, PageDates] = {}

        try:
            completed = subprocess.run(
                ["git", "-C", str(source_root), "rev-parse", "--show-toplevel"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                check=False,
            )
        except OSError:
            return

        if completed.returncode == 0:
            value = completed.stdout.strip()
            if value:
                self.git_root = Path(value).resolve()

    def resolve(self, source_path: Path) -> PageDates:
        path = source_path.resolve()
        cached = self._cache.get(path)
        if cached is not None:
            return cached

        published = self._git_timestamp(path, first_add=True)
        updated = self._git_timestamp(path, first_add=False)

        try:
            mtime = path.stat().st_mtime
        except OSError:
            mtime = None

        result = PageDates(
            published_at=published if published is not None else mtime,
            updated_at=updated if updated is not None else mtime,
        )
        self._cache[path] = result
        return result

    def _git_timestamp(
        self,
        source_path: Path,
        *,
        first_add: bool,
    ) -> Optional[float]:
        if self.git_root is None:
            return None
        try:
            relative = source_path.relative_to(self.git_root).as_posix()
        except ValueError:
            return None

        if first_add:
            command = [
                "git",
                "-C",
                str(self.git_root),
                "log",
                "--follow",
                "--format=%ct",
                "--diff-filter=A",
                "--",
                relative,
            ]
        else:
            command = [
                "git",
                "-C",
                str(self.git_root),
                "log",
                "-1",
                "--follow",
                "--format=%ct",
                "--",
                relative,
            ]

        try:
            completed = subprocess.run(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                check=False,
            )
        except OSError:
            return None
        if completed.returncode != 0:
            return None

        values = [
            line.strip()
            for line in completed.stdout.splitlines()
            if line.strip()
        ]
        if not values:
            return None
        raw_value = values[-1] if first_add else values[0]
        try:
            return float(raw_value)
        except ValueError:
            return None
