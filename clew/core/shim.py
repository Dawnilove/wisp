"""Windows(`clew.cmd` + `run.py`) 및 POSIX(`clew`) 실행 shim 생성과 소유권 판별."""

import ast
import os
import re
import shlex
from pathlib import Path

from clew.core.adapters import repo_root
from clew.core.atomic import is_link
from clew.core.paths import clew_dir

_SHIM_MARK = "rem clew-shim"
_POSIX_SHIM_MARK = "# clew-shim"
_RUN_MARK = "# clew-run"
_SHIM_TAIL = '-P -X utf8 "%~dp0run.py" %* && ((goto) 2>nul & cmd /c exit 0) || ((goto) 2>nul & cmd /c exit 1)'
_POSIX_SHIM_TAIL = '-P -X utf8 -m clew "$@"'
_SHIM_CMD_RE = re.compile(r'^(py -3|"[^"\r\n]+") ' + re.escape(_SHIM_TAIL) + r'$')
_POSIX_SHEBANGS = ("#!/bin/sh", "#!/usr/bin/env sh", "#!/usr/bin/env python3")


def shim_file() -> Path:
    return clew_dir() / "bin" / ("clew.cmd" if os.name == "nt" else "clew")


def run_file() -> Path:
    """shim이 부르는 UTF-8 스크립트. 저장소 경로(한글 가능)는 배치가 아니라 여기에 둔다."""
    return shim_file().with_name("run.py")


def _python_batch_command(python: str) -> str:
    """배치에 넣을 python 실행 경로. 비-ASCII이면 %LOCALAPPDATA% · %USERPROFILE% 접두사 치환을 시도한다."""
    if not python.isascii():
        norm_py = os.path.normcase(os.path.normpath(python))
        for var in ("LOCALAPPDATA", "USERPROFILE"):
            base = os.environ.get(var)
            if not base:
                continue
            norm_base = os.path.normcase(os.path.normpath(base)).rstrip("\\/")
            if norm_py.startswith(norm_base + os.sep):
                tail = os.path.normpath(python)[len(norm_base):]
                candidate = f"%{var}%{tail.replace('%', '%%')}"
                if candidate.isascii():
                    return f'"{candidate}"'
    return '"' + python.replace("%", "%%") + '"'


def posix_shim_text(python: str, root: Path | None = None) -> str:
    """POSIX 셸 shim (LF). 저장소 경로를 PYTHONPATH에 넣고 `-P -X utf8 -m clew "$@"`를 실행한다."""
    repo = repo_root() if root is None else root
    return (
        "#!/bin/sh\n"
        f"{_POSIX_SHIM_MARK}\n"
        f"PYTHONPATH={shlex.quote(str(repo))} exec {shlex.quote(python)} {_POSIX_SHIM_TAIL}\n"
    )


def shim_text(python: str, has_py_launcher: bool) -> str:
    """ASCII 배치(Windows) 또는 POSIX 셸 shim. Windows에서 python 경로가 비 ASCII이면 ValueError."""
    if os.name != "nt":
        return posix_shim_text(python)
    command = "py -3" if has_py_launcher else _python_batch_command(python)
    run = f"{command} {_SHIM_TAIL}"
    text = "\r\n".join(["@echo off", _SHIM_MARK, "setlocal", run]) + "\r\n"
    if not text.isascii():
        raise ValueError(
            f"python 경로에 ASCII가 아닌 글자가 있고 `py` 실행기도 없다: {python}\n"
            "ASCII 경로에 Python을 설치하거나 py 실행기를 설치한 뒤 다시 실행한다"
        )
    return text


def run_py_text(root: Path) -> str:
    """저장소를 sys.path 맨 앞에 넣고 `-m clew`와 같게 실행한다 (argv[0]도 `-m`처럼 __main__.py 경로)."""
    return (
        f"{_RUN_MARK}\n"
        "import runpy\nimport sys\n\n"
        f"sys.path.insert(0, {str(root)!r})\n"
        'runpy.run_module("clew", run_name="__main__", alter_sys=True)\n'
    )


def is_clew_shim(path: Path) -> bool:
    """링크가 아니고, 현재 또는 이전 판의 clew가 생성하는 Windows(`clew.cmd`) · POSIX(`clew`) shim과 같으면 True."""
    if is_link(path) or is_link(path.parent):
        return False
    try:
        raw = path.read_bytes()
    except OSError:
        return False
    if raw.endswith(b"\r\n"):
        try:
            text = raw.decode("ascii")
        except UnicodeDecodeError:
            return False
        lines = text[:-2].split("\r\n")
        if len(lines) == 4 and lines[:3] == ["@echo off", _SHIM_MARK, "setlocal"]:
            return bool(_SHIM_CMD_RE.fullmatch(lines[3]))
        if len(lines) == 3 and lines[:2] == ["@echo off", "setlocal"]:
            return bool(_SHIM_CMD_RE.fullmatch(lines[2]))
        return False
    if raw.endswith(b"\n") and b"\r" not in raw:
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return False
        lines = text[:-1].split("\n")
        if len(lines) == 3 and lines[0] in _POSIX_SHEBANGS and lines[1] == _POSIX_SHIM_MARK:
            return lines[2].endswith(_POSIX_SHIM_TAIL) and "exec " in lines[2]
    return False


def is_clew_run_py(path: Path) -> bool:
    """링크가 아니고, 현재 또는 이전 판의 clew가 생성하는 `run.py` 전체 내용과 정확히 같으면 True."""
    if is_link(path) or is_link(path.parent):
        return False
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    prefix_new = f"{_RUN_MARK}\nimport runpy\nimport sys\n\nsys.path.insert(0, "
    prefix_old = "import runpy\nimport sys\n\nsys.path.insert(0, "
    suffix = ')\nrunpy.run_module("clew", run_name="__main__", alter_sys=True)\n'
    for prefix in (prefix_new, prefix_old):
        if text.startswith(prefix) and text.endswith(suffix):
            literal = text[len(prefix):-len(suffix)]
            try:
                value = ast.literal_eval(literal)
            except (SyntaxError, ValueError):
                return False
            return isinstance(value, str) and literal == repr(value)
    return False
