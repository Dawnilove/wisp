"""토큰 절약 관문: 판정 경계 · 에이전트별 입출력 · 선택 훅 설치와 하위 프로세스.

임시 HOME만 쓴다. 에이전트는 실행하지 않는다.
"""

import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from clew.core import adapters, install, settings_edit, token_gate
from tests.test_extras import ExtrasHome

SCRIPT = Path(__file__).resolve().parents[1] / "clew-hook.py"
AGENTS = ("claude", "codex", "antigravity")


def bash(command: str, **extra) -> dict:
    return {"tool_name": "Bash", "tool_input": {"command": command, **extra}}


def run_command(line: str) -> dict:
    return {"toolCall": {"name": "run_command", "args": {"CommandLine": line}}}


def decide(agent: str, data: dict) -> str | None:
    call = token_gate.parse(agent, data)
    return token_gate.decide(call) if call else None


class SleepBoundary(unittest.TestCase):
    def test_threshold_is_inclusive_at_30_seconds(self):
        self.assertIsNone(decide("claude", bash("sleep 29")))
        self.assertIn("30초", decide("claude", bash("sleep 30")))

    def test_units_and_powershell_forms(self):
        for command in ("sleep 1m", "sleep 0.5h", "Start-Sleep 45", "Start-Sleep -Seconds 120",
                        "Start-Sleep -Milliseconds 60000"):
            self.assertIsNotNone(decide("claude", bash(command)), command)
        for command in ("Start-Sleep -Milliseconds 500", "Start-Sleep -Seconds 5", "sleep 1"):
            self.assertIsNone(decide("claude", bash(command)), command)

    def test_sleep_after_separator_is_found(self):
        self.assertIsNotNone(decide("claude", bash("make test && sleep 60 && echo done")))
        self.assertIsNotNone(decide("claude", bash("until ok; do sleep 60; done")))

    def test_text_that_only_mentions_sleep_passes(self):
        for command in ('git commit -m "remove sleep 60 loop"', "echo 'sleep 120'", "grep -rn sleep src"):
            self.assertIsNone(decide("claude", bash(command)), command)

    def test_background_sleep_passes(self):
        self.assertIsNone(decide("claude", bash("sleep 600", run_in_background=True)))


class ModelGate(unittest.TestCase):
    def test_denied_model_in_subagent_call(self):
        data = {"tool_name": "Agent", "tool_input": {"prompt": "x", "model": "Fable"}}
        self.assertIn("fable", decide("claude", data))

    def test_other_models_and_missing_model_pass(self):
        for model in ("sonnet", "opus", "haiku", None):
            tool_input = {"prompt": "x", **({"model": model} if model else {})}
            self.assertIsNone(decide("claude", {"tool_name": "Agent", "tool_input": tool_input}), model)

    def test_model_field_of_other_tools_is_ignored(self):
        self.assertIsNone(decide("claude", {"tool_name": "Write", "tool_input": {"model": "fable"}}))

    def test_worker_start_model_flag(self):
        base = "orca orchestration worker-start --task t --agent claude --model "
        self.assertIn("fable", decide("claude", bash(base + "claude-fable-5-2")))
        self.assertIn("fable", decide("codex", bash(base + "'claude-fable-5-2' --effort high")))
        self.assertIsNone(decide("claude", bash(base + "claude-opus-5-5")))
        self.assertIsNone(decide("claude", bash(base + "$MODEL")))

    def test_antigravity_run_command(self):
        self.assertIn("fable", decide("antigravity", run_command("orca orchestration worker-start --model claude-fable-5-2")))
        self.assertIn("60초", decide("antigravity", run_command("Start-Sleep -Seconds 60")))
        self.assertIsNone(decide("antigravity", run_command("npm test")))
        self.assertIsNone(decide("antigravity", {"toolCall": {"name": "view_file", "args": {}}}))


