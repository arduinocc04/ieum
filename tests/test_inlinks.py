import html
import re
import tempfile
import unittest
from collections import deque
from pathlib import Path

from ieum.generator import SiteGenerator
from ieum.generator.inlinks import compress_inlink_graph


def reachability(adjacency: dict[str, set[str]]) -> dict[str, set[str]]:
    result: dict[str, set[str]] = {}
    for start in adjacency:
        seen = {start}
        queue: deque[str] = deque([start])
        while queue:
            node = queue.popleft()
            for neighbor in adjacency[node]:
                if neighbor not in seen:
                    seen.add(neighbor)
                    queue.append(neighbor)
        result[start] = seen
    return result


def inlink_titles(page_html: str) -> list[str]:
    marker = '<section class="inlinks">'
    if marker not in page_html:
        return []
    section = page_html.split(marker, 1)[1].split("</section>", 1)[0]
    return [
        html.unescape(title)
        for title in re.findall(
            r'<li><a href="[^"]+">([^<]+)</a></li>',
            section,
        )
    ]


class InlinkCompressionTests(unittest.TestCase):
    def test_removes_redundant_edge_but_preserves_reachability(self):
        nodes = ["v", "a", "c"]
        edges = [("v", "a"), ("v", "c"), ("c", "a")]

        compressed = compress_inlink_graph(nodes, edges)

        self.assertEqual(compressed["v"], {"c"})
        self.assertEqual(compressed["c"], {"a"})
        self.assertEqual(
            reachability(compressed),
            reachability({
                "v": {"a", "c"},
                "c": {"a"},
                "a": set(),
            }),
        )

    def test_preserves_strongly_connected_cycle(self):
        nodes = ["a", "b", "c"]
        edges = [
            ("a", "b"),
            ("a", "c"),
            ("b", "a"),
            ("b", "c"),
            ("c", "a"),
            ("c", "b"),
        ]
        raw = {node: set() for node in nodes}
        for target, source in edges:
            raw[target].add(source)

        compressed = compress_inlink_graph(nodes, edges)

        self.assertEqual(reachability(compressed), reachability(raw))
        self.assertLess(
            sum(len(values) for values in compressed.values()),
            len(edges),
        )

    def test_virtual_page_can_compress_through_source_page(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            output = root / "output"
            source.mkdir()

            a = source / "blog" / "a.md"
            a.parent.mkdir(parents=True)
            a.write_text(
                "# A\n\n[[blog/c]] [[missing]]\n",
                encoding="utf-8",
            )
            c = source / "blog" / "c.md"
            c.write_text(
                "# C\n\n[[missing]]\n",
                encoding="utf-8",
            )

            SiteGenerator.generate(source, output)

            virtual_html = (
                output / "missing" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertEqual(inlink_titles(virtual_html), ["C"])

            c_html = (
                output / "blog" / "c" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertEqual(inlink_titles(c_html), ["A"])

            # A remains reachable from the virtual page via C's inlinks.
            self.assertEqual(
                inlink_titles(
                    output.joinpath(
                        "blog", "a", "index.html"
                    ).read_text(encoding="utf-8")
                ),
                [],
            )

    def test_parent_inlink_sums_scores_of_hidden_children(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            output = root / "output"
            blog = source / "blog"
            blog.mkdir(parents=True)
            (blog / "t.md").write_text("# T\n", encoding="utf-8")
            (blog / "b.md").write_text(
                "# B\n\n[[blog/t]]\n",
                encoding="utf-8",
            )
            (blog / "c.md").write_text(
                "# C\n\n[[blog/t]]\n",
                encoding="utf-8",
            )
            (blog / "a.md").write_text(
                "# A\n\n[[blog/t]] [[blog/t]] [[blog/c]]\n",
                encoding="utf-8",
            )

            SiteGenerator.generate(source, output)

            target_html = (
                output / "blog" / "t" / "index.html"
            ).read_text(encoding="utf-8")
            # Direct inlink A is compressed through C. C inherits A's
            # two-reference score, so it sorts before B.
            self.assertEqual(inlink_titles(target_html), ["C", "B"])

            c_html = (
                output / "blog" / "c" / "index.html"
            ).read_text(encoding="utf-8")
            self.assertEqual(inlink_titles(c_html), ["A"])


if __name__ == "__main__":
    unittest.main()
