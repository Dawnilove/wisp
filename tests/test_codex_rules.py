"""wisp.rules 정적 검사. Codex가 실제로 읽는지는 시험하지 않는다 (사용자 환경에서 확인할 일)."""

import re
import unittest
from pathlib import Path

RULES = Path(__file__).resolve().parent.parent / "wisp" / "adapters" / "codex" / "wisp.rules"
PERSONAL = re.compile(r"@|[A-Za-z]:\\|Users", re.IGNORECASE)  # 이메일 · 드라이브 경로 · 사용자 폴더


class CodexRulesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.text = RULES.read_text(encoding="utf-8")
        self.rules = [line for line in self.text.splitlines() if line.startswith("prefix_rule(")]

    def test_owner_marker_on_first_line(self) -> None:
        self.assertEqual(self.text.splitlines()[0], "# wisp-rules")

    def test_four_rules_all_prompt(self) -> None:
        self.assertEqual(len(self.rules), 4)
        for rule in self.rules:
            self.assertIn('decision = "prompt"', rule)

    def test_no_allow(self) -> None:
        self.assertNotIn('"allow"', self.text)  # 머리 주석의 설명 낱말은 허용한다

    def test_no_personal_strings(self) -> None:
        self.assertIsNone(PERSONAL.search(self.text))


if __name__ == "__main__":
    unittest.main()