DENY_SLEEP = (
    'bash -lc "sleep 60"', "sh -c 'sleep 60'", 'pwsh -Command "Start-Sleep 45"', "timeout 120 sleep 60",
    "time sleep 60", "env sleep 60", "FOO=1 sleep 60", "nohup sleep 60", "/bin/sleep 60", "{ sleep 60; }",
    "`sleep 60`", "! sleep 60", "sleep 20 20", "sleep 20 && sleep 20", "sleep .5m", "sleep +60", "sleep -- 60",
    "sleep infinity", "sleep 1e2", "sleep -Seconds 60", "sleep -Milliseconds 40000", "Start-Sleep -Seconds:60",
    "Start-Sleep -Sec 60", "Start-Sleep -m 40000", "Start-Sleep -Milliseconds:40000", "timeout /t 60",
    "sleep 30", "sleep 0.5m", "sleep 1d", "Start-Sleep -s 30", "Start-Sleep -ms 40000", "echo a; sleep 60",
    "echo a | sleep 60", "echo a\nsleep 60", "if true; then sleep 60; fi", "if false; then echo a; else sleep 60; fi",
    "(sleep 60)", "sleep 5 && sleep 60", "echo $(sleep 60)", "cat <<EOF\nx\nEOF\nsleep 60",
)
PASS_SLEEP = (
    "sleep 5", "sleep 0.5", "sleep 29.9", "Start-Sleep -Milliseconds 29999", "sleep $N", "echo sleep 60",
    'grep "sleep 60" f', 'git commit -m "sleep 60"', 'git commit -m "fix timeout (sleep 60)"',
    'git commit -m "fix bug\nsleep 60 removed"', 'git commit -m "do sleep 60 check in test"',
    'echo "if slow then sleep 60 is rejected"', 'echo "or else sleep 60 fails"', 'echo "foo; sleep 60"',
    'echo "foo && sleep 60"', 'echo "(sleep 60)"', 'grep -rn "foo | sleep 60" tests/', 'rg "(sleep 60|sleep 120)" src/',
    'git commit -m "fix (Start-Sleep 60)"', 'git commit -m "Docs:\nSleep 30s policy documented"',
    "cat << 'EOF' > notes.md\nsleep 60\nEOF", "cat << 'EOF' > test.ps1\nStart-Sleep 45\nEOF", "echo ok # (sleep 60)",
    "echo ok #; sleep 60", "# do sleep 60 later\necho ok", """python -c "assert decide('a; sleep 60')\"""",
    'bash -c \'echo "a; sleep 60"\'', "timeout 120 echo hi",
)
WORKER = "orca orchestration worker-start "
DENY_WORKER = (
    WORKER + "--model claude-fable-5-2", WORKER + "--model=fable", WORKER + '--model "fable"', WORKER + "--model 'FABLE'",
    WORKER + "--model=CLAUDE-FABLE-5-2", WORKER + "--model='Claude-Fable-5-2'",
    WORKER + "--spec '" + "x" * 410 + "' --model claude-fable-5-2",
    WORKER + "--spec 'do not use --model sonnet' --model claude-fable-5-2",
    WORKER + "--model sonnet && " + WORKER + "--model fable", WORKER + "--MODEL claude-fable-5-2",
    "orca orchestration WORKER-START --model claude-fable-5-2", WORKER + '--model "cl""aude-fable"',
    WORKER + "--model anthropic:claude-fable-5-2", 'bash -c "' + WORKER + '--model fable"',
)
PASS_WORKER = (
    "cat fable.txt", "ls -la fable.txt", WORKER + "--spec 'read fable.txt' --model sonnet", WORKER + "--spec 'read fable.txt'",
    'git commit -m "test worker-start --model fable"', 'echo "orca orchestration worker-start --model fable"',
    'grep "worker-start --model fable" tests/test_token_gate.py', WORKER + "--spec 'avoid --model fable' --model sonnet",
    WORKER + "--model affable-1", "MODEL=claude-fable-5-2; " + WORKER + "--model $MODEL",
)


