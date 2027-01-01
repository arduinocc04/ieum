import http.client
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Optional

from ieum.parser import MetadataError
from ieum.server import SiteServer, create_server


DEFAULT_TEMPLATE = """<!doctype html>
<html lang="{{ lang }}">
<head><title>{{ title }}</title></head>
<body>
  <div class="main-yorha" data-language="{{ language }}"
       data-logical-id="{{ logical_id }}">
    <h1>{{ title }}</h1>
    {{ content }}
  </div>
</body>
</html>
"""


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
        "    type: article\n",
        encoding="utf-8",
    )
    templates = config / "templates"
    templates.mkdir()
    (templates / "default.html").write_text(
        DEFAULT_TEMPLATE,
        encoding="utf-8",
    )
    home = config / "home"
    home.mkdir()
    (home / "ko.md").write_text("Korean home body.\n", encoding="utf-8")
    (home / "en.html").write_text(
        "<!doctype html><html><body>English raw home</body></html>\n",
        encoding="utf-8",
    )

    post = source / "blog" / "post.md"
    post.parent.mkdir(parents=True)
    post.write_text(
        "---\n"
        "lang: ko\n"
        "---\n"
        "# Test Post\n"
        "\n"
        "Post body.\n",
        encoding="utf-8",
    )
    section_home = source / "blog" / "home"
    section_home.mkdir(parents=True)
    (section_home / "ko.md").write_text(
        "- [Test Post](post/)\n",
        encoding="utf-8",
    )
    about = source / "about" / "en.md"
    about.parent.mkdir(parents=True)
    about.write_text("About body without metadata.\n", encoding="utf-8")
    return source


class RunningServer:
    def __init__(self, server: SiteServer) -> None:
        self.server = server
        self.thread = threading.Thread(
            target=server.serve_forever,
            daemon=True,
        )

    def __enter__(self) -> "RunningServer":
        self.thread.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.server.shutdown()
        self.thread.join(timeout=2)
        self.server.server_close()

    def request(
        self,
        path: str,
        *,
        method: str = "GET",
        headers: Optional[dict[str, str]] = None,
    ) -> tuple[int, dict[str, str], bytes]:
        host, port = self.server.server_address[:2]
        connection = http.client.HTTPConnection(host, port, timeout=5)
        try:
            connection.request(method, path, headers=headers or {})
            response = connection.getresponse()
            body = response.read()
            response_headers = {
                name.lower(): value
                for name, value in response.getheaders()
            }
            return response.status, response_headers, body
        finally:
            connection.close()


