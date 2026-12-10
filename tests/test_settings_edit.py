"""설정 JSON 텍스트 편집 시험. 임시 폴더만 쓴다."""

import json
import tempfile
import unittest
from pathlib import Path

from clew.core import settings_edit as se
from clew.core.atomic import backup_path, write_atomic

CMD = "py -3 clew-hook.py --dummy"
USER = '{"type": "command", "command": "korean-reply-guard"}'
SETTINGS = f"""{{
  "permissions": {{"allow": ["Bash(ls:*)", "clew-hook"]}},
  "trustedWorkspaces": ["E:\\\\작업"],
  "hooks": {{
    "Stop": [
      {{"hooks": [{USER}]}}
    ]
  }},
  "model": "x"
}}
"""


def add(text, agent="claude", event="Stop"):
    return se.add_hook(text, agent, event, CMD)


class RoundTripTest(unittest.TestCase):
    def test_add_then_remove_restores_bytes(self):
        cases = [
            SETTINGS,
            SETTINGS.replace("\n", "\r\n"),
            "{}",
            "{}\n",
            "{\r\n}\r\n",
            '{"a": 1}',
            '{"hooks": {}}',
            '{"hooks": {\n  }, "a": [1]}',
            '{"hooks": {"Stop": []}}',
            f'{{"hooks":{{"UserPromptSubmit":[{{"hooks":[{USER}]}}]}}}}',
        ]
        for agent in ("claude", "codex", "antigravity"):
            for original in cases:
                with self.subTest(agent=agent, original=original):
                    added = add(add(original, agent), agent, "UserPromptSubmit")
                    json.loads(added)
                    self.assertEqual(added.count("clew-hook.py --dummy"), 2)
                    self.assertEqual(se.remove_hooks(added), (original, []))

    def test_append_at_end_and_keep_other_bytes(self):
        added = add(SETTINGS)
        head = SETTINGS[: SETTINGS.index(USER) + len(USER) + 2]
        self.assertTrue(added.startswith(head))
        self.assertTrue(added.endswith(SETTINGS[len(head) :]))
        self.assertIn(CMD, json.loads(added)["hooks"]["Stop"][-1]["hooks"][0]["command"])
        self.assertEqual(add(added), added)

    def test_antigravity_shape(self):
        data = json.loads(add("{}", "antigravity", "PreInvocation"))
        self.assertEqual(data["clew-hook"]["PreInvocation"][0]["command"], f'cmd /c "{CMD}"')

    def test_antigravity_matcher_is_nested_and_removable(self):
        added = se.add_hook("{}", "antigravity", "PreToolUse", CMD, "run_command")
        (entry,) = json.loads(added)["clew-hook"]["PreToolUse"]
        hook = {"type": "command", "command": f'cmd /c "{CMD}"', "timeout": 10}
        self.assertEqual(entry, {"matcher": "run_command", "hooks": [hook]})
        self.assertEqual(se.add_hook(added, "antigravity", "PreToolUse", CMD, "run_command"), added)
        self.assertEqual(se.remove_hooks(added), ("{}", []))

    def test_old_flat_antigravity_pretooluse_is_replaced(self):
        flat = {"type": "command", "command": f'cmd /c "{CMD}"', "timeout": 10}
        mine = {"matcher": "*", "hooks": [json.loads(USER)]}
        row = se.Row("PreToolUse", CMD, "run_command")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hooks.json"
            path.write_text(json.dumps({"orca": {"PreToolUse": [mine]}, "clew-hook": {"PreToolUse": [flat]}}), encoding="utf-8")
            path.write_bytes(se.plan_install(path, "antigravity", [row]))
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["clew-hook"]["PreToolUse"], [{"matcher": "run_command", "hooks": [flat]}])
            self.assertEqual(data["orca"], {"PreToolUse": [mine]})
            self.assertIsNone(se.plan_install(path, "antigravity", [row]))
            self.assertEqual(se.event_commands(path, "antigravity", ("PreToolUse",)),
                             [("PreToolUse", "korean-reply-guard"), ("PreToolUse", flat["command"])])

    def test_codex_shape_wraps_command_in_cmd_and_keeps_array_layout(self):
        data = json.loads(add("{}", "codex", "Stop"))
        (entry,) = data["hooks"]["Stop"]
        self.assertEqual(entry, {"hooks": [{"type": "command", "command": f'cmd /c "{CMD}"', "timeout": 10}]})
        self.assertEqual(se.remove_hooks(add("{}", "codex", "Stop")), ("{}", []))

    def test_old_codex_entry_is_replaced_not_duplicated(self):
        old = json.dumps({"hooks": {"Stop": [{"hooks": [json.loads(USER)]}, {"hooks": [
            {"type": "command", "command": CMD, "timeout": 10}]}]}})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hooks.json"
            path.write_text(old, encoding="utf-8")
            new = json.loads(se.plan_install(path, "codex", [("Stop", CMD)]))
        commands = [h["command"] for g in new["hooks"]["Stop"] for h in g["hooks"]]
        self.assertEqual(commands.count(f'cmd /c "{CMD}"'), 1)
        self.assertNotIn(CMD, commands)
        self.assertIn("korean-reply-guard", commands)

    def test_item_after_clew_warns_and_removes_only_clew(self):
        added = add(SETTINGS)
        later = added.replace(']\n  },\n  "model"', f',\n      {{"hooks": [{USER}]}}]\n  }},\n  "model"')
        self.assertNotEqual(later, added)
        result, warnings = se.remove_hooks(later)
        self.assertEqual(len(warnings), 1)
        self.assertNotIn("--dummy", result)
        self.assertEqual(len(json.loads(result)["hooks"]["Stop"]), 2)
        self.assertEqual(result.count(USER), 2)

    def test_user_hook_inside_same_group_survives(self):
        mine = f'{{"type": "command", "command": "{CMD}"}}'
        text = f'{{"hooks": {{"Stop": [{{"matcher": "*", "hooks": [{USER}, {mine}]}}]}}}}'
        result, _ = se.remove_hooks(text)
        self.assertEqual(result, text.replace(f", {mine}", ""))

    def test_reformatted_empty_clew_group_is_removed_with_other_groups_intact(self):
        # 다른 프로그램이 들여쓰기로 다시 정렬한 뒤 제거하면 빈 배열만 남는 모양
        orca = '  "orca-status": {\n    "Stop": [\n      {"type": "command", "command": "x"}\n    ]\n  }'
        for hollow in (
            '"PreInvocation": [\n      \n    ],\n    "Stop": [\n      \n    ]',
            '"PreInvocation": [], "Stop": []',
        ):
            with self.subTest(hollow=hollow):
                text = f'{{\n{orca},\n  "clew-hook": {{\n    {hollow}\n  }}\n}}\n'
                result, warnings = se.remove_hooks(text)
                self.assertEqual((result, warnings), (f"{{\n{orca}\n}}\n", []))
                json.loads(result)
        keep = '{"clew-hook": {"Stop": []}, "other": {"Stop": []}}'
        self.assertEqual(se.remove_hooks(keep)[0], '{"other": {"Stop": []}}')
        user = '{"other": {"Stop": []}, "x": {"clew-hook": {"Stop": []}}}'
        self.assertEqual(se.remove_hooks(user), (user, []))

    def test_command_without_token_is_rejected(self):
        for command in ("echo hi", "grep -v clew-hook log"):
            with self.assertRaises(se.SettingsError):
                se.add_hook("{}", "claude", "Stop", command)

    def test_user_hooks_that_only_mention_the_token_survive(self):  # 토큰을 언급만 하는 사용자 훅은 지우지 않는다
        for command in (
            "pwsh C:/tools/my-clew-hooks/log.ps1", "grep -v clew-hook log",
            "py my-clew-hook.py", "type clew-hook.py.bak",
        ):
            with self.subTest(command=command):
                text = json.dumps({"hooks": {"PreToolUse": [{"hooks": [{"command": command}]}]}})
                self.assertEqual(se.remove_hooks(text), (text, []))
                self.assertFalse(se.is_clew(command))

    def test_installed_command_forms_are_recognized(self):
        for command in (
            'py -3 -X utf8 "C:\\r\\clew-hook.py" claude turn_end',
            'cmd /c "py -3 -X utf8 "C:/r/clew-hook.py" antigravity turn_end"',
            "py clew-hook.py",
        ):
            self.assertTrue(se.is_clew(command), command)


