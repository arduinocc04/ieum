"""
WARN This code is very unstable.

I didn't follow LaTeX's command syntax, that is, it doesn't support full LaTeX syntax.
e.g.: It doesn't support `\\usepackage{pkg1, pkg2}` or `\\usepackage{pkg}[2026/12/18]``
It only supports basic usage like `\\usepackage{pkg}` or `\\usepackage[option]{pkg}`

It isn't guaranteed also that it works with commands any other than `usepackage` or `documentclass`
"""

import re

type TexCmd = tuple[str, int, str, list[str], str]
# filename, line(from 1), basecommand, required arguments, option(entire)

class Parser:
    def __init__(self) -> None:
        pass

    @staticmethod
    def parse_arguments(entire_cmd:str) -> list[str]: # entire_cmd means raw text in texfile
        PATTERN = r"{.*?}" # TODO deal with \documentclass[a={b}]{c}
        matched = re.findall(PATTERN, entire_cmd)
        return [x[1:-1] for x in matched]

    @staticmethod
    def parse_option(entire_cmd:str) -> str:
        PATTERN = r"[.+]"
        match = re.search(PATTERN, entire_cmd)
        if match:
            return match.group(0)[1:-1]

        return ""

    @staticmethod
    def find_tex_cmds(filename:str, texfile:list[str], basecmd:str) -> list[TexCmd]: # basecmd means cmd without \ or args
        """
        WARN It only finds command that use entire line  
        """
        PATTERN = r"^\\\[?.*\]?" + basecmd + r"[{\[$].*"
        res:list[TexCmd] = []

        for i in range(len(texfile)):
            line = texfile[i].strip()
            match = re.fullmatch(PATTERN, line)
            if match:
                entire_cmd = match.group(0)
                opt = Parser.parse_option(entire_cmd)
                args = Parser.parse_arguments(entire_cmd)
                res.append((filename, i + 1, basecmd, args, opt)) # WARN count line # from 1

        return res

    @staticmethod
    def find_documentclass(filename:str, texfile:list[str]) -> TexCmd:
        tmp = Parser.find_tex_cmds(filename, texfile, "documentclass")
        if tmp:
            return tmp[0]

        return ("", 0, "", [], "")

    @staticmethod
    def find_usepackage(filename:str, texfile:list[str], package_name) -> TexCmd:
        packages = Parser.find_tex_cmds(filename, texfile, "usepackage")

        for _, line, basecmd, args, opt in packages:
            if package_name == args[0].strip():
                return (filename, line, basecmd, args, opt)

        return ("", 0, "", [], "")

    @staticmethod
    def findall_packages(filename:str, texfile:list[str]) -> list[str]:
        packages = Parser.find_tex_cmds(filename, texfile, "usepackage")

        return [x[3][0] for x in packages]

    @staticmethod
    def has_package(filename:str, texfile:list[str], package_name:str) -> bool:
        packages = Parser.find_tex_cmds(filename, texfile, "usepackage")

        for _, _, _, args, _ in packages:
            for arg in args:
                names = [name.strip() for name in arg.split(",")]
                if package_name in names:
                    return True

        return False

    @staticmethod
    def find_environments(filename:str, texfile:list[str], ename:str) -> list[tuple[int, int]]:
        """
        TODO Refactor
        """
        begins = Parser.find_tex_cmds(filename, texfile, "begin")
        ends = Parser.find_tex_cmds(filename, texfile, "end")
        if len(begins) == 0:
            return []

        b_i = 0
        e_i = 0
        res = []
        stack = []
        flag = False
        while b_i != len(begins) or e_i != len(ends):
            if not flag and begins[b_i][1] <= ends[e_i][1]:
                if begins[b_i][3][0] == ename:
                    stack.append(begins[b_i][1])

                b_i += 1
                if b_i == len(begins):
                    flag = True                    
            else:
                if ends[e_i][3][0] == ename:
                    res.append((stack.pop(), ends[e_i][1]))
                e_i += 1

        res.sort(key = lambda x:x[0]) # WARN TODO maybe there are overlaps
        return res