class ServerTests(unittest.TestCase):
    def test_serves_generated_i18n_site_and_homepages(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = write_project(project)
            server = create_server(source, host="127.0.0.1", port=0)

            with RunningServer(server) as running:
                status, headers, _ = running.request("/")
                self.assertEqual(status, 307)
                self.assertEqual(headers["location"], "/ko/")

                status, headers, _ = running.request(
                    "/",
                    headers={"Accept-Language": "en-US,en;q=0.9"},
                )
                self.assertEqual(status, 307)
                self.assertEqual(headers["location"], "/en/")

                status, headers, body = running.request("/ko/")
                self.assertEqual(status, 200)
                self.assertIn("text/html", headers["content-type"])
                self.assertIn("Korean home body.", body.decode("utf-8"))
                self.assertIn(
                    'data-language="ko"',
                    body.decode("utf-8"),
                )

                status, _, body = running.request("/en/")
                self.assertEqual(status, 200)
                self.assertEqual(
                    body.decode("utf-8"),
                    "<!doctype html><html><body>"
                    "English raw home</body></html>\n",
                )

                status, _, body = running.request("/ko/blog/post/")
                self.assertEqual(status, 200)
                page = body.decode("utf-8")
                self.assertIn("<title>Test Post</title>", page)
                self.assertIn("Post body.", page)

                status, _, body = running.request("/ko/blog/")
                self.assertEqual(status, 200)
                self.assertIn(
                    'href="post/"',
                    body.decode("utf-8"),
                )

                status, _, body = running.request(
                    "/ko/blog/post/index.html"
                )
                self.assertEqual(status, 200)
                self.assertIn("Post body.", body.decode("utf-8"))

                status, headers, _ = running.request("/ko/blog/post")
                self.assertEqual(status, 308)
                self.assertEqual(
                    headers["location"],
                    "/ko/blog/post/",
                )

                status, _, body = running.request("/en/about/")
                self.assertEqual(status, 200)
                self.assertIn(
                    "About body without metadata.",
                    body.decode("utf-8"),
                )

                status, headers, _ = running.request("/en/about")
                self.assertEqual(status, 308)
                self.assertEqual(headers["location"], "/en/about/")

    def test_missing_i18n_routes_fallback_without_breaking_client_fetch(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = write_project(project)
            server = create_server(source, host="127.0.0.1", port=0)

            with RunningServer(server) as running:
                status, headers, _ = running.request(
                    "/en/blog/post/"
                )
                self.assertEqual(status, 307)
                self.assertEqual(
                    headers["location"],
                    "/ko/blog/post/",
                )

                status, _, _ = running.request(
                    "/en/blog/post/",
                    headers={"Sec-Fetch-Mode": "same-origin"},
                )
                self.assertEqual(status, 404)

                status, headers, _ = running.request("/jp/")
                self.assertEqual(status, 307)
                self.assertEqual(headers["location"], "/ko/")

                status, _, _ = running.request(
                    "/jp/",
                    headers={"Sec-Fetch-Mode": "cors"},
                )
                self.assertEqual(status, 404)

                status, headers, _ = running.request(
                    "/en/blog/post/",
                    headers={"Sec-Fetch-Mode": "navigate"},
                )
                self.assertEqual(status, 307)
                self.assertEqual(
                    headers["location"],
                    "/ko/blog/post/",
                )

    def test_head_errors_and_path_traversal(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = write_project(project)
            server = create_server(source, host="127.0.0.1", port=0)

            with RunningServer(server) as running:
                status, headers, body = running.request(
                    "/ko/",
                    method="HEAD",
                )
                self.assertEqual(status, 200)
                self.assertEqual(body, b"")
                self.assertGreater(int(headers["content-length"]), 0)

                status, headers, _ = running.request(
                    "/ko/",
                    method="POST",
                )
                self.assertEqual(status, 405)
                self.assertEqual(headers["allow"], "GET, HEAD")

                status, _, _ = running.request("/does-not-exist/")
                self.assertEqual(status, 404)

                status, _, _ = running.request(
                    "/%2e%2e/config/i18n.yaml"
                )
                self.assertEqual(status, 400)

                status, _, _ = running.request(
                    "/ko/blog/post/../../config/i18n.yaml"
                )
                self.assertEqual(status, 400)

    def test_builds_only_once_at_startup(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = write_project(project)
            server = create_server(source, host="127.0.0.1", port=0)

            with RunningServer(server) as running:
                status, _, before = running.request("/ko/blog/post/")
                self.assertEqual(status, 200)
                self.assertIn("Test Post", before.decode("utf-8"))

                (source / "blog" / "post.md").write_text(
                    "---\n"
                    "lang: ko\n"
                    "---\n"
                    "# Changed Title\n"
                    "\n"
                    "Changed body.\n",
                    encoding="utf-8",
                )

                status, _, after = running.request("/ko/blog/post/")
                self.assertEqual(status, 200)
                self.assertIn("Test Post", after.decode("utf-8"))
                self.assertNotIn("Changed body.", after.decode("utf-8"))

    def test_serves_non_i18n_root_homepage(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = project / "content"
            source.mkdir()
            home = project / "config" / "home"
            home.mkdir(parents=True)
            (home / "index.html").write_text(
                "<!doctype html><html><body>Root home</body></html>\n",
                encoding="utf-8",
            )
            server = create_server(source, host="127.0.0.1", port=0)

            with RunningServer(server) as running:
                status, _, body = running.request("/")
                self.assertEqual(status, 200)
                self.assertIn("Root home", body.decode("utf-8"))

                status, _, _ = running.request("/ko/")
                self.assertEqual(status, 404)

    def test_startup_fails_when_generation_fails(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            source = write_project(project)
            (source / "blog" / "post.md").write_text(
                "Missing metadata.\n",
                encoding="utf-8",
            )

            with self.assertRaises(MetadataError):
                create_server(source, host="127.0.0.1", port=0)


if __name__ == "__main__":
    unittest.main()