def install_hook(path, event="Stop") -> bool:
    data = se.plan_install(path, "claude", [(event, CMD)])
    if data is None:
        return False
    write_atomic(path, data)
    return True


class FileTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "sub" / "settings.json"

    def test_missing_file(self):
        self.assertEqual(se.uninstall_hooks(self.path), (False, []))
        self.assertFalse(self.path.exists())
        self.assertTrue(install_hook(self.path))
        self.assertFalse(install_hook(self.path))
        self.assertTrue(se.uninstall_hooks(self.path)[0])
        self.assertFalse(self.path.exists(), "clew가 만든 파일은 남기지 않는다")

    def test_user_empty_object_file_stays(self):
        self.path.parent.mkdir()
        self.path.write_bytes(b"{}\n")
        install_hook(self.path)
        se.uninstall_hooks(self.path)
        self.assertEqual(self.path.read_bytes(), b"{}\n")

    def test_first_backup_is_kept(self):  # 두 번째 쓰기가 첫 백업(원본)을 덮어쓰지 않는다
        original = SETTINGS.encode("utf-8")
        self.path.parent.mkdir()
        self.path.write_bytes(original)
        for event in ("Stop", "UserPromptSubmit"):
            install_hook(self.path, event)
        self.assertEqual(backup_path(self.path).read_bytes(), original)

    def test_crlf_bom_roundtrip_and_backup(self):
        original = b"\xef\xbb\xbf" + SETTINGS.replace("\n", "\r\n").encode("utf-8")
        self.path.parent.mkdir()
        self.path.write_bytes(original)
        install_hook(self.path)
        self.assertEqual(self.path.with_name(".settings.json.clew-bak").read_bytes(), original)
        se.uninstall_hooks(self.path)
        self.assertEqual(self.path.read_bytes(), original)

    def test_broken_or_unexpected_file_is_untouched(self):
        self.path.parent.mkdir()
        bad = [b'{"hooks": ', b"[1]", b'{"hooks": []}', b'{"hooks": {"Stop": {}}}', b"\xff\xfe{}"]
        for raw in bad:
            with self.subTest(raw=raw):
                self.path.write_bytes(raw)
                with self.assertRaises(se.SettingsError):
                    install_hook(self.path)
                self.assertEqual(self.path.read_bytes(), raw)
                self.assertEqual([p.name for p in self.path.parent.iterdir()], ["settings.json"])