class Bypasses(unittest.TestCase):
    """neon 검토 보고서 1-2 · 1-3 · 2-1 · 2-2의 입력."""

    def test_sleep_bypasses_are_denied(self):
        for command in DENY_SLEEP:
            self.assertIsNotNone(decide("claude", bash(command)), repr(command))

    def test_text_and_comments_pass(self):
        for command in PASS_SLEEP + PASS_WORKER:
            self.assertIsNone(decide("claude", bash(command)), repr(command))

    def test_worker_model_bypasses_are_denied(self):
        for command in DENY_WORKER:
            self.assertIn("fable", decide("claude", bash(command)) or "", repr(command))
        self.assertIn("fable", decide("antigravity", run_command(WORKER + "--model=claude-fable-5-2")))

    def test_model_name_boundary(self):
        for model in ("affable", "affable-1", "unfablelike"):
            data = {"tool_name": "Agent", "tool_input": {"model": model}}
            self.assertIsNone(decide("claude", data), model)
        for tool in ("Agent", "Task", "spawn_agent"):
            for model in ("claude-fable-5-2", "FABLE", "anthropic:fable"):
                data = {"tool_name": tool, "tool_input": {"model": model}}
                self.assertIn("fable", decide("codex", data), (tool, model))

    def test_model_suffix_does_not_bypass(self):  # reviewfix 1: Agent의 model과 worker-start --model이 같은 함수를 지난다
        for model in ("fable[1m]", "Fable[1m]", "claude-fable-5[1m]", "fable@20260101", "sonnet,fable"):
            self.assertEqual(token_gate._denied_model(model), "fable", model)
            self.assertIn("fable", decide("claude", {"tool_name": "Agent", "tool_input": {"model": model}}), model)
        self.assertIn("fable", decide("claude", bash(WORKER + "--model fable[1m]")))
        for model in ("fablex", "unfable", "unfable[1m]", "sonnet[1m]"):
            self.assertIsNone(token_gate._denied_model(model), model)

    def test_background_and_timeout_sleep(self):  # reviewfix 2
        for command in ("sleep 60 &", "(sleep 60 && notify) &", "a; sleep 60 &", "sleep 60 && x &", "timeout 5 sleep 100"):
            self.assertLess(token_gate._scan(command)[0], 30, command)
        self.assertEqual(token_gate._scan("timeout 5 sleep 100")[0], 5)
        self.assertEqual(token_gate._scan("sleep 60 &")[0], 0)
        for command in ("sleep 60 2>&1", "sleep 60 &>/dev/null", "sleep 60 && echo ok", "sleep 20; sleep 20", "timeout 100 sleep 60"):
            self.assertGreaterEqual(token_gate._scan(command)[0], 40, command)
        self.assertEqual(token_gate._scan(WORKER + "--model fable &")[1], ["fable"])  # 배경이어도 모델은 막는다

    def test_huge_numbers_do_not_raise(self):
        for command in ("Start-Sleep -Milliseconds 1" + "0" * 312, "Start-Sleep -Milliseconds 1" + "0" * 4301,
                        "sleep 9" + "9" * 399):
            out = io.StringIO()
            token_gate.main("claude", json.dumps(bash(command)), out)
            self.assertIn("deny", out.getvalue(), command[:30])  # 예외 없이 거부 (inf초)

    def test_reason_text_is_per_agent(self):
        self.assertIn("Monitor", decide("claude", bash("sleep 99")))
        for agent, data in (("codex", bash("sleep 99")), ("antigravity", run_command("sleep 99"))):
            reason = decide(agent, data)
            self.assertNotIn("Monitor", reason)
            self.assertNotIn("run_in_background", reason)
        data = {"tool_name": "Agent", "tool_input": {"model": "fable"}}
        self.assertNotIn("sonnet", decide("codex", data))

    def test_matchers_cover_spawn_tools(self):
        self.assertIn("Task", adapters.EXTRA_HOOKS["token-gate-claude"].matcher.split("|"))
        self.assertIn("spawn_agent", adapters.EXTRA_HOOKS["token-gate-codex"].matcher.split("|"))
        for spawn in token_gate._SPAWN_TOOLS:
            matchers = (adapters.EXTRA_HOOKS[f"token-gate-{a}"].matcher.split("|") for a in ("claude", "codex"))
            self.assertTrue(any(spawn in m for m in matchers), spawn)


