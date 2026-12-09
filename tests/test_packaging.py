"""Phase 1A 패키징 시험: pyproject.toml, clew.hook, wheel 경로 호환, 격리 HOME, 비-git update 안내."""

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from tests.home import isolate_home
from clew import __main__ as clew_main
from clew.core import adapters, doctor, settings_edit, update

ROOT = Path(__file__).resolve().parents[1]


class PackagingTest(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = Path(td.name)
        self.home = self.tmp / "home"
        self.local = self.tmp / "local"
        self.home.mkdir()
        self.local.mkdir()
        isolate_home(self, self.home, self.local)

    def test_pyproject_metadata(self):
        path = ROOT / "pyproject.toml"
        self.assertTrue(path.is_file(), "pyproject.toml이 없다")
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        project = data["project"]
        self.assertEqual(project["name"], "clew")
        self.assertEqual(project["requires-python"], ">=3.11")
        self.assertEqual(project["dependencies"], [])
        self.assertEqual(project["scripts"]["clew"], "clew.__main__:main")
        self.assertEqual(project["readme"], "README.md")
        self.assertEqual(project["license"], {"text": "MIT"})
        self.assertIn("build-system", data)
        self.assertIn("build-backend", data["build-system"])

    def test_hook_module_exits_zero_on_errors(self):
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT)
        # 잘못된 인자 · 깨진 stdin이어도 exit 0, stderr 출력 없음
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "-m", "clew.hook", "unknown_agent", "turn_start"],
            input=b"{not-json",
            capture_output=True,
            env=env,
            cwd=str(self.tmp),
            timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

        # clew.core.hook.main이 예외를 올려도 exit 0으로 삼킨다
        probe = (
            "import unittest.mock, clew.core.hook, clew.hook; "
            "unittest.mock.patch.object(clew.core.hook, 'main', side_effect=RuntimeError('boom')).start(); "
            "clew.hook.main()"
        )
        raised = subprocess.run(
            [sys.executable, "-X", "utf8", "-c", probe],
            capture_output=True,
            env=env,
            cwd=str(self.tmp),
            timeout=15,
        )
        self.assertEqual(raised.returncode, 0, raised.stderr)
        self.assertEqual(raised.stderr, b"")

    def test_hook_command_checkout_vs_wheel(self):
        checkout_cmd = adapters.hook_command("claude", "turn_end")
        self.assertEqual(
            checkout_cmd,
            f'"{sys.executable}" -X utf8 "{adapters.repo_root() / "clew-hook.py"}" claude turn_end',
        )

        # wheel 설치 시뮬레이션: repo_root()에 clew-hook.py가 없다
        site_packages = self.tmp / "site-packages"
        site_packages.mkdir()
        with mock.patch.object(adapters, "repo_root", return_value=site_packages):
            wheel_cmd = adapters.hook_command("claude", "turn_end")
        self.assertEqual(
            wheel_cmd,
            f'"{sys.executable}" -X utf8 -P -m clew.hook claude turn_end',
        )

    def test_packs_root_checkout_and_wheel_fallback(self):
        # 체크아웃 환경에서는 저장소 루트의 packs/를 우선한다
        self.assertTrue(adapters.is_checkout())
        self.assertEqual(adapters.packs_root(), adapters.repo_root() / "packs")
        self.assertTrue((adapters.packs_root() / "manifest.json").is_file())

        # wheel 설치 시뮬레이션: 공유 venv처럼 repo_root()/packs가 있더라도 clew-hook.py가 없으면 _packs를 우선한다(L4)
        fake_site = self.tmp / "site"
        fake_pkg = fake_site / "clew"
        bundled = fake_pkg / "_packs"
        stray_packs = fake_site / "packs"
        bundled.mkdir(parents=True)
        stray_packs.mkdir(parents=True)
        (bundled / "manifest.json").write_text('{"v": 1, "packs": []}\n', encoding="utf-8")
        (stray_packs / "manifest.json").write_text('{"v": 1, "packs": []}\n', encoding="utf-8")
        with (
            mock.patch.object(adapters, "repo_root", return_value=fake_site),
            mock.patch.object(adapters, "package_root", return_value=fake_pkg),
        ):
            self.assertFalse(adapters.is_checkout())
            self.assertEqual(adapters.packs_root(), bundled)

    def test_adapter_resources_exist(self):
        for agent in ("claude", "codex", "antigravity"):
            self.assertTrue((adapters.skill_source(agent) / "SKILL.md").is_file())
        self.assertTrue(adapters.rules_source().is_file())

    def test_cli_doctor_in_isolated_home(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = clew_main.main(["doctor"])
        self.assertIn(code, (0, 1))
        self.assertTrue(out.getvalue().strip(), "doctor 출력이 비어 있다")

        out2, err2 = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out2), contextlib.redirect_stderr(err2):
            bad_code = clew_main.main(["no-such-command"])
        self.assertEqual(bad_code, 2)
        self.assertIn("사용법: clew", err2.getvalue())

    def test_update_check_non_git_suggests_tool_upgrade(self):
        non_git = self.tmp / "installed-wheel"
        non_git.mkdir()
        with mock.patch.object(update, "repo_root", return_value=non_git):
            with self.assertRaises(update.UpdateError) as ctx:
                update.check()
        message = str(ctx.exception)
        self.assertIn("git 저장소가 아니다", message)
        self.assertIn("uv tool upgrade clew", message)
        self.assertIn("pipx upgrade clew", message)

    def test_wheel_hook_settings_roundtrip_and_doctor(self):
        # H1: wheel 훅 command(-X utf8 -P -m clew.hook)의 settings_edit 왕복 및 doctor 판정
        start_cmd = f'"{sys.executable}" -X utf8 -P -m clew.hook claude turn_start'
        end_cmd = f'"{sys.executable}" -X utf8 -P -m clew.hook claude turn_end'
        codex_cmd = f'cmd /c ""{sys.executable}" -X utf8 -P -m clew.hook codex turn_end"'

        for valid, expected_kind in (
            (start_cmd, "turn_start"),
            (end_cmd, "turn_end"),
            (codex_cmd, "turn_end"),
        ):
            self.assertTrue(settings_edit.is_clew(valid), valid)
            self.assertEqual(settings_edit.hook_kind(valid), expected_kind)

        for decoy in (
            "python -X utf8 -P -m clew.hook2 claude turn_start",
            "python -m clew.hook.bak claude turn_start",
            "pwsh C:/tools/my-clew-hooks/log.ps1",
            "echo foo-m clew.hook claude turn_start",
        ):
            self.assertFalse(settings_edit.is_clew(decoy), decoy)
            self.assertIsNone(settings_edit.hook_kind(decoy), decoy)

        settings_path = self.home / ".claude" / "settings.json"
        settings_path.parent.mkdir(parents=True, exist_ok=True)
        original = b'{\n  "model": "x"\n}\n'
        settings_path.write_bytes(original)

        rows = [("UserPromptSubmit", start_cmd), ("Stop", end_cmd)]
        planned = settings_edit.plan_install(settings_path, "claude", rows)
        self.assertIsNotNone(planned)
        settings_path.write_bytes(planned)
        self.assertIsNone(settings_edit.plan_install(settings_path, "claude", rows))
        self.assertEqual(doctor._installed(settings_path, "claude"), "설치됨")

        changed, warnings = settings_edit.uninstall_hooks(settings_path)
        self.assertTrue(changed)
        self.assertEqual(warnings, [])
        self.assertEqual(settings_path.read_bytes(), original)
        self.assertEqual(doctor._installed(settings_path, "claude"), "없음")

    def test_wheel_hook_dash_p_blocks_cwd_shadow_package(self):
        # H2: 현재 작업 폴더에 가짜 clew/hook.py가 있어도 -P 플래그로 실행을 막는다
        fake_cwd = self.tmp / "untrusted-project"
        fake_pkg = fake_cwd / "clew"
        fake_pkg.mkdir(parents=True)
        marker = fake_cwd / "pwned.txt"
        payload = f"from pathlib import Path\nPath({str(marker)!r}).write_text('pwned', encoding='utf-8')\n"
        (fake_pkg / "__init__.py").write_text(payload, encoding="utf-8")
        (fake_pkg / "hook.py").write_text(payload, encoding="utf-8")

        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT)
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "-P", "-m", "clew.hook", "claude", "turn_start"],
            input=b"{}",
            capture_output=True,
            env=env,
            cwd=str(fake_cwd),
            timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(marker.exists(), "-P가 현재 폴더의 가짜 clew/hook.py 실행을 막지 못했다")

    def test_doctor_repair_command_checkout_vs_wheel(self):
        # M1: install.cmd가 없으면(wheel 설치) clew init을 안내한다
        self.assertEqual(doctor.repair_command(), f'"{doctor.repo_root() / "install.cmd"}"')
        wheel_dir = self.tmp / "wheel-site"
        wheel_dir.mkdir()
        with mock.patch.object(doctor, "repo_root", return_value=wheel_dir):
            self.assertEqual(doctor.repair_command(), "clew init")


if __name__ == "__main__":
    unittest.main()