TURN = se.Row("Stop", 'py -3 "C:/r/clew-hook.py" claude turn_end')
GUARD = se.Row("Stop", 'py -3 "C:/r/clew-hook.py" claude reply_guard', None, 10)
COMPACT = se.Row("SessionStart", 'py -3 "C:/r/clew-hook.py" claude compact_handoff', "compact", 15)


class OptionalHookTest(unittest.TestCase):
    """검토 EHC H1 · L1: 선택 훅을 끄면 엔트리가 지워지고, matcher · timeout이 엔트리에 들어간다."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "settings.json"

    def apply(self, *rows) -> bool:
        data = se.plan_install(self.path, "claude", list(rows))
        if data is not None:
            write_atomic(self.path, data)
        return data is not None

    def entries(self) -> list[tuple[str, str | None, str, int]]:
        hooks = json.loads(self.path.read_text(encoding="utf-8")).get("hooks", {})
        return [
            (event, entry.get("matcher"), hook["command"], hook["timeout"])
            for event, group in hooks.items() for entry in group for hook in entry["hooks"]
            if "clew-hook.py" in hook["command"]
        ]

    def test_matcher_and_timeout_are_written(self):
        self.apply(TURN, GUARD, COMPACT)
        found = self.entries()
        self.assertIn(("SessionStart", "compact", COMPACT.command, 15), found)
        self.assertIn(("Stop", None, GUARD.command, 10), found)
        self.assertEqual(len(found), 3)

    def test_on_then_off_leaves_no_entry(self):
        self.apply(TURN, GUARD, COMPACT)
        self.assertTrue(self.apply(TURN))  # 끔: 행이 줄어도 None이 아니다
        self.assertEqual([e[2] for e in self.entries()], [TURN.command])
        self.assertTrue(self.apply())  # 모두 끔
        self.assertEqual(self.entries(), [])

    def test_on_twice_has_no_duplicate(self):
        self.assertTrue(self.apply(TURN, GUARD, COMPACT))
        self.assertFalse(self.apply(TURN, GUARD, COMPACT))  # 같은 행: 바이트가 같다
        self.assertEqual(len(self.entries()), 3)

    def test_user_hooks_survive_toggle_and_removal_restores_bytes(self):
        original = SETTINGS.encode("utf-8")
        self.path.write_bytes(original)
        self.apply(TURN, GUARD, COMPACT)
        self.apply(TURN)
        self.apply(TURN, GUARD)
        hooks = json.loads(self.path.read_text(encoding="utf-8"))["hooks"]
        self.assertIn(USER, [json.dumps(h) for g in hooks["Stop"] for h in g["hooks"]])
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["trustedWorkspaces"], ["E:\\작업"])
        se.uninstall_hooks(self.path)  # 모든 이벤트의 clew 엔트리를 지운다
        self.assertEqual(self.path.read_bytes(), original)

    def test_matcher_entry_removed_by_uninstall(self):
        self.apply(COMPACT)
        self.assertTrue(se.uninstall_hooks(self.path)[0])
        self.assertFalse(self.path.exists())

    def test_changed_row_replaces_old_entry(self):
        self.apply(TURN, COMPACT)
        self.apply(TURN, COMPACT._replace(timeout=20))
        self.assertEqual([e[3] for e in self.entries() if e[0] == "SessionStart"], [20])

    def test_hook_kind_and_event_commands(self):
        self.assertEqual(se.hook_kind(GUARD.command), "reply_guard")
        self.assertEqual(se.hook_kind('cmd /c "py "C:/r/clew-hook.py" codex turn_end"'), "turn_end")
        self.assertIsNone(se.hook_kind("korean-reply-guard"))
        self.apply(TURN, GUARD)
        found = se.event_commands(self.path, "claude", ("Stop",))
        self.assertEqual(sorted(map(se.hook_kind, (c for _, c in found))), ["reply_guard", "turn_end"])


if __name__ == "__main__":
    unittest.main()
