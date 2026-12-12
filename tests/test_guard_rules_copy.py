"""가드 규칙 정본(packs/agent-guard)과 복사본(packs/claude-plugins/clew-band)이 같은지 본다.

규칙 본문은 바이트까지 같아야 하고, 거부 문구는 호출 쪽 파일에서 같아야 한다.
어긋나면 정본(packs/agent-guard/src/)을 기준으로 복사본을 다시 복사한다.
"""

import hashlib
import re
import tempfile
import unittest
from pathlib import Path

from tests.home import isolate_home

ROOT = Path(__file__).resolve().parent.parent
CANON = ROOT / "packs" / "agent-guard" / "src"
COPY = ROOT / "packs" / "claude-plugins" / "clew-band" / "hooks"
RULE_FILES = ("edit-rules.ts", "secret-rules.ts", "clew-sh.ts")

# 거부 문구: 정본 쪽은 worker.ts, 복사본 쪽은 guard.ts(edit)와 secrets.ts(secret)에 있다.
DENY_SITES = (
    ("edit-guard", CANON / "worker.ts", COPY / "guard.ts"),
    ("secret-guard", CANON / "worker.ts", COPY / "secrets.ts"),
)
TEMPLATE_VAR = re.compile(r"\$\{[^}]*\}")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def deny_template(path: Path, marker: str) -> str:
    """`✗ <marker> 막음`으로 시작하는 템플릿 문자열을 찾아, 끼워 넣는 값 `${..}`을 `${}`로 바꿔 돌려준다."""
    text = path.read_text(encoding="utf-8")
    found = re.findall(r"`(✗ " + re.escape(marker) + r" 막음[^`]*)`", text)
    if len(found) != 1:
        raise AssertionError(f"{path.name}에서 '{marker}' 거부 문구를 {len(found)}개 찾았다 (1개여야 한다)")
    return TEMPLATE_VAR.sub("${}", found[0])


class GuardRulesCopyTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        isolate_home(self, root / "home", root / "local")

    def test_rule_files_are_byte_identical(self) -> None:
        for name in RULE_FILES:
            with self.subTest(file=name):
                self.assertTrue((CANON / name).is_file(), f"정본이 없다: {CANON / name}")
                self.assertTrue((COPY / name).is_file(), f"복사본이 없다: {COPY / name}")
                self.assertEqual(
                    sha256(CANON / name),
                    sha256(COPY / name),
                    f"{name}가 어긋났다. 정본 packs/agent-guard/src/{name}을 "
                    f"packs/claude-plugins/clew-band/hooks/{name}로 다시 복사한다 (복사본을 고치지 않는다).",
                )

    def test_deny_messages_are_the_same(self) -> None:
        for marker, canon_file, copy_file in DENY_SITES:
            with self.subTest(guard=marker):
                self.assertEqual(
                    deny_template(canon_file, marker),
                    deny_template(copy_file, marker),
                    f"{marker} 거부 문구가 어긋났다. {canon_file.name}와 {copy_file.name}의 문구를 같게 맞춘다.",
                )


if __name__ == "__main__":
    unittest.main()
