from pathlib import Path
import subprocess

from ieum.converter.latex import polish_tex

class LatexConverter:
    def __init__(self):
        pass

    @staticmethod
    def convert_file(filename:str):
        _ = subprocess.run(["./use_lwarp.sh", filename], check=False)

    @staticmethod
    def convert_dir(dirpath:str, maintex:str = 'main.tex'):
        """
        build html file in given dirpath
        maintex should include its extension, i.e., '.tex'
        """
        dir = Path(dirpath)
        files = [p for p in dir.iterdir() if p.is_file()]
        polisher = polish_tex.Polisher()

        for file in files:
            if file.suffix == ".tex":
                polisher.open(str(file.absolute()))
                polisher.polish_oblivoir() # TODO change it for non-oblivoir
                polisher.close()

        LatexConverter.convert_file(str(Path(dirpath).joinpath(maintex)))

if __name__ == "__main__":
    import sys
    LatexConverter.convert_dir(sys.argv[1])
