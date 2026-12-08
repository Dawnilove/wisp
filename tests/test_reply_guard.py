"""reply_guard 시험: 판정(순수) + 입출력(main). 문장은 모두 가상이다."""

import io
import json
import tempfile
import unittest
from pathlib import Path

from tests.home import isolate_home
from wisp.core import reply_guard
from wisp.core.reply_guard import decide, is_mostly_english, read_tail_lines

ENGLISH = "Now the robot is visible. Run the script again for the remaining robots."


def user(text: str) -> str:
    return json.dumps({"type": "user", "message": {"content": text}})


def said(text: str) -> str:
    return json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}})


QUEUED = json.dumps({"type": "attachment", "attachment": {"type": "queued_command", "prompt": "x"}})
TURN_END = json.dumps({"type": "system", "subtype": "stop_hook_summary"})


class MostlyEnglishTest(unittest.TestCase):
    def test_english_sentence(self) -> None:
        self.assertTrue(is_mostly_english(ENGLISH))

    def test_korean_sentence(self) -> None:
        self.assertFalse(is_mostly_english("모두 바꿨다. 확인도 끝났다."))

    def test_short_english_label_passes(self) -> None:
        self.assertFalse(is_mostly_english("Pull Request 확인"))

    def test_code_link_quote_path_are_allowed(self) -> None:
        for text in (
            "```\nrun the script again for all the robots now\n```",
            "[Fix the broken build for all robots](https://example.com/pull/1)",
            "> Fix the broken build for all robots in the lab",
            "D:/work/very/long/path/to/some/file.txt 에 있다. `git log --oneline -n 5`",
        ):
            self.assertFalse(is_mostly_english(text), text)

    def test_slash_word_with_hangul_is_not_a_path(self) -> None:
        self.assertFalse(is_mostly_english("확인/검토 결과를 정리한다 오늘 일정"))


class DecideTest(unittest.TestCase):
    def test_progress_english_then_korean_final_passes(self) -> None:
        self.assertIsNone(decide({}, [user("해줘"), said(ENGLISH), said("네 개 모두 바꿨다. 확인도 끝났다.")]))

    def test_english_final_blocks(self) -> None:
        result = decide({}, [user("해줘"), said("진행한다."), said(ENGLISH)])
        self.assertEqual(result["decision"], "block")
        self.assertIn(ENGLISH[:20], result["reason"])

    def test_previous_turn_is_ignored(self) -> None:
        self.assertIsNone(decide({}, [user("a"), said(ENGLISH), user("다음"), said("했다.")]))

    def test_rewritten_reply_is_not_checked_again(self) -> None:
        self.assertIsNone(decide({"stop_hook_active": True}, [user("a"), said(ENGLISH)]))

    def test_bot_session_is_skipped(self) -> None:
        self.assertIsNone(decide({"cwd": "D:\\work\\.orca\\bots\\bot-6"}, [user("a"), said(ENGLISH)]))

    def test_normal_folder_is_checked(self) -> None:
        self.assertEqual(decide({"cwd": "D:\\work\\demo"}, [user("a"), said(ENGLISH)])["decision"], "block")

    def test_queued_command_starts_new_turn(self) -> None:
        self.assertIsNone(decide({}, [user("a"), said(ENGLISH), QUEUED]))
        self.assertEqual(decide({}, [user("a"), said("진행한다."), QUEUED, said(ENGLISH)])["decision"], "block")

    def test_stop_hook_summary_ends_turn(self) -> None:
        self.assertIsNone(decide({}, [user("a"), said(ENGLISH), TURN_END]))

    def test_disabled_or_other_language_does_nothing(self) -> None:
        lines = [user("a"), said(ENGLISH)]
        self.assertIsNone(decide({}, lines, enabled=False))
        self.assertIsNone(decide({}, lines, language="en"))

    def test_broken_lines_are_skipped(self) -> None:
        self.assertEqual(decide({}, ["{깨진", "", user("a"), said(ENGLISH)])["decision"], "block")


class MainTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        isolate_home(self, self.root / "home", self.root / "local")

    def transcript(self, lines: list[str]) -> Path:
        path = self.root / "t.jsonl"
        path.write_text("\n".join(lines), encoding="utf-8")
        return path

    def run_main(self, raw: str, enabled: bool = True, language: str = "ko") -> str:
        out = io.StringIO()
        reply_guard.main(raw, out, enabled=enabled, language=language)
        return out.getvalue()

    def test_blocks_english_final(self) -> None:
        path = self.transcript([user("a"), said(ENGLISH)])
        result = json.loads(self.run_main(json.dumps({"transcript_path": str(path)})))
        self.assertEqual(result["decision"], "block")

    def test_off_prints_nothing(self) -> None:
        path = self.transcript([user("a"), said(ENGLISH)])
        raw = json.dumps({"transcript_path": str(path)})
        self.assertEqual(self.run_main(raw, enabled=False), "")
        self.assertEqual(self.run_main(raw, language="en"), "")

    def test_fail_open(self) -> None:
        for raw in ("", "   ", "{깨진", "[]", "null", json.dumps({}), json.dumps({"transcript_path": str(self.root / "none")})):
            self.assertEqual(self.run_main(raw), "", raw)

    def test_tail_read_skips_cut_first_line(self) -> None:
        path = self.transcript([said("가" * 200), user("a"), said(ENGLISH)])
        lines = read_tail_lines(path, max_bytes=len(user("a")) + len(said(ENGLISH)) + 10)
        self.assertEqual(decide({}, lines)["decision"], "block")

    def test_tail_read_of_big_file_reads_only_the_end(self) -> None:
        path = self.root / "big.jsonl"
        path.write_text("x" * 5000 + "\n" + user("a") + "\n" + said(ENGLISH), encoding="utf-8")
        lines = read_tail_lines(path, max_bytes=1000)
        self.assertTrue(all(len(line) < 1000 for line in lines))


if __name__ == "__main__":
    unittest.main()
