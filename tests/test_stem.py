"""단계 3 시험: stem Tier 0(si_dim.py F8/B8) · Tier 1(tier1.py F9/B9, F10/B10, AST RCE, exit 2)."""

import importlib.util
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
STEM_SCRIPTS = REPO / "packs" / "stem" / "scripts"
DOMAIN_JSON = REPO / "packs" / "stem" / "references" / "assay_domain.json"


def _stem_python() -> str:
    return os.environ.get("CLEW_STEM_PYTHON") or sys.executable


def _has_tier1_deps(python_exe: str) -> bool:
    if python_exe == sys.executable:
        return bool(importlib.util.find_spec("pint") and importlib.util.find_spec("sympy"))
    done = subprocess.run(
        [python_exe, "-B", "-c", "import pint, sympy"],
        capture_output=True,
        text=True,
    )
    return done.returncode == 0


def _run_stem(script: str, args: list[str], python_exe: str | None = None) -> subprocess.CompletedProcess:
    exe = python_exe or sys.executable
    return subprocess.run(
        [exe, "-B", str(STEM_SCRIPTS / script), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


class StemDomainAndTier0Test(unittest.TestCase):
    def test_assay_domain_json_valid(self):
        data = json.loads(DOMAIN_JSON.read_text(encoding="utf-8"))
        self.assertEqual(data["domain_id"], "stem")
        self.assertEqual(data["schema_version"], "1")
        self.assertTrue(len(data["checkers"]) >= 2)

    def test_f8_dimensionally_valid_wrong_constant_only_sanity_checked(self):
        # F8: E = 2 * m * c**2 는 차원은 맞지만 Tier 0은 최대 sanity_checked만 낼 수 있다(pass 불가).
        units = json.dumps({"E": "kg*m**2/s**2", "m": "kg", "c": "m/s"})
        done = _run_stem("si_dim.py", ["--expr", "E = 2 * m * c**2", "--units", units])
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        rec = json.loads(done.stdout)
        self.assertEqual(rec["tier"], 0)
        self.assertEqual(rec["result"], "sanity_checked")

    def test_b8_dimensionless_coefficient_passes_as_sanity_checked(self):
        # B8: 무차원 계수 0.5가 있는 운동에너지 식 E = 0.5 * m * v**2
        units = json.dumps({"E": "kg*m**2/s**2", "m": "kg", "v": "m/s"})
        done = _run_stem("si_dim.py", ["--expr", "E = 0.5 * m * v**2", "--units", units])
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        rec = json.loads(done.stdout)
        self.assertEqual(rec["result"], "sanity_checked")

    def test_tier0_dimension_mismatch_fails(self):
        units = json.dumps({"F": "kg*m/s**2", "m": "kg", "v": "m/s"})
        done = _run_stem("si_dim.py", ["--expr", "F = m * v", "--units", units])
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        rec = json.loads(done.stdout)
        self.assertEqual(rec["result"], "fail")
        self.assertTrue(rec.get("counterexample"))

    def test_tier0_blocks_code_injection(self):
        units = json.dumps({"x": "m"})
        done = _run_stem("si_dim.py", ["--expr", "__import__('os').system('echo pwn') = x", "--units", units])
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)

    def test_tier1_missing_deps_exits_2_with_install_hint(self):
        if importlib.util.find_spec("pint") and importlib.util.find_spec("sympy"):
            self.skipTest("기본 Python에 Pint·SymPy가 이미 설치됨")
        payload = json.dumps({"lhs": "1 km", "rhs": "1000 m"})
        done = _run_stem("tier1.py", ["--mode", "unit", "--input", payload], python_exe=sys.executable)
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertIn("pint", (done.stdout + done.stderr).lower())
        self.assertIn("sympy", (done.stdout + done.stderr).lower())


class StemTier1Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.py = _stem_python()
        if not _has_tier1_deps(cls.py):
            raise unittest.SkipTest("Pint·SymPy 환경(CLEW_STEM_PYTHON)이 없어 Tier 1 시험을 건너뛴다")

    def test_f9_affine_temp_and_rad_hz_mismatch_blocked(self):
        for payload in (
            {"lhs": "10 degC + 10 degC", "rhs": "20 degC", "kind": "affine_add"},
            {"lhs": "1 rad/s", "rhs": "1 Hz"},
            {"lhs": "1 radian/second", "rhs": "1 hertz"},
            {"lhs": "1 N", "rhs": "1 dyn"},
        ):
            with self.subTest(payload=payload):
                done = _run_stem("tier1.py", ["--mode", "unit", "--input", json.dumps(payload)], python_exe=self.py)
                self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
                rec = json.loads(done.stdout)
                self.assertEqual(rec["result"], "fail")

    def test_b9_same_unit_different_prefix_passes(self):
        payload = {"lhs": "1.5 kW", "rhs": "1500 W"}
        done = _run_stem("tier1.py", ["--mode", "unit", "--input", json.dumps(payload)], python_exe=self.py)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        rec = json.loads(done.stdout)
        self.assertEqual(rec["tier"], 1)
        self.assertEqual(rec["result"], "pass")

    def test_f10_sympy_without_assumption_fails(self):
        # F10: 가정 없는 sqrt(x**2) == x 는 x < 0 반례로 실패해야 한다.
        payload = {"lhs": "sqrt(x**2)", "rhs": "x", "assumptions": {}}
        done = _run_stem("tier1.py", ["--mode", "sympy", "--input", json.dumps(payload)], python_exe=self.py)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        rec = json.loads(done.stdout)
        self.assertEqual(rec["result"], "fail")

    def test_b10_sympy_with_positive_assumption_passes(self):
        # B10: x positive=True 가정 명시 시 sqrt(x**2) == x 통과
        payload = {"lhs": "sqrt(x**2)", "rhs": "x", "assumptions": {"x": {"positive": True}}}
        done = _run_stem("tier1.py", ["--mode", "sympy", "--input", json.dumps(payload)], python_exe=self.py)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        rec = json.loads(done.stdout)
        self.assertEqual(rec["result"], "pass")

    def test_tier1_sympy_blocks_ast_rce_injection(self):
        payload = {"lhs": "__import__('os').system('echo pwn')", "rhs": "0", "assumptions": {}}
        done = _run_stem("tier1.py", ["--mode", "sympy", "--input", json.dumps(payload)], python_exe=self.py)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        rec = json.loads(done.stdout)
        self.assertEqual(rec["result"], "fail")
        self.assertIn("AST", rec.get("counterexample", ""))


if __name__ == "__main__":
    unittest.main()
