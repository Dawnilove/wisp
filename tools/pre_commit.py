"""개발 저장소 전용 개인정보 가드 실행부.

인자 없음    : staged blob의 추가된 줄을 검사한다 (pre-commit 훅).
--push <원격>: 보낼 커밋마다 추가된 줄을 검사한다 (pre-push 훅. stdin은 git이 주는 ref 목록).
--all        : 추적 중인 파일 전체(작업 폴더)를 검사한다.
출력은 `파일:줄: 종류`만이다. 발견이 있으면 종료 코드 1.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wisp.core.guard import is_forbidden_path, scan  # noqa: E402

FORBIDDEN = "금지 파일"
_HUNK = re.compile(r"@@ -\S+ \+(\d+)")
_UTF16_BOMS = (b"\xff\xfe", b"\xfe\xff")


def git(*args: str) -> bytes:
    return subprocess.run(
        ["git", "-c", "core.quotepath=false", *args], check=True, stdout=subprocess.PIPE
    ).stdout


def os_users() -> set[str]:
    names = {os.environ.get("USERNAME"), os.environ.get("USER"), Path.home().name}
    return {n for n in names if n}


def decode(data: bytes) -> str:
    """PowerShell이 만드는 UTF-16은 BOM으로 알아본다. 그 밖은 NUL을 지워 BOM 없는 UTF-16도 읽는다."""
    # shortcut: BOM 없는 UTF-16은 ASCII 값만 읽힌다. 한글 값까지 필요하면 인코딩 추정을 더한다.
    if data.startswith(_UTF16_BOMS):
        return data.decode("utf-16", "replace")
    return data.decode("utf-8", "replace").replace("\0", "")


def added_lines(diff: str):
    """diff를 (경로, 새 줄 번호, 내용)으로 푼다."""
    path, number, in_hunk = "", 0, False
    for line in diff.split("\n"):
        if line.startswith("diff --git "):
            in_hunk = False
        elif line.startswith("@@"):
            number, in_hunk = int(_HUNK.match(line).group(1)), True
        elif in_hunk:
            if line.startswith("+"):
                yield path, number, line[1:].replace("\0", "")
                number += 1
        elif line.startswith("+++ b/"):
            path = line[6:].rstrip("\t")


def git_fields(*args: str) -> list[str]:
    """`-z` 출력을 항목으로 나눈다. `git show`가 앞에 붙이는 개행은 버린다."""
    fields = git(*args, "-z").decode("utf-8", "replace").split("\0")
    return [f.lstrip("\n") for f in fields if f.strip("\n")]


def binary_paths(command: list[str]) -> list[str]:
    """git이 이진으로 보는 바뀐 파일. UTF-16이 여기에 든다."""
    fields = git_fields(*command, "--numstat", "--no-renames", "--diff-filter=d")
    return [f.split("\t", 2)[2] for f in fields if f.startswith("-\t-\t")]


def change_findings(users: set[str], command: list[str], tree: str):
    """`command`(staged diff 또는 커밋 1개)의 변경을 검사한다. `tree:경로`가 새 blob이다."""
    # 삭제는 통과시킨다. 금지 파일을 저장소에서 빼는 커밋을 막으면 안 된다.
    for path in git_fields(*command, "--name-only", "--diff-filter=d"):
        if is_forbidden_path(path):
            yield path, None, FORBIDDEN
    # BOM 있는 UTF-16은 줄로 자르면 한글이 깨진다. 파일 전체를 해석해 검사한다.
    whole = set()
    for path in binary_paths(command):
        blob = git("cat-file", "blob", f"{tree}:{path}")
        if blob.startswith(_UTF16_BOMS):
            whole.add(path)
            for finding in scan(decode(blob), users):
                yield path, finding.line, finding.kind
    # --text: NUL 바이트나 `-diff` 속성이 있어도 추가된 줄을 받는다.
    diff = git(
        *command, "-p", "--text", "-U0", "-M", "--no-color", "--no-ext-diff", "--no-textconv",
        "--src-prefix=a/", "--dst-prefix=b/",
    ).decode("utf-8", "replace")
    for path, number, text in added_lines(diff):
        if path not in whole:
            for finding in scan(text, users):
                yield path, number, finding.kind


def staged_findings(users: set[str]):
    return change_findings(users, ["diff", "--cached"], "")


def has_object(sha: str) -> bool:
    return subprocess.run(["git", "cat-file", "-e", sha], stderr=subprocess.DEVNULL).returncode == 0


def outgoing_commits(remote: str, refs: str) -> list[str]:
    """pre-push stdin(`<로컬 ref> <로컬 sha> <원격 ref> <원격 sha>`)에서 원격에 없는 커밋을 모은다."""
    commits: dict[str, None] = {}
    for line in refs.splitlines():
        _, local, _, old = line.split()
        if not local.strip("0"):  # 원격 가지 삭제
            continue
        exclude = [f"--remotes={remote}"]  # 원격 추적 ref가 없으면 전체 이력이 대상이다.
        # 원격의 옛 커밋이 로컬에 없으면(fetch 전 강제 push) 제외 목록에 넣을 수 없다.
        if old.strip("0") and has_object(old):
            exclude.append(old)
        commits.update(dict.fromkeys(git("rev-list", "--reverse", local, "--not", *exclude).decode().split()))
    return list(commits)


def push_findings(users: set[str], remote: str, refs: str):
    # 커밋마다 본다. 뒤 커밋에서 지운 값도 이력에 실려 나간다.
    for sha in outgoing_commits(remote, refs):
        # remerge: 병합 커밋은 충돌 해결 · 손으로 더한 줄만 본다. 가져온 커밋은 목록에 따로 있다.
        # shortcut: 부모가 3개 이상인 병합에서 손으로 더한 줄은 보지 않는다. 쓰게 되면 `--cc` 해석을 더한다.
        command = ["show", "--format=", "--diff-merges=remerge", sha]
        for path, number, kind in change_findings(users, command, sha):
            yield f"{sha[:7]} {path}", number, kind


def all_findings(users: set[str]):
    for path in git_fields("ls-files"):
        if is_forbidden_path(path):
            yield path, None, FORBIDDEN  # 비밀 파일은 열지 않는다.
            continue
        if not os.path.isfile(path):
            continue
        for finding in scan(decode(Path(path).read_bytes()), users):
            yield path, finding.line, finding.kind


def main(argv: list[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    push = len(argv) == 2 and argv[0] == "--push"
    if not push and argv not in ([], ["--all"]):
        print("사용법: pre_commit.py [--all | --push <원격>]")
        return 2
    os.chdir(git("rev-parse", "--show-toplevel").decode("utf-8").strip())
    users = os_users()
    if push:
        refs = sys.stdin.buffer.read().decode("utf-8", "replace")
        findings = list(push_findings(users, argv[1], refs))
    else:
        findings = list((all_findings if argv else staged_findings)(users))
    for path, number, kind in findings:
        location = path if number is None else f"{path}:{number}"
        print(f"{location}: {kind}")
    if findings:
        print(f"개인정보 가드: {len(findings)}건 발견. 값을 지우거나 <user> 같은 자리표시로 바꾼다.")
        if any(kind == FORBIDDEN for _, _, kind in findings):
            print("금지 파일은 `git rm --cached <파일>`로 커밋에서 뺀다.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
