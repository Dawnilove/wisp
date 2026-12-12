"""M5-b: 팩 매니페스트 · 설치 · 제거. 출처는 임시 폴더의 git 저장소뿐이고 소켓은 막는다."""

import functools
import json
import os
import shutil
import socket
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.test_pending import QueueHome
from clew.core import adapters, install, packs

BASE = {"name": "demo", "kind": "skill", "description": "시험 팩", "license": "MIT",
        "commit": "a" * 40, "source": "https://example.invalid/demo.git", "agents": ["claude"]}


class PackHome(QueueHome):
    def setUp(self):
        super().setUp()
        for target, name, value in (
            (socket, "socket", mock.Mock(side_effect=AssertionError("네트워크를 쓰면 안 된다"))),
            (install, "read_user_path", lambda: ("", 2)),
            (install, "write_user_path", mock.Mock(side_effect=AssertionError("실제 PATH"))),
        ):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.skills = self.home / ".claude" / "skills"
        self.source = self.tmp / "source"
        self.commit = self.make_source({"SKILL.md": "v1", "sub/a.txt": "a"})

    def git(self, *args) -> str:
        done = subprocess.run(
            ["git", "-C", str(self.source), "-c", "user.name=t", "-c", "user.email=t@localhost",
             "-c", "commit.gpgsign=false", "-c", "core.hooksPath=none", *args],
            check=True, capture_output=True, encoding="utf-8")
        return done.stdout.strip()

    def make_source(self, files: dict) -> str:
        self.source.mkdir(exist_ok=True)
        if not (self.source / ".git").is_dir():
            self.git("init", "-q")
        for relative, text in files.items():
            path = self.source / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "pack")
        return self.git("rev-parse", "HEAD")

    def pack(self, **changes) -> dict:
        url = self.source.as_uri()
        self.assertTrue(url.startswith("file://"), "시험의 출처는 로컬이어야 한다")
        return {**BASE, "source": url, "commit": self.commit, **changes}

    def manifest(self, *items) -> Path:
        path = self.tmp / "manifest.json"
        path.write_text(json.dumps({"v": 1, "packs": list(items)}), encoding="utf-8")
        return path


class ManifestTest(PackHome):
    def test_shipped_manifest_loads(self):
        items = {p["name"]: p for p in packs.load_manifest()}
        self.assertLessEqual({"humanizer", "improve", "nothing-design", "stageshow", "harvest", "clash",
                              "comb", "refresh", "handoff", "ship", "anatomy", "tone",
                              "spec", "anvil", "recall", "maestro", "folio", "blueprint", "wire", "graphify",
                              "assay", "stem"}, items.keys())
        repo = adapters.repo_root()
        for name in (n for n, p in items.items() if p["source"] == "local"):
            with self.subTest(name=name):
                self.assertTrue((repo / "packs" / name / "SKILL.md").is_file())
                packs._source_files(repo, repo / "packs" / name)

    def test_accepts(self):
        local = {k: v for k, v in BASE.items() if k != "commit"} | {"name": "mine", "source": "local"}
        items = [{**BASE, "path": "a/b", "extra": 1}, local]
        self.assertEqual(packs.load_manifest(self.manifest(*items)), items)

    def test_rejects(self):
        cases = [
            {"name": "Demo"}, {"name": "../x"}, {"name": "evolve"}, {"name": "a" * 41}, {"kind": "hook"},
            {"description": ""}, {"description": "a\nb"}, {"description": "a" * 201},
            {"source": "git@host:x"}, {"source": "C:/x"}, {"commit": "a" * 39}, {"commit": "A" * 40},
            {"commit": None}, {"path": "../x"}, {"path": "a/../b"}, {"path": "/abs"}, {"path": "C:/x"},
            {"path": "a\\b"}, {"license": ""}, {"agents": []}, {"agents": ["gpt"]}, {"source": "local"},
        ]
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(packs.PackError):
                packs.load_manifest(self.manifest({**BASE, **changes}))
        for raw in ("{", "[]", '{"v": 2, "packs": []}', '{"v": true, "packs": []}', '{"v": 1, "packs": {}}'):
            path = self.tmp / "bad.json"
            path.write_text(raw, encoding="utf-8")
            with self.subTest(raw=raw), self.assertRaises(packs.PackError):
                packs.load_manifest(path)
        with self.assertRaises(packs.PackError):
            packs.load_manifest(self.manifest(BASE, BASE))
        with self.assertRaises(packs.PackError):
            packs.load_manifest(self.tmp / "없음.json")


    def test_file_source_is_for_tests_only(self):
        path = self.manifest(self.pack())
        with self.assertRaisesRegex(packs.PackError, "source"):
            packs.load_manifest(path)
        self.assertEqual(packs.load_manifest(path, allow_file=True), [self.pack()])
        with mock.patch.object(packs, "manifest_path", return_value=path):
            code, output = self.call("packs", "install", "demo", "--yes")
        self.assertEqual(code, 1, output)
        self.assertFalse((self.skills / "demo").exists())