class Output(unittest.TestCase):
    def run_main(self, agent: str, payload: object) -> str:
        out = io.StringIO()
        token_gate.main(agent, payload if isinstance(payload, str) else json.dumps(payload), out)
        return out.getvalue()

    def test_deny_formats_per_agent(self):
        for agent in ("claude", "codex"):
            special = json.loads(self.run_main(agent, bash("sleep 99")))["hookSpecificOutput"]
            self.assertEqual((special["hookEventName"], special["permissionDecision"]), ("PreToolUse", "deny"))
            self.assertIn("sleep", special["permissionDecisionReason"])
        agy = json.loads(self.run_main("antigravity", run_command("sleep 99")))
        self.assertEqual(agy["decision"], "deny")

    def test_bad_input_never_blocks_or_raises(self):
        for payload in ("", "not json", "[]", "null", '{"tool_input": 5}', '{"toolCall": "x"}', "[" * 5000):
            for agent in AGENTS:
                self.assertEqual(self.run_main(agent, payload), "", f"{agent} {payload[:20]!r}")


class Install(ExtrasHome):
    def kinds_of(self, agent: str) -> list[str]:
        commands = settings_edit.event_commands(install.settings_file(agent), agent, ("PreToolUse",))
        return [settings_edit.hook_kind(command) for _, command in commands if settings_edit.is_clew(command)]

    def test_each_agent_toggles_independently(self):
        self.home.joinpath(".codex").mkdir()
        self.home.joinpath(".gemini", "config").mkdir(parents=True)
        for agent in AGENTS:
            self.assertEqual(self.kinds_of(agent), [], agent)
            self.init("--with", f"token-gate-{agent}")
            self.assertEqual(self.kinds_of(agent), ["token_gate"], agent)
            self.assertEqual(adapters.EXTRA_HOOKS[f"token-gate-{agent}"].matcher is not None, True)
        self.init("--without", "token-gate-codex")
        self.assertEqual(
            [len(self.kinds_of(agent)) for agent in AGENTS], [1, 0, 1])

    def test_missing_agent_is_skipped_not_installed(self):
        output = self.init("--with", "token-gate-codex")
        self.assertIn("건너뜀", output)
        self.assertFalse(self.home.joinpath(".codex").exists())


class Subprocess(ExtrasHome):
    def run_gate(self, agent: str, payload: dict) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-X", "utf8", str(SCRIPT), agent, "token_gate"],
            input=json.dumps(payload).encode(), capture_output=True, env=os.environ.copy(), timeout=30,
        )

    def set_extras(self, *names: str) -> None:
        self.profile.parent.mkdir(parents=True, exist_ok=True)
        self.profile.write_text(json.dumps({"language": "ko", "agents": ["claude"], "extras": list(names)}), encoding="utf-8")

    def test_denies_only_for_the_enabled_agent(self):
        self.set_extras("token-gate-claude")
        done = self.run_gate("claude", bash("sleep 120"))
        self.assertEqual((done.returncode, done.stderr), (0, b""))
        self.assertEqual(json.loads(done.stdout.decode("utf-8"))["hookSpecificOutput"]["permissionDecision"], "deny")
        other = self.run_gate("codex", bash("sleep 120"))
        self.assertEqual((other.returncode, other.stdout, other.stderr), (0, b"", b""))

    def test_silent_when_off_or_passing_or_garbage(self):
        self.set_extras()
        self.assertEqual(self.run_gate("claude", bash("sleep 120")).stdout, b"")
        self.set_extras("token-gate-claude")
        self.assertEqual(self.run_gate("claude", bash("sleep 5")).stdout, b"")
        garbage = subprocess.run([sys.executable, "-X", "utf8", str(SCRIPT), "claude", "token_gate"],
                                 input=b"{not json", capture_output=True, env=os.environ.copy(), timeout=30)
        self.assertEqual((garbage.returncode, garbage.stdout, garbage.stderr), (0, b"", b""))

    def test_utf8_bom_input_is_read(self):
        self.set_extras("token-gate-claude")
        payload = b"\xef\xbb\xbf" + json.dumps(bash("sleep 120")).encode()
        done = subprocess.run([sys.executable, "-X", "utf8", str(SCRIPT), "claude", "token_gate"],
                              input=payload, capture_output=True, env=os.environ.copy(), timeout=30)
        self.assertEqual(json.loads(done.stdout.decode("utf-8"))["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_antigravity_deny_format(self):
        self.set_extras("token-gate-antigravity")
        done = self.run_gate("antigravity", run_command("Start-Sleep -Seconds 90"))
        self.assertEqual(json.loads(done.stdout.decode("utf-8"))["decision"], "deny")


if __name__ == "__main__":
    unittest.main()
