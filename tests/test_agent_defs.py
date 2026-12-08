"""에이전트 정의 원본 → 3 형식 렌더 · 설치 · 제거 시험. 모두 임시 HOME 안에서만 쓴다."""

import re
import tempfile
import tomllib
import unittest
from pathlib import Path

from tests.home import isolate_home
from wisp.core import agent_defs

NAMES = ["relay-build", "relay-design", "relay-review", "summarizer"]
PERSONAL = re.compile(r"@|[A-Za-z]:\\|Users|\.orca|claude-config", re.IGNORECASE)
MODEL_WORDS = re.compile(r"Opus|Sonnet|Haiku|Fable|claude-\w+-\d", re.IGNORECASE)


class RenderTest(unittest.TestCase):
    def setUp(self) -> None:
        self.sources = {s.name: s for s in agent_defs.load_sources()}

    def test_four_sources(self) -> None:
        self.assertEqual(sorted(self.sources), NAMES)

    def test_twelve_renders_deterministic_and_filled(self) -> None:
        count = 0
        for agent in agent_defs.AGENTS:
            for source in self.sources.values():
                text = agent_defs.render(source, agent)
                self.assertEqual(text, agent_defs.render(source, agent))
                self.assertNotIn("{", text)
                self.assertNotIn("\r", text)
                count += 1
        self.assertEqual(count, 12)

    def test_claude_header(self) -> None:
        text = agent_defs.render(self.sources["relay-review"], "claude")
        self.assertTrue(text.startswith("---\nname: relay-review\ndescription: "))
        self.assertIn("\nmodel: opus\neffort: high\ntools: Read, Glob, Grep, Bash, PowerShell\n---\n", text)
        self.assertEqual(text.splitlines()[-1], "<!-- wisp-agent -->")

    def test_claude_build_inherits_model_and_has_no_tools(self) -> None:
        text = agent_defs.render(self.sources["relay-build"], "claude")
        self.assertIn("\nmodel: inherit\n", text)
        self.assertNotIn("\ntools:", text)
        self.assertIn("Edit 또는 Write 도구로 고친다", text)

    def test_claude_summarizer_light(self) -> None:
        text = agent_defs.render(self.sources["summarizer"], "claude")
        self.assertIn("\nmodel: haiku\ntools: Read, Glob, Grep\n", text)
        self.assertNotIn("effort:", text)

    def test_antigravity_header(self) -> None:
        text = agent_defs.render(self.sources["relay-design"], "antigravity")
        self.assertIn("tools:\n  - view_file\n  - list_dir\n  - find_by_name\n  - grep_search\nsubagent: true\nmainAgent: false\nmodel: pro\n---", text)
        self.assertEqual(text.splitlines()[-1], "<!-- wisp-agent -->")
        build = agent_defs.render(self.sources["relay-build"], "antigravity")
        self.assertIn("  - replace_file_content", build)
        self.assertIn("`replace_file_content` 또는 `write_to_file`로 고친다", build)

    def test_codex_toml_parses(self) -> None:
        for name, source in self.sources.items():
            text = agent_defs.render(source, "codex")
            data = tomllib.loads(text)
            self.assertEqual(data["name"], name)
            self.assertEqual(data["description"], source.description)
            self.assertIn(data["model_reasoning_effort"], {"low", "medium", "high"})
            self.assertTrue(data["developer_instructions"].startswith("너는 "))
            self.assertEqual(text.splitlines()[0], "# wisp-agent")
        build = tomllib.loads(agent_defs.render(self.sources["relay-build"], "codex"))
        self.assertIn("`apply_patch`로 고친다", build["developer_instructions"])

    def test_language_substitution(self) -> None:
        ko = agent_defs.render(self.sources["summarizer"], "claude", "ko")
        en = agent_defs.render(self.sources["summarizer"], "claude", "en")
        self.assertIn("짧게 한국어로", ko)
        self.assertIn("짧게 영어로", en)

    def test_no_personal_or_model_strings(self) -> None:
        for agent in agent_defs.AGENTS:
            for text in agent_defs.render_all(agent).values():
                self.assertIsNone(PERSONAL.search(text), text[:80])
        for source in self.sources.values():
            self.assertIsNone(MODEL_WORDS.search(source.description))
            self.assertIsNone(MODEL_WORDS.search(source.body))

    def test_unsafe_description_rejected(self) -> None:
        with self.assertRaises(ValueError):
            agent_defs._parse_source("---\nname: x\ndescription: 가: 나\ntier: light\n---\n본문\n")


class InstallTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        isolate_home(self, root / "home", root / "local")
        self.folder = root / "home" / ".claude" / "agents"

    def test_install_then_remove_leaves_no_files(self) -> None:
        for agent in agent_defs.AGENTS:
            folder = Path.home().joinpath(*agent_defs.TARGET_DIRS[agent])
            files = agent_defs.render_all(agent)
            written, warnings = agent_defs.install(folder, files)
            self.assertEqual((sorted(written), warnings), (sorted(files), []))
            self.assertTrue(all(agent_defs.is_wisp_agent_file(folder / n) for n in files))
            self.assertEqual(agent_defs.install(folder, files), ([], []))  # 다시 설치해도 바뀌지 않는다
            self.assertEqual(sorted(agent_defs.remove(folder, list(files))), sorted(files))
            self.assertEqual(list(folder.rglob("*")), [])  # 임시 · 백업 파일 0개

    def test_user_file_skipped_with_warning_and_kept(self) -> None:
        self.folder.mkdir(parents=True)
        mine = self.folder / "summarizer.md"
        mine.write_bytes("내가 쓴 정의\n".encode("utf-8"))
        files = agent_defs.render_all("claude")
        written, warnings = agent_defs.install(self.folder, files)
        self.assertNotIn("summarizer.md", written)
        self.assertEqual(len(written), 3)
        self.assertEqual(len(warnings), 1)
        self.assertIn("summarizer.md", warnings[0])
        self.assertEqual(mine.read_bytes(), "내가 쓴 정의\n".encode("utf-8"))
        self.assertNotIn("summarizer.md", agent_defs.remove(self.folder, list(files)))  # 제거도 건드리지 않는다
        self.assertEqual(mine.read_bytes(), "내가 쓴 정의\n".encode("utf-8"))

    def test_changed_wisp_file_is_updated(self) -> None:
        files = agent_defs.render_all("codex")
        agent_defs.install(self.folder, files)
        path = self.folder / "summarizer.toml"
        path.write_text(files["summarizer.toml"] + "# 수정\n", encoding="utf-8")
        written, _ = agent_defs.install(self.folder, files)
        self.assertEqual(written, ["summarizer.toml"])
        self.assertEqual(path.read_text(encoding="utf-8"), files["summarizer.toml"])

    def test_remove_missing_is_noop(self) -> None:
        self.assertEqual(agent_defs.remove(self.folder, NAMES), [])


if __name__ == "__main__":
    unittest.main()