class InstallTest(PackHome):
    def test_install_reinstall_remove(self):
        installed, warnings, _ = packs.install(self.pack())
        target = self.skills / "demo"
        self.assertEqual((installed, warnings), ([target], []))
        self.assertEqual((target / "sub/a.txt").read_text(encoding="utf-8"), "a")
        self.assertFalse((target / ".git").exists())
        mark = json.loads((target / packs.MARK).read_text(encoding="utf-8"))
        self.assertEqual((mark["name"], mark["commit"], mark["license"]), ("demo", self.commit, "MIT"))
        self.assertEqual(packs.state(self.pack(), target), "설치됨")

        (self.source / "sub/a.txt").unlink()
        self.commit = self.make_source({"SKILL.md": "v2"})
        self.assertEqual(packs.state(self.pack(), target), "다른 커밋")
        packs.install(self.pack())
        self.assertEqual((target / "SKILL.md").read_text(encoding="utf-8"), "v2")
        self.assertFalse((target / "sub").exists())
        self.assertEqual([p.name for p in self.skills.iterdir()], ["demo"])

        self.assertEqual(packs.remove("demo"), [target])
        self.assertFalse(target.exists())
        self.assertEqual(packs.state(self.pack(), target), "없음")

    def test_only_agent_skill_folder_is_a_target(self):  # B′: Orca 프로필 폴더는 대상이 아니다
        orca = self.tmp / "orca"
        orca.mkdir()
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(orca)}):
            installed, _, _ = packs.install(self.pack())
        self.assertEqual(installed, [self.skills / "demo"])
        self.assertFalse((orca / "skills").exists())

    def test_subfolder_path(self):
        self.commit = self.make_source({"inner/SKILL.md": "in"})
        packs.install(self.pack(path="inner"))
        self.assertEqual(sorted(p.name for p in (self.skills / "demo").iterdir()), [packs.MARK, "SKILL.md"])

    def test_other_sha_is_refused(self):
        self.git("tag", "-a", "v1", "-m", "t")
        for commit in ("0" * 40, self.git("rev-parse", "v1")):  # 없는 커밋 · 태그 객체
            with self.subTest(commit=commit), self.assertRaises(packs.PackError):
                packs.install(self.pack(commit=commit))
        self.assertFalse((self.skills / "demo").exists())

    def test_limits(self):
        for name, value in (("MAX_FILES", 1), ("MAX_BYTES", 2)):
            with self.subTest(name=name), mock.patch.object(packs, name, value):
                with self.assertRaises(packs.PackError):
                    packs.install(self.pack())
        self.assertFalse((self.skills / "demo").exists())

    def test_needs_skill_md_and_inside_repo(self):
        for path in ("sub", "없는-폴더"):
            with self.subTest(path=path), self.assertRaises(packs.PackError):
                packs.install(self.pack(path=path))

    def test_temp_folder_is_removed(self):
        temp = self.tmp / "clew-pack-test"
        temp.mkdir()
        with mock.patch.object(packs.tempfile, "mkdtemp", return_value=str(temp)):
            packs.install(self.pack())
        self.assertFalse(temp.exists())

    def test_foreign_folder_is_kept(self):
        mine = self.skills / "demo"
        mine.mkdir(parents=True)
        (mine / "SKILL.md").write_text("내 것", encoding="utf-8")
        installed, warnings, _ = packs.install(self.pack())
        self.assertEqual(installed, [])
        self.assertIn("건너뛰었다", warnings[0])
        self.assertEqual(packs.state(self.pack(), mine), "비-clew 폴더")
        self.assertEqual(packs.remove("demo"), [])
        self.assertEqual((mine / "SKILL.md").read_text(encoding="utf-8"), "내 것")

    def test_failed_swap_restores_old(self):
        packs.install(self.pack())
        self.commit = self.make_source({"SKILL.md": "v2", "sub/a.txt": "a"})
        real = os.rename

        def rename(source, target):
            if str(source).endswith(".clew-new"):
                raise PermissionError("잠김")
            real(source, target)

        with mock.patch.object(packs.os, "rename", rename), self.assertRaises(PermissionError):
            packs.install(self.pack())
        self.assertEqual([p.name for p in self.skills.iterdir()], ["demo"])
        self.assertTrue((self.skills / "demo" / "SKILL.md").exists())

    def test_local_source(self):
        root = self.tmp / "repo"
        (root / "packs" / "demo").mkdir(parents=True)
        (root / "packs" / "demo" / "SKILL.md").write_text("local", encoding="utf-8")
        local = {k: v for k, v in BASE.items() if k != "commit"} | {"source": "local"}
        with mock.patch.object(adapters, "repo_root", return_value=root):
            packs.install(local)
        self.assertEqual(packs.state(local, self.skills / "demo"), "설치됨")

    def test_manifest_path_and_local_source_follow_packs_root(self):
        # wheel 설치 시뮬레이션: repo_root()/packs가 없고 package_root()/_packs에 번들 팩이 있다
        fake_site = self.tmp / "site-packages"
        fake_pkg = fake_site / "clew"
        bundled = fake_pkg / "_packs"
        (bundled / "demo").mkdir(parents=True)
        (bundled / "demo" / "SKILL.md").write_text("wheel-local", encoding="utf-8")
        local = {k: v for k, v in BASE.items() if k != "commit"} | {"source": "local"}
        (bundled / "manifest.json").write_text(json.dumps({"v": 1, "packs": [local]}), encoding="utf-8")

        with mock.patch.object(adapters, "repo_root", return_value=fake_site), \
                mock.patch.object(adapters, "package_root", return_value=fake_pkg):
            self.assertEqual(packs.manifest_path(), bundled / "manifest.json")
            loaded = packs.load_manifest()
            self.assertEqual(loaded, [local])
            installed, warnings, _ = packs.install(loaded[0])
        self.assertEqual((installed, warnings), ([self.skills / "demo"], []))
        self.assertEqual((self.skills / "demo" / "SKILL.md").read_text(encoding="utf-8"), "wheel-local")

    def test_reinstall_and_remove_backup_modified_pack(self):
        packs.install(self.pack())
        target = self.skills / "demo"
        (target / "memo.md").write_text("내 메모", encoding="utf-8")
        self.commit = self.make_source({"SKILL.md": "v2", "sub/a.txt": "a"})
        (target / "SKILL.md").write_text("내가 고친 스킬", encoding="utf-8")
        installed, warnings, _ = packs.install(self.pack())
        self.assertEqual(installed, [target])
        self.assertEqual((target / "SKILL.md").read_text(encoding="utf-8"), "v2")
        self.assertTrue(any("백업으로 옮겼다" in w for w in warnings), warnings)
        backups = list((self.home / ".clew" / "backup" / "packs").iterdir())
        self.assertEqual(len(backups), 1)
        self.assertEqual((backups[0] / "memo.md").read_text(encoding="utf-8"), "내 메모")
        self.assertEqual((backups[0] / "SKILL.md").read_text(encoding="utf-8"), "내가 고친 스킬")

        # 수정 후 개별 제거 시에도 통째 백업으로 옮긴다
        (target / "memo2.md").write_text("제거 전 메모", encoding="utf-8")
        remove_warnings: list[str] = []
        removed = packs.remove("demo", remove_warnings)
        self.assertEqual(removed, [target])
        self.assertFalse(target.exists())
        self.assertTrue(any("백업으로 옮겼다" in w for w in remove_warnings), remove_warnings)
        self.assertEqual(len(list((self.home / ".clew" / "backup" / "packs").iterdir())), 2)

    def test_same_version_unchanged_skips_reinstall(self):
        packs.install(self.pack())
        with mock.patch.object(packs, "_replace_folder", side_effect=AssertionError("교체하면 안 된다")):
            installed, warnings, _ = packs.install(self.pack())
        self.assertEqual(installed, [])
        self.assertTrue(any("이미 최신" in w for w in warnings), warnings)

    def test_legacy_mark_without_files_is_backed_up_on_update_and_remove(self):
        target = self.skills / "demo"
        target.mkdir(parents=True)
        (target / packs.MARK).write_text(
            json.dumps({"v": 1, "name": "demo", "source": "local", "commit": None, "license": "MIT"}),
            encoding="utf-8",
        )
        (target / "memo.md").write_text("옛 표식 메모", encoding="utf-8")
        installed, warnings, _ = packs.install(self.pack())
        self.assertEqual(installed, [target])
        self.assertTrue(any("백업으로 옮겼다" in w for w in warnings), warnings)
        backups = list((self.home / ".clew" / "backup" / "packs").iterdir())
        self.assertEqual((backups[0] / "memo.md").read_text(encoding="utf-8"), "옛 표식 메모")

        # 옛 표식 폴더 제거도 통째 백업으로 성공한다
        (target / packs.MARK).write_text(
            json.dumps({"v": 1, "name": "demo", "source": "local", "commit": None, "license": "MIT"}),
            encoding="utf-8",
        )
        rem_warnings: list[str] = []
        self.assertEqual(packs.remove("demo", rem_warnings), [target])
        self.assertFalse(target.exists())
        self.assertTrue(any("백업으로 옮겼다" in w for w in rem_warnings), rem_warnings)

    def test_interrupted_clew_old_recovered_before_download_and_clew_new_no_mark(self):
        packs.install(self.pack())
        target = self.skills / "demo"
        old = self.skills / "demo.clew-old"
        new = self.skills / "demo.clew-new"
        (target / "memo.md").write_text("중단 전 메모", encoding="utf-8")
        os.rename(target, old)
        new.mkdir()  # 표식 없는 .clew-new도 다음 설치를 막지 않고 백업으로 옮긴다
        (new / "partial.txt").write_text("p", encoding="utf-8")

        # 다운로드가 실패해도 먼저 .clew-old가 원래 자리로 복구된다
        with mock.patch.object(packs, "_download", side_effect=packs.PackError("네트워크 실패")):
            with self.assertRaises(packs.PackError):
                packs.install(self.pack())
        self.assertTrue(target.exists())
        self.assertFalse(old.exists())
        self.assertFalse(new.exists())
        self.assertEqual((target / "memo.md").read_text(encoding="utf-8"), "중단 전 메모")

    def test_both_target_and_clew_old_backs_up_old_even_on_same_version(self):
        packs.install(self.pack())
        target = self.skills / "demo"
        old = self.skills / "demo.clew-old"
        old.mkdir()
        (old / packs.MARK).write_text("{broken", encoding="utf-8")  # 손상된 표식도 통째 백업
        (old / "old-memo.md").write_text("옛 메모", encoding="utf-8")
        installed, warnings, _ = packs.install(self.pack())
        self.assertEqual(installed, [])  # target은 이미 최신
        self.assertFalse(old.exists())
        self.assertTrue(any("백업으로 옮겼다" in w for w in warnings), warnings)
        backups = list((self.home / ".clew" / "backup" / "packs").iterdir())
        self.assertEqual((backups[0] / "old-memo.md").read_text(encoding="utf-8"), "옛 메모")

    @unittest.skipUnless(os.name == "nt", "정션은 Windows 전용")
    def test_pack_inner_junction_keeps_outside_files(self):
        packs.install(self.pack())
        target = self.skills / "demo"
        outside = self.tmp / "outside-secret"
        outside.mkdir()
        secret = outside / "keep.txt"
        secret.write_text("바깥 파일", encoding="utf-8")
        inner_link = target / "linked-dir"
        subprocess.run(["cmd", "/c", "mklink", "/J", str(inner_link), str(outside)],
                       check=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        rem_warnings: list[str] = []
        packs.remove("demo", rem_warnings)
        self.assertEqual(secret.read_text(encoding="utf-8"), "바깥 파일")
        self.assertTrue(any("백업으로 옮겼다" in w for w in rem_warnings), rem_warnings)
        # 정리 시 백업 안 정션을 제거해 임시 폴더 정리가 깔끔히 끝나게 한다
        for b in (self.home / ".clew" / "backup" / "packs").iterdir():
            if (b / "linked-dir").exists():
                os.rmdir(b / "linked-dir")

    def test_case_renamed_file_is_backed_up_not_deleted(self):
        packs.install(self.pack())
        target = self.skills / "demo"
        # Windows 대소문자만 바꾼 뒤 수정해도 _is_pristine이 False여야 한다
        os.rename(target / "SKILL.md", target / "skill.md")
        (target / "skill.md").write_text("대소문자 수정본", encoding="utf-8")
        rem_warnings: list[str] = []
        packs.remove("demo", rem_warnings)
        self.assertFalse(target.exists())
        self.assertTrue(any("백업으로 옮겼다" in w for w in rem_warnings), rem_warnings)
        backups = list((self.home / ".clew" / "backup" / "packs").iterdir())
        self.assertEqual((backups[0] / "skill.md").read_text(encoding="utf-8"), "대소문자 수정본")

    def test_corrupted_mark_is_backed_up_not_deleted(self):
        packs.install(self.pack())
        target = self.skills / "demo"
        (target / packs.MARK).write_text("{corrupted json", encoding="utf-8")
        (target / "note.txt").write_text("보존", encoding="utf-8")
        self.commit = self.make_source({"SKILL.md": "v2", "sub/a.txt": "a"})
        installed, warnings, _ = packs.install(self.pack())
        self.assertEqual(installed, [target])
        self.assertTrue(any("백업으로 옮겼다" in w for w in warnings), warnings)
        backups = list((self.home / ".clew" / "backup" / "packs").iterdir())
        self.assertEqual((backups[0] / "note.txt").read_text(encoding="utf-8"), "보존")

    def test_backup_rename_failure_deletes_nothing(self):
        packs.install(self.pack())
        target = self.skills / "demo"
        (target / "memo.md").write_text("중요 메모", encoding="utf-8")
        with mock.patch.object(packs, "_backup_folder", side_effect=OSError("EXDEV")):
            with self.assertRaises(OSError):
                packs.remove("demo")
        self.assertEqual((target / "memo.md").read_text(encoding="utf-8"), "중요 메모")

    def test_pack_operations_use_lock_held(self):
        from clew.core import lock

        with lock.held():
            with self.assertRaises(lock.Busy):
                packs.install(self.pack())
        packs.install(self.pack())
        with lock.held():
            with self.assertRaises(lock.Busy):
                packs.remove("demo")

    def test_uninstall_keeps_pack_backups(self):
        packs.install(self.pack())
        target = self.skills / "demo"
        (target / "memo.md").write_text("제거 후 백업", encoding="utf-8")
        changed, warnings, errors = install.uninstall()
        self.assertEqual(errors, [])
        self.assertIn(target, changed)
        self.assertFalse(target.exists())
        backups = list((self.home / ".clew" / "backup" / "packs").iterdir())
        self.assertEqual(len(backups), 1)
        self.assertEqual((backups[0] / "memo.md").read_text(encoding="utf-8"), "제거 후 백업")

    @unittest.skipUnless(os.name == "nt", "정션은 Windows 전용")
    def test_junction_shared_skill_root_installs_and_removes_once(self):
        # ~/.claude/skills와 ~/.agents/skills가 같은 실제 폴더를 정션으로 공유한다
        shared = self.tmp / "shared-skills"
        shared.mkdir()
        (self.home / ".claude").mkdir(exist_ok=True)
        (self.home / ".agents").mkdir(exist_ok=True)
        if self.skills.exists():
            self.skills.rmdir()
        subprocess.run(["cmd", "/c", "mklink", "/J", str(self.skills), str(shared)],
                       check=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        self.addCleanup(lambda: self.skills.exists() and os.rmdir(self.skills))
        codex_skills = self.home / ".agents" / "skills"
        subprocess.run(["cmd", "/c", "mklink", "/J", str(codex_skills), str(shared)],
                       check=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        self.addCleanup(lambda: codex_skills.exists() and os.rmdir(codex_skills))
        from clew.core import profile_repo
        profile_repo.merge_agents(["codex"])

        pack = self.pack(agents=["claude", "codex"])
        self.assertEqual(len(packs.targets(pack)), 1)
        installed, warnings, _ = packs.install(pack)
        self.assertEqual(len(installed), 1, warnings)
        self.assertEqual(len(packs.installed_folders("demo")), 1)
        self.assertEqual(len(packs.remove("demo")), 1)
        self.assertFalse((shared / "demo").exists())

    @unittest.skipUnless(os.name == "nt", "파일 잠금은 Windows 전용")
    def test_locked_file_in_pristine_pack_does_not_orphan_folder(self):
        packs.install(self.pack())
        target = self.skills / "demo"
        with open(target / "SKILL.md", "rb"):
            with self.assertRaises(PermissionError):
                packs.remove("demo")
        self.assertTrue((target / packs.MARK).is_file())
        self.assertEqual(packs.installed_folders("demo"), [target])

    def test_partial_pristine_remove_failure_is_cleaned_up_on_retry(self):
        packs.install(self.pack())
        real_unlink = os.unlink

        def fail_skill(path, *args, **kwargs):
            if Path(path).name == "SKILL.md":
                raise PermissionError("잠김")
            return real_unlink(path, *args, **kwargs)

        with mock.patch.object(os, "unlink", side_effect=fail_skill):
            with self.assertRaises(PermissionError):
                packs.remove("demo")
        self.assertTrue(packs.installed_folders("demo"))
        self.assertTrue(packs.all_installed_folders()[0])
        notes: list[str] = []
        removed = packs.remove("demo", notes)
        self.assertEqual(len(removed), 1)
        self.assertEqual(list(self.skills.glob(".demo.clew-rm-*")), [])
        self.assertEqual(packs.installed_folders("demo"), [])

        # uninstall(remove_all) 경로도 같은 잔여물을 정리한다
        packs.install(self.pack())
        with mock.patch.object(os, "unlink", side_effect=fail_skill):
            with self.assertRaises(PermissionError):
                packs.remove("demo")
        notes2: list[str] = []
        removed2 = packs.remove_all(notes2)
        self.assertEqual(len(removed2), 1)
        self.assertEqual(list(self.skills.glob(".demo.clew-rm-*")), [])

    def test_download_uses_depth_1_blob_none_and_no_cone_sparse_checkout(self):
        self.commit = self.make_source({"root-big.txt": "x" * 1024, "inner/SKILL.md": "in", "outside/other.txt": "other"})
        temp = self.tmp / "dl"
        temp.mkdir()
        repo = packs._download(self.pack(path="inner"), temp)
        self.assertTrue((repo / "inner" / "SKILL.md").is_file())
        self.assertFalse((repo / "root-big.txt").exists(), "--no-cone이면 루트 파일도 체크아웃하지 않는다")
        self.assertFalse((repo / "outside" / "other.txt").exists())


class RemoveAllTest(PackHome):
    def test_uninstall_removes_only_marked(self):
        packs.install(self.pack())
        mine = self.skills / "mine"
        mine.mkdir()
        (mine / "SKILL.md").write_text("내 것", encoding="utf-8")
        changed, _, errors = install.uninstall()
        self.assertEqual(errors, [])
        self.assertIn(self.skills / "demo", changed)
        self.assertFalse((self.skills / "demo").exists())
        self.assertTrue(mine.exists())

    def test_pack_error_does_not_stop_uninstall(self):
        with mock.patch.object(packs, "remove_all", side_effect=packs.PackError("팩 실패")):
            changed, _, errors = install.uninstall()
        self.assertEqual(errors, ["팩 실패"])

    def test_remove_rejects_path_name(self):
        self.assertEqual(packs.remove("../x"), [])


class CommandTest(PackHome):
    def test_list_install_remove(self):
        allowing = functools.partial(packs.load_manifest, allow_file=True)  # 출처가 로컬 `file://`이다.
        with mock.patch.object(packs, "manifest_path", return_value=self.manifest(self.pack())), \
                mock.patch.object(packs, "load_manifest", allowing):
            code, output = self.call("packs")
            self.assertEqual((code, output), (0, f"demo  MIT  {self.commit[:7]}  claude  없음\n"))
            with mock.patch("builtins.input", return_value="n"):
                self.assertEqual(self.call("packs", "install", "demo")[0], 1)
            self.assertFalse((self.skills / "demo").exists())
            code, output = self.call("packs", "install", "demo", "--yes")
            self.assertEqual(code, 0, output)
            self.assertIn(f"설치: {self.skills / 'demo'}", output)
            self.assertIn("설치됨", self.call("packs")[1])
            self.assertEqual(self.call("packs", "install", "none", "--yes")[0], 1)
        code, output = self.call("packs", "remove", "demo", "--yes")
        self.assertEqual(code, 0, output)
        self.assertIn("지움: ", output)
        self.assertEqual(self.call("packs", "remove", "demo", "--yes")[0], 1)

    def test_install_zero_targets_returns_nonzero(self):
        allowing = functools.partial(packs.load_manifest, allow_file=True)
        # 대상 에이전트가 profile에 없음 (codex 전용 팩, profile은 claude만)
        codex_pack = self.pack(agents=["codex"])
        with mock.patch.object(packs, "manifest_path", return_value=self.manifest(codex_pack)), \
                mock.patch.object(packs, "load_manifest", allowing):
            code, output = self.call("packs", "install", "demo", "--yes")
        self.assertEqual(code, 1, output)
        self.assertIn("경고:", output)

        # 모든 대상이 비-clew 폴더
        mine = self.skills / "demo"
        mine.mkdir(parents=True)
        (mine / "SKILL.md").write_text("내 것", encoding="utf-8")
        with mock.patch.object(packs, "manifest_path", return_value=self.manifest(self.pack())), \
                mock.patch.object(packs, "load_manifest", allowing):
            code, output = self.call("packs", "install", "demo", "--yes")
        self.assertEqual(code, 1, output)

    def test_remove_failure_still_prints_backup_warning(self):
        from clew.core import profile_repo
        (self.home / ".codex").mkdir(exist_ok=True)
        profile_repo.merge_agents(["codex"])
        pack = self.pack(agents=["claude", "codex"])
        packs.install(pack)
        first, second = packs.installed_folders("demo")
        (first / "memo.md").write_text("메모", encoding="utf-8")
        real_dispose = packs._dispose_pack_folder

        def fail_second(folder, label, warnings):
            if folder == second:
                raise PermissionError("잠김")
            return real_dispose(folder, label, warnings)

        with mock.patch.object(packs, "_dispose_pack_folder", side_effect=fail_second):
            code, output = self.call("packs", "remove", "demo", "--yes")
        self.assertEqual(code, 1, output)
        self.assertIn("백업으로 옮겼다:", output)

    def test_install_failure_still_prints_backup_warning(self):
        allowing = functools.partial(packs.load_manifest, allow_file=True)
        packs.install(self.pack())
        target = self.skills / "demo"
        old = target.with_name("demo.clew-old")
        old.mkdir()
        (old / "memo.md").write_text("중단 메모", encoding="utf-8")
        with mock.patch.object(packs, "manifest_path", return_value=self.manifest(self.pack())), \
                mock.patch.object(packs, "load_manifest", allowing), \
                mock.patch.object(packs, "_download", side_effect=packs.PackError("네트워크 실패")):
            code, output = self.call("packs", "install", "demo", "--yes")
        self.assertEqual(code, 1, output)
        self.assertIn("백업으로 옮겼다:", output)


_REAL_LOCALAPPDATA = os.environ.get("LOCALAPPDATA")  # isolate_home이 바꾸기 전 값


def _other_volume_dir(test: unittest.TestCase, near: Path) -> Path:
    """`near`와 다른 드라이브의 임시 폴더. 없으면 건너뛴다."""
    drive = os.path.splitdrive(str(near))[0].upper()
    for base in ([Path(_REAL_LOCALAPPDATA) / "Temp"] if _REAL_LOCALAPPDATA else []) + [Path("C:/Temp"), Path("D:/Temp")]:
        if base.is_dir() and os.path.splitdrive(str(base))[0].upper() not in ("", drive):
            folder = Path(tempfile.mkdtemp(prefix="clew-xvol-", dir=base))
            test.addCleanup(shutil.rmtree, folder, True)
            return folder
    test.skipTest("다른 볼륨의 임시 폴더가 없다")


@unittest.skipUnless(os.name == "nt", "정션은 Windows 전용")
class CrossVolumeTest(PackHome):
    """S20 높음 1: 스킬 루트가 다른 볼륨으로 가는 정션이면 `~/.clew/backup/packs/`로 이름을 바꿀 수 없다."""

    def setUp(self):
        super().setUp()
        self.real = _other_volume_dir(self, self.home) / "skills"
        self.real.mkdir()
        self.skills.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["cmd", "/c", "mklink", "/J", str(self.skills), str(self.real)],
                       check=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        self.addCleanup(lambda: self.skills.exists() and os.rmdir(self.skills))

    def test_update_and_remove_modified_pack_across_volumes(self):
        packs.install(self.pack())
        target = self.skills / "demo"
        (target / "memo.md").write_text("갱신 전 메모", encoding="utf-8")
        self.commit = self.make_source({"SKILL.md": "v2", "sub/a.txt": "a"})
        installed, warnings, _ = packs.install(self.pack())
        self.assertEqual(installed, [target])
        self.assertEqual((target / "SKILL.md").read_text(encoding="utf-8"), "v2")
        backup_root = self.real.parent / "clew-pack-backup"
        self.assertTrue(any(str(backup_root) in w for w in warnings), warnings)
        (first,) = backup_root.iterdir()
        self.assertEqual((first / "memo.md").read_text(encoding="utf-8"), "갱신 전 메모")

        (target / "memo.md").write_text("제거 전 메모", encoding="utf-8")
        notes: list[str] = []
        self.assertEqual(packs.remove("demo", notes), [target])
        self.assertFalse(target.exists())
        self.assertTrue(any(str(backup_root) in w for w in notes), notes)
        memos = sorted((b / "memo.md").read_text(encoding="utf-8") for b in backup_root.iterdir())
        self.assertEqual(memos, ["갱신 전 메모", "제거 전 메모"])


class GitHubPackTest(PackHome):
    """Phase 1B: 매니페스트 밖 외부 GitHub 저장소(<owner/repo>) 설치 · 검증 · 제거."""

    def make_bare(self, name: str = "remote.git") -> Path:
        bare = self.tmp / name
        if bare.exists():
            shutil.rmtree(bare)
        subprocess.run(
            ["git", "clone", "--bare", "-q", str(self.source), str(bare)],
            check=True, capture_output=True, encoding="utf-8",
        )
        return bare

    def _human_input(self, answer: str):
        stdin = mock.Mock(isatty=mock.Mock(return_value=True))
        return mock.patch.multiple("sys", stdin=stdin), mock.patch("builtins.input", return_value=answer)

    def test_parse_github_spec_accepts_and_rejects(self):
        self.assertEqual(packs.parse_github_spec("Alice/My-Skill"), ("Alice", "My-Skill", "my-skill"))
        self.assertEqual(packs.parse_github_spec("alice/monorepo", "skills/My-Skill/"), ("alice", "monorepo", "my-skill"))
        self.assertEqual(packs.github_url("Alice", "My-Skill"), "https://github.com/Alice/My-Skill.git")

        bad_specs = [
            "", "onlyname", "a/b/c", "../demo", "alice/..", "alice/a..b", "a..b/demo",
            "./demo", "alice/.", "-alice/demo", "alice/-demo", "alice/evolve", "alice/EVOLVE",
            "alice/my skill", "alice/demo\n", "alice/demo\x00", "alice/bad_name", "alice/bad.name",
            "alice/" + "a" * 41, "https://github.com/alice/demo", "file:///tmp/demo", "git@github.com:a/b",
        ]
        for spec in bad_specs:
            with self.subTest(spec=spec), self.assertRaises(packs.PackError):
                packs.parse_github_spec(spec)

        for subpath in ("", "/", "../x", "a/../b", "/abs", "a\\b", "skills/evolve", "skills/bad_name"):
            with self.subTest(subpath=subpath), self.assertRaises(packs.PackError):
                packs.parse_github_spec("alice/monorepo", subpath)

    def test_github_file_url_is_for_tests_only(self):
        bare = self.make_bare()
        with mock.patch.object(packs, "github_url", return_value=bare.as_uri()):
            with self.assertRaisesRegex(packs.PackError, "출처 URL"):
                packs.resolve_github_pack("alice/demo")
            pack = packs.resolve_github_pack("alice/demo", allow_file=True)
        self.assertEqual(pack["commit"], self.commit)
        self.assertEqual(pack["name"], "demo")

    def test_github_install_preview_human_confirm_and_remove(self):
        bare = self.make_bare()
        allowing = functools.partial(packs.resolve_github_pack, allow_file=True)
        with mock.patch.object(packs, "github_url", return_value=bare.as_uri()), \
                mock.patch.object(packs, "resolve_github_pack", allowing):
            # 1) --yes는 외부 저장소에서 거부된다
            code, output = self.call("packs", "install", "Alice/Demo", "--yes")
            self.assertEqual(code, 1, output)
            self.assertIn("--yes를 쓸 수 없다", output)
            self.assertFalse((self.skills / "demo").exists())

            # 2) 파이프(non-tty) 입력은 confirm_human이 막는다
            non_tty = mock.Mock(isatty=mock.Mock(return_value=False))
            with mock.patch("sys.stdin", non_tty), mock.patch("builtins.input", return_value="y"):
                code, output = self.call("packs", "install", "Alice/Demo")
            self.assertEqual(code, 1, output)
            self.assertIn("매니페스트 밖 외부 저장소", output)
            self.assertIn(self.commit, output)
            self.assertFalse((self.skills / "demo").exists())

            # 3) 대화형 터미널에서 사람이 n으로 취소하면 아무것도 바꾸지 않는다
            p_stdin_n, p_input_n = self._human_input("n")
            with p_stdin_n, p_input_n:
                code, output = self.call("packs", "install", "Alice/Demo")
            self.assertEqual(code, 1, output)
            self.assertIn("취소했다", output)
            self.assertFalse((self.skills / "demo").exists())

            # 4) 대화형 터미널에서 사람이 y로 승인하면 SHA 고정 설치된다
            p_stdin, p_input = self._human_input("y")
            with p_stdin, p_input:
                code, output = self.call("packs", "install", "Alice/Demo")
            self.assertEqual(code, 0, output)
            self.assertIn("매니페스트 밖 외부 저장소", output)
            self.assertIn(f"source: {bare.as_uri()}", output)
            self.assertIn(f"commit: {self.commit}", output)
            self.assertIn("name: demo", output)
            self.assertIn(f"설치: {self.skills / 'demo'}", output)

        target = self.skills / "demo"
        self.assertTrue((target / "SKILL.md").is_file())
        mark = json.loads((target / packs.MARK).read_text(encoding="utf-8"))
        self.assertEqual(mark["name"], "demo")
        self.assertEqual(mark["commit"], self.commit)
        self.assertEqual(len(mark["commit"]), 40)
        self.assertEqual(mark["license"], "unknown (외부 GitHub)")

        # 4) clew packs remove <repo>로 정상 제거된다
        code, output = self.call("packs", "remove", "demo", "--yes")
        self.assertEqual(code, 0, output)
        self.assertIn("지움: ", output)
        self.assertFalse(target.exists())

    def test_github_missing_skill_md_is_refused_and_keeps_existing(self):
        # 기존 설치본이 있는 상태에서 SKILL.md 없는 커밋으로 갱신 시도
        packs.install(self.pack())
        target = self.skills / "demo"
        (target / "memo.md").write_text("기존 파일", encoding="utf-8")

        no_skill = self.tmp / "no-skill"
        no_skill.mkdir()
        subprocess.run(
            ["git", "-C", str(no_skill), "init", "-q"], check=True, capture_output=True,
        )
        (no_skill / "README.md").write_text("스킬 아님", encoding="utf-8")
        subprocess.run(
            ["git", "-C", str(no_skill), "-c", "user.name=t", "-c", "user.email=t@localhost",
             "-c", "commit.gpgsign=false", "-c", "core.hooksPath=none", "add", "-A"],
            check=True, capture_output=True,
        )
        subprocess.run(
            ["git", "-C", str(no_skill), "-c", "user.name=t", "-c", "user.email=t@localhost",
             "-c", "commit.gpgsign=false", "-c", "core.hooksPath=none", "commit", "-q", "-m", "no skill"],
            check=True, capture_output=True,
        )
        bare = self.tmp / "no-skill.git"
        subprocess.run(["git", "clone", "--bare", "-q", str(no_skill), str(bare)], check=True, capture_output=True)

        allowing = functools.partial(packs.resolve_github_pack, allow_file=True)
        p_stdin, p_input = self._human_input("y")
        with mock.patch.object(packs, "github_url", return_value=bare.as_uri()), \
                mock.patch.object(packs, "resolve_github_pack", allowing), \
                p_stdin, p_input:
            code, output = self.call("packs", "install", "alice/demo")
        self.assertEqual(code, 1, output)
        self.assertIn("SKILL.md가 없다", output)
        self.assertEqual((target / "SKILL.md").read_text(encoding="utf-8"), "v1")
        self.assertEqual((target / "memo.md").read_text(encoding="utf-8"), "기존 파일")

    def test_github_reinstall_backs_up_modified_folder(self):
        bare = self.make_bare()
        allowing = functools.partial(packs.resolve_github_pack, allow_file=True)
        p_stdin, p_input = self._human_input("y")
        with mock.patch.object(packs, "github_url", return_value=bare.as_uri()), \
                mock.patch.object(packs, "resolve_github_pack", allowing), \
                p_stdin, p_input:
            code, output = self.call("packs", "install", "alice/demo")
        self.assertEqual(code, 0, output)

        target = self.skills / "demo"
        (target / "user-note.md").write_text("사용자 메모", encoding="utf-8")
        (target / "SKILL.md").write_text("사용자 수정본", encoding="utf-8")

        # 원격에 새 커밋 반영 후 재설치 → 기존 수정 폴더 통째 백업
        self.commit = self.make_source({"SKILL.md": "v2", "sub/a.txt": "a"})
        bare = self.make_bare("remote-v2.git")
        p_stdin2, p_input2 = self._human_input("y")
        with mock.patch.object(packs, "github_url", return_value=bare.as_uri()), \
                mock.patch.object(packs, "resolve_github_pack", allowing), \
                p_stdin2, p_input2:
            code, output = self.call("packs", "install", "alice/demo")
        self.assertEqual(code, 0, output)
        self.assertIn("백업으로 옮겼다:", output)
        self.assertEqual((target / "SKILL.md").read_text(encoding="utf-8"), "v2")
        backups = list((self.home / ".clew" / "backup" / "packs").iterdir())
        self.assertEqual(len(backups), 1)
        self.assertEqual((backups[0] / "user-note.md").read_text(encoding="utf-8"), "사용자 메모")
        self.assertEqual((backups[0] / "SKILL.md").read_text(encoding="utf-8"), "사용자 수정본")

    def test_github_subpath_install_and_manifest_path_rejected(self):
        self.commit = self.make_source({"skills/sub-skill/SKILL.md": "sub-v1"})
        bare = self.make_bare("mono.git")
        allowing = functools.partial(packs.resolve_github_pack, allow_file=True)
        p_stdin, p_input = self._human_input("y")
        with mock.patch.object(packs, "github_url", return_value=bare.as_uri()), \
                mock.patch.object(packs, "resolve_github_pack", allowing), \
                p_stdin, p_input:
            code, output = self.call("packs", "install", "alice/monorepo", "--path", "skills/sub-skill")
        self.assertEqual(code, 0, output)
        self.assertIn("path: skills/sub-skill", output)
        target = self.skills / "sub-skill"
        self.assertEqual((target / "SKILL.md").read_text(encoding="utf-8"), "sub-v1")
        self.assertEqual(self.call("packs", "remove", "sub-skill", "--yes")[0], 0)

        # 매니페스트 팩에 --path를 주면 거부한다
        code, output = self.call("packs", "install", "humanizer", "--path", "skills/x", "--yes")
        self.assertEqual(code, 1, output)
        self.assertIn("--path는 외부 GitHub 저장소", output)

    def test_github_confirm_body_shows_staged_content_and_reject_cleans_up(self):
        # P2: 확인 창을 띄우기 전에 받아 둔 본문의 요약이 창 본문에 있어야 한다.
        bare = self.make_bare()
        temp = self.tmp / "clew-pack-stage"
        temp.mkdir()
        allowing = functools.partial(packs.resolve_github_pack, allow_file=True)
        seen = {}

        def reject(title, body):
            seen["body"] = body
            seen["staged"] = (temp / "repo" / "SKILL.md").is_file()
            return False

        with mock.patch.object(packs, "github_url", return_value=bare.as_uri()), \
                mock.patch.object(packs, "resolve_github_pack", allowing), \
                mock.patch.object(packs.tempfile, "mkdtemp", return_value=str(temp)), \
                mock.patch("clew.commands.packs.confirm_human", side_effect=reject):
            code, output = self.call("packs", "install", "alice/demo")
        self.assertEqual(code, 1, output)
        self.assertIn("취소했다", output)
        self.assertTrue(seen["staged"], "확인 전에 내려받아야 한다")
        for expected in ("파일: 2개 · 3 바이트 (실행 파일 0개)", "  - SKILL.md (2 B)", "  - sub/a.txt (1 B)",
                         f"스테이징 경로: {(temp / 'repo').resolve()}", "SKILL.md 미리보기:", "  | v1",
                         "guard.scan 경고: 0건", f"source: {bare.as_uri()}", f"commit: {self.commit}"):
            self.assertIn(expected, seen["body"])
            self.assertIn(expected, output)  # 터미널 미리보기에도 같이 보인다
        self.assertFalse((self.skills / "demo").exists())
        self.assertFalse(temp.exists(), "거부하면 임시 폴더를 지운다")

    def test_github_preview_flags_secrets_and_hides_control_chars_then_installs_staged(self):
        token = "ghp" + "_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
        lines = ["# 제목\x1b[2J‮", token] + [f"줄 {n}" for n in range(25)]
        self.commit = self.make_source({"SKILL.md": "\n".join(lines)})
        bare = self.make_bare("remote-secret.git")
        allowing = functools.partial(packs.resolve_github_pack, allow_file=True)
        with mock.patch.object(packs, "github_url", return_value=bare.as_uri()), \
                mock.patch.object(packs, "resolve_github_pack", allowing), \
                mock.patch.object(packs, "_download", wraps=packs._download) as download, \
                mock.patch("clew.commands.packs.confirm_human", return_value=True) as confirm:
            code, output = self.call("packs", "install", "alice/demo")
        self.assertEqual(code, 0, output)
        body = confirm.call_args.args[1]
        self.assertIn("guard.scan 경고: 1건", body)
        self.assertIn("SKILL.md:2 토큰", body)
        self.assertIn("  | # 제목?[2J?", body)
        self.assertNotIn("\x1b", body)
        self.assertNotIn("‮", body)
        self.assertIn("줄 17", body)
        self.assertNotIn("줄 18", body)  # 앞 20줄만 보인다
        self.assertEqual(download.call_count, 1, "승인한 본문을 다시 받지 않고 설치한다")
        self.assertEqual((self.skills / "demo" / "SKILL.md").read_text(encoding="utf-8"), "\n".join(lines))

    def test_github_stage_summary_skips_frontmatter_counts_execs_and_caps_files(self):
        source = self.tmp / "stage-src"
        source.mkdir()
        skill_text = "---\nname: demo\ndescription: 숨겨질 앞머리\n---\n\n# 실제 본문\n핵심 지시\n"
        (source / "SKILL.md").write_text(skill_text, encoding="utf-8")
        (source / "scripts").mkdir()
        (source / "scripts" / "run.py").write_text("print(1)\n", encoding="utf-8")
        (source / "scripts" / "setup.sh").write_text("echo 1\n", encoding="utf-8")
        (source / "scripts" / "check.ps1").write_text("Write-Host 1\n", encoding="utf-8")
        files = [Path("SKILL.md"), Path("scripts/run.py"), Path("scripts/setup.sh"), Path("scripts/check.ps1")]
        for i in range(18):
            rel = Path(f"docs/doc_{i:02d}.md")
            (source / rel).parent.mkdir(parents=True, exist_ok=True)
            (source / rel).write_text("ok", encoding="utf-8")
            files.append(rel)

        summary = "\n".join(packs.stage_summary(packs.Staged(source, files, {})))
        self.assertIn("파일: 22개 · ", summary)
        self.assertIn("(실행 파일 3개)", summary)
        self.assertIn("  - SKILL.md (", summary)
        self.assertIn("  - 외 2개", summary)
        self.assertIn(f"스테이징 경로: {source}", summary)
        self.assertIn("  | # 실제 본문", summary)
        self.assertIn("  | 핵심 지시", summary)
        self.assertNotIn("숨겨질 앞머리", summary)

        # 본문이 빈 frontmatter-only SKILL.md는 원문을 그대로 미리보기에 보여준다.
        (source / "SKILL.md").write_text("---\nname: only-fm\n---\n", encoding="utf-8")
        fallback = "\n".join(packs.stage_summary(packs.Staged(source, [Path("SKILL.md")], {})))
        self.assertIn("  | name: only-fm", fallback)

    def test_github_external_pack_appears_in_list(self):
        bare = self.make_bare()
        allowing = functools.partial(packs.resolve_github_pack, allow_file=True)
        p_stdin, p_input = self._human_input("y")
        with mock.patch.object(packs, "github_url", return_value=bare.as_uri()), \
                mock.patch.object(packs, "resolve_github_pack", allowing), \
                p_stdin, p_input:
            code, output = self.call("packs", "install", "alice/demo")
        self.assertEqual(code, 0, output)

        code, listed = self.call("packs")
        self.assertEqual(code, 0, listed)
        self.assertIn(f"demo  external  {self.commit[:7]}  -  설치됨 (외부)", listed)


class PycacheIgnoreTest(PackHome):
    def test_source_files_ignores_pycache(self):
        origin = self.tmp / "local-pack"
        (origin / "scripts" / "__pycache__").mkdir(parents=True)
        (origin / "SKILL.md").write_text("# demo\n", encoding="utf-8")
        (origin / "scripts" / "tool.py").write_text("x = 1\n", encoding="utf-8")
        (origin / "scripts" / "__pycache__" / "tool.cpython-311.pyc").write_bytes(b"\x00\x01")
        _, files = packs._source_files(self.tmp, origin)
        rels = {p.as_posix() for p in files}
        self.assertEqual(rels, {"SKILL.md", "scripts/tool.py"})

    def test_is_pristine_ignores_pycache(self):
        origin = self.tmp / "local-pack"
        (origin / "scripts").mkdir(parents=True)
        (origin / "SKILL.md").write_text("# demo\n", encoding="utf-8")
        (origin / "scripts" / "tool.py").write_text("x = 1\n", encoding="utf-8")
        _, files = packs._source_files(self.tmp, origin)
        hashes = {p.as_posix(): packs._sha256(origin / p) for p in files}
        target = self.skills / "demo"
        packs._replace_folder(self.pack(), origin, files, hashes, target, [])
        self.assertTrue(packs._is_pristine(target))
        cache_dir = target / "scripts" / "__pycache__"
        cache_dir.mkdir(parents=True)
        (cache_dir / "tool.cpython-311.pyc").write_bytes(b"\x00\x01")
        self.assertTrue(packs._is_pristine(target))


if __name__ == "__main__":
    unittest.main()
