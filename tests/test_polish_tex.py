import tempfile
import unittest
from pathlib import Path

from ieum.converter.latex import polish_tex


class PolisherTests(unittest.TestCase):
    def _polish(self, source: str, method: str = "polish") -> str:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "main.tex"
            path.write_text(source, encoding="utf-8")

            polisher = polish_tex.Polisher()
            polisher.open(str(path))
            getattr(polisher, method)()
            polisher.close()

            return path.read_text(encoding="utf-8")

    def test_non_oblivoir_inserts_lwarp_after_documentclass(self):
        source = (
            "% ieum:metadata\n"
            "% title: Article\n"
            "% lang: en\n"
            "% ieum:end\n"
            "\\documentclass[12pt]{article}\n"
            "\\usepackage{graphicx}\n"
            "\\begin{document}\n"
            "Hello\n"
            "\\end{document}\n"
        )

        result = self._polish(source)

        self.assertIn(
            "\\documentclass[12pt]{article}\n"
            "\\usepackage[mathjax]{lwarp}\n"
            "\\usepackage{graphicx}\n",
            result,
        )
        self.assertIn("% ieum:metadata\n", result)
        self.assertNotIn("ifptex", result)
        self.assertNotIn("preload=inputenc", result)
        self.assertNotIn("\\renewcommand{\\xrightarrow}", result)

    def test_non_oblivoir_does_not_duplicate_existing_lwarp(self):
        for lwarp_usepackage in (
            "\\usepackage{lwarp}",
            "\\usepackage[mathjax]{lwarp}",
            "\\usepackage{graphicx,lwarp}",
        ):
            with self.subTest(usepackage=lwarp_usepackage):
                source = (
                    "\\documentclass{article}\n"
                    f"{lwarp_usepackage}\n"
                    "\\begin{document}\n"
                    "Hello\n"
                    "\\end{document}\n"
                )

                result = self._polish(source)

                self.assertEqual(result, source)

    def test_non_oblivoir_removes_comment_environments(self):
        source = (
            "\\documentclass{article}\n"
            "\\begin{comment}\n"
            "hidden\n"
            "\\end{comment}\n"
            "\\begin{document}\n"
            "Hello\n"
            "\\end{document}\n"
        )

        result = self._polish(source, "polish_non_oblivoir")

        self.assertNotIn("hidden", result)
        self.assertNotIn("\\begin{comment}", result)
        self.assertIn("\\usepackage[mathjax]{lwarp}\n", result)

    def test_missing_documentclass_does_not_insert_lwarp(self):
        source = (
            "% ieum:metadata\n"
            "% title: Fragment\n"
            "% lang: en\n"
            "% ieum:end\n"
            "\\section{Included}\n"
        )

        result = self._polish(source)

        self.assertEqual(result, source)

    def test_dispatcher_keeps_oblivoir_polishing(self):
        source = (
            "\\documentclass{oblivoir}\n"
            "\\usepackage{amsmath}\n"
            "\\begin{document}\n"
            "Hello\n"
            "\\end{document}\n"
        )

        result = self._polish(source)

        self.assertIn(
            "\\documentclass[lwarp,lwarpoption={mathjax},"
            "preload=inputenc,preloadoption=utf8]{oblivoir}",
            result,
        )
        self.assertIn("\\usepackage{ifptex}\n", result)
        self.assertNotIn("\\usepackage[mathjax]{lwarp}", result)


if __name__ == "__main__":
    unittest.main()
