from pathlib import Path

from markdown_it import MarkdownIt
from mdit_py_plugins.texmath import texmath_plugin

class MdConverter:
    def __init__(self):
        pass

    @staticmethod
    def render(source: str) -> str:
        md = MarkdownIt().enable("table").use(texmath_plugin, delimiters="dollars")
        return md.render(source)

    @staticmethod
    def convert_file(filename:str):
        f_path = Path(filename)

        with open(filename, "r") as f:
            md_raw = "".join(f.readlines())

        with open(f_path.parent.joinpath(f_path.stem + ".html"), "w") as f:
            f.write(MdConverter.render(md_raw))

    @staticmethod
    def convert_dir(dirpath:str, mainmd:str):
        pass

if __name__ == "__main__":
    import sys
    MdConverter.convert_file(sys.argv[1])
