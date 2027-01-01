from __future__ import annotations

import tempfile
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Optional, Union

from ieum.generator import GenerationResult, SiteGenerator
from ieum.generator.i18n import (
    I18nConfig,
    find_i18n_config,
    load_i18n_config,
)
from ieum.server.http import SiteRequestHandler
from ieum.server.routes import RouteIndex


class SiteServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        source_dir: Union[str, Path],
    ) -> None:
        self.source_root = Path(source_dir).resolve()
        self._temp_dir = tempfile.TemporaryDirectory(
            prefix="ieum-server-"
        )
        self.output_root = Path(self._temp_dir.name) / "site"
        self._closed = False

        try:
            self.result: GenerationResult = SiteGenerator.generate(
                self.source_root,
                self.output_root,
            )
            config_path = find_i18n_config(self.source_root)
            self.i18n: Optional[I18nConfig] = (
                load_i18n_config(config_path)
                if config_path is not None
                else None
            )
            self.routes = RouteIndex.from_generation(
                self.output_root,
                self.result,
                self.i18n,
            )
            super().__init__(server_address, SiteRequestHandler)
        except BaseException:
            self._cleanup()
            raise

    def server_close(self) -> None:
        try:
            super().server_close()
        finally:
            self._cleanup()

    def _cleanup(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._temp_dir.cleanup()


def create_server(
    source_dir: Union[str, Path],
    *,
    host: str = "127.0.0.1",
    port: int = 8000,
) -> SiteServer:
    return SiteServer((host, port), source_dir)