class Rewriter:
    def __init__(self):
        pass

    def open(self, _filename:str) -> None:
        if len(_filename) < 3 or _filename[-4:] != ".tex":
            raise NameError("Not tex file")

        with open(_filename, "r") as f:
            self._tex_file = f.readlines()

        self._filename = _filename

    @staticmethod
    def build_tex_cmd(_cmd:str, _args:list[str], _opt:str) -> str:
        args = "".join(["{" + x + "}" for x in _args])
        return f"\\{_cmd}[{_opt}]{args}"

    @staticmethod
    def build_tex_cmd_bycmd(cmd:TexCmd) -> str:
        args = "".join(["{" + x + "}" for x in cmd[-2]])
        return f"\\{cmd[-3]}[{cmd[-1]}]{args}"

    @staticmethod
    def add_opts(cmd:TexCmd, opts_to_add:str) -> TexCmd:
        new_opt = opts_to_add + "," + cmd[4]
        if new_opt[-1] == ',':
            new_opt = new_opt[:-1]

        return (cmd[0], cmd[1], cmd[2], cmd[3], new_opt)

    @staticmethod
    def str_to_lines(string:str) -> list[str]:
        return [x + "\n" for x in string.split("\n")]

    def replace_line(self, line:int, entire_cmd:str) -> None:
        self._tex_file[line - 1] = entire_cmd.rstrip() + "\n" # WARN line # counts from 1

    def append_lines_at(self, line:int, lines:list[str]) -> None: # lines should have \n at last
        self._tex_file = self._tex_file[:line - 1] + lines + self._tex_file[line - 1:] # WARN line # counts from 1

    def close(self) -> None:
        with open(self._filename, "w") as f:
            f.writelines(self._tex_file) # WARN it doesn't add newlines automatically

class Polisher(Rewriter):
    def __init__(self) -> None:
        super().__init__()

    def open(self, _filename:str) -> None:
        super().open(_filename)

    def add_documentclass_options(self, opts_to_add:str) -> None:
        documentclass_cmd = Parser.find_documentclass(self._filename, self._tex_file) 
        new_cmd = self.add_opts(documentclass_cmd, opts_to_add)
        self.replace_line(documentclass_cmd[1], self.build_tex_cmd_bycmd(new_cmd))

    def remove_comments(self) -> None:
        """
        WARN TODO It doesn't work in nested comment (I wonder if that happens though)
        """
        comments = Parser.find_environments(self._filename, self._tex_file, "comment")
        removed = 0
        for l, r in comments:
            for k in range(r - l + 1):
                del self._tex_file[(l - 1) - removed]
            removed += r - l + 1

    def polish_oblivoir(self) -> None:
        _, dc_line, _, dc_args, _ = Parser.find_documentclass(self._filename, self._tex_file)
        if not dc_args or dc_args[0].strip() != "oblivoir":
            self.remove_comments()
            return

        self.remove_comments()

        self.add_documentclass_options("lwarp,lwarpoption={mathjax},preload=inputenc,preloadoption=utf8")
        if "ifptex" not in Parser.findall_packages(self._filename, self._tex_file):
            self.append_lines_at(dc_line + 1, ["\\usepackage{ifptex}\n"])

        _, am_line, _, _, _ = Parser.find_usepackage(self._filename, self._tex_file, "amsmath")
        CMDS =r"""
\renewcommand{\xrightarrow}[2][]{%
  \overset{#2}{\underset{#1}{\longrightarrow}}%
}
\renewcommand{\underbrace}[2][]{%
  \overset{#2}{\underset{#1}{\longrightarrow}}%
}
\renewcommand{\overbrace}[2][]{%
  \overset{#2}{\underset{#1}{\longrightarrow}}%
}"""

        if am_line:
            self.append_lines_at(am_line + 1, self.str_to_lines(CMDS))

    def polish_non_oblivoir(self) -> None:
        self.remove_comments()
        _, dc_line, _, dc_args, _ = Parser.find_documentclass(
            self._filename, self._tex_file
        )
        if not dc_args or dc_args[0].strip() == "oblivoir":
            return

        if not Parser.has_package(self._filename, self._tex_file, "lwarp"):
            self.append_lines_at(dc_line + 1, ["\\usepackage[mathjax]{lwarp}\n"])

    def polish(self) -> None:
        _, _, _, dc_args, _ = Parser.find_documentclass(
            self._filename, self._tex_file
        )
        if not dc_args:
            self.remove_comments()
        elif dc_args[0].strip() == "oblivoir":
            self.polish_oblivoir()
        else:
            self.polish_non_oblivoir()

    def close(self) -> None:
        super().close()

if __name__ == "__main__":
    import sys

    filename = sys.argv[1]
    A = Polisher()
    A.open(filename)
    A.polish()
    A.close()
