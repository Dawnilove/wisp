"""stem Tier 1 단위 · 기호 검사기 (Pint · SymPy 필수, 미설치 시 exit 2, AST 화이트리스트 RCE 방어)."""

import sys

sys.dont_write_bytecode = True
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

import argparse
import ast
import concurrent.futures
import importlib.util
import json
import math

ALLOWED_SYMPY_FUNCS = frozenset({"sqrt", "sin", "cos", "tan", "exp", "log", "Abs"})
ALLOWED_SYMPY_CONSTS = frozenset({"pi", "E"})
ALLOWED_ASSUMPTION_KEYS = frozenset({"real", "positive", "negative", "nonnegative", "integer", "nonzero"})


def check_dependencies() -> list[str]:
    missing: list[str] = []
    for pkg in ("pint", "sympy"):
        if importlib.util.find_spec(pkg) is None:
            missing.append(pkg)
    return missing


def validate_sympy_ast(expr_str: str) -> set[str]:
    """SymPy parse_expr 호출 전 AST 화이트리스트로 임의 코드 실행(RCE)을 차단한다."""
    try:
        tree = ast.parse(expr_str, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"AST 구문 오류: {exc}") from None

    symbols: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Expression, ast.Load, ast.BinOp, ast.UnaryOp)):
            continue
        if isinstance(node, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.UAdd, ast.USub)):
            continue
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            continue
        if isinstance(node, ast.Name):
            if node.id.startswith("_"):
                raise ValueError(f"AST 화이트리스트 위반: 밑줄 시작 식별자 금지 ({node.id})")
            if node.id not in ALLOWED_SYMPY_FUNCS and node.id not in ALLOWED_SYMPY_CONSTS:
                symbols.add(node.id)
            continue
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in ALLOWED_SYMPY_FUNCS:
                raise ValueError("AST 화이트리스트 위반: 허용되지 않은 함수 호출")
            if node.keywords:
                raise ValueError("AST 화이트리스트 위반: 키워드 인자 금지")
            continue
        raise ValueError(f"AST 화이트리스트 위반: 허용되지 않은 노드 ({type(node).__name__})")
    return symbols


def _unit_names(quantity) -> set[str]:
    return {str(u).lower() for u in quantity.units._units.keys()}


def run_unit_check(payload: dict, claim_id: str) -> dict:
    import pint

    ureg = pint.UnitRegistry()
    lhs_str = str(payload.get("lhs", "")).strip()
    rhs_str = str(payload.get("rhs", "")).strip()
    rel_tol = float(payload.get("rel_tol", 1e-9))
    if not math.isfinite(rel_tol) or rel_tol < 0:
        rel_tol = 1e-9

    def _fail(reason: str) -> dict:
        return {
            "check_id": "C-T1-U",
            "claim_id": claim_id,
            "tier": 1,
            "tool": f"pint/{pint.__version__}",
            "input": f"{lhs_str} == {rhs_str}",
            "result": "fail",
            "counterexample": reason,
        }

    try:
        if "+" in lhs_str and ("degC" in lhs_str or "degF" in lhs_str or "celsius" in lhs_str.lower() or "fahrenheit" in lhs_str.lower()):
            parts = [ureg.Quantity(p.strip()) for p in lhs_str.split("+")]
            q_lhs = parts[0]
            for part in parts[1:]:
                q_lhs = q_lhs + part
        else:
            q_lhs = ureg.Quantity(lhs_str)
        q_rhs = ureg.Quantity(rhs_str)

        # Pint 정규 단위 이름으로 각속도(radian/second) vs 주파수(hertz) 혼동 차단
        lhs_u = _unit_names(q_lhs)
        rhs_u = _unit_names(q_rhs)
        if ("radian" in lhs_u and "hertz" in rhs_u) or ("hertz" in lhs_u and "radian" in rhs_u):
            return _fail("각속도(radian/second)와 주파수(hertz)는 2*pi 계수 차이가 있어 직접 등치할 수 없다")

        if q_lhs.dimensionality != q_rhs.dimensionality:
            return _fail(f"차원 불일치: {q_lhs.dimensionality} != {q_rhs.dimensionality}")
        lhs_base = q_lhs.to_base_units()
        rhs_base = q_rhs.to_base_units()
        if not math.isclose(float(lhs_base.magnitude), float(rhs_base.magnitude), rel_tol=rel_tol, abs_tol=1e-12):
            return _fail(f"수치 불일치: {lhs_base} != {rhs_base}")
    except Exception as exc:
        return _fail(f"단위 계산 오류: {exc}")

    return {
        "check_id": "C-T1-U",
        "claim_id": claim_id,
        "tier": 1,
        "tool": f"pint/{pint.__version__}",
        "input": f"{lhs_str} == {rhs_str}",
        "result": "pass",
    }


def run_sympy_check(payload: dict, claim_id: str) -> dict:
    import sympy as sp
    from sympy.parsing.sympy_parser import parse_expr

    lhs_str = str(payload.get("lhs", "")).strip()
    rhs_str = str(payload.get("rhs", "")).strip()
    assumptions_map = payload.get("assumptions") or {}

    def _fail(reason: str) -> dict:
        return {
            "check_id": "C-T1-S",
            "claim_id": claim_id,
            "tier": 1,
            "tool": f"sympy/{sp.__version__}",
            "input": f"{lhs_str} == {rhs_str}",
            "result": "fail",
            "counterexample": reason,
        }

    try:
        syms = validate_sympy_ast(lhs_str) | validate_sympy_ast(rhs_str)
    except ValueError as exc:
        return _fail(str(exc))

    local_dict: dict[str, object] = {
        "sqrt": sp.sqrt,
        "sin": sp.sin,
        "cos": sp.cos,
        "tan": sp.tan,
        "exp": sp.exp,
        "log": sp.log,
        "Abs": sp.Abs,
        "pi": sp.pi,
        "E": sp.E,
    }
    for name in sorted(syms):
        raw_attrs = assumptions_map.get(name) or {"real": True}
        filtered = {k: bool(v) for k, v in raw_attrs.items() if k in ALLOWED_ASSUMPTION_KEYS}
        if not filtered:
            filtered = {"real": True}
        local_dict[name] = sp.Symbol(name, **filtered)

    try:
        lhs_expr = parse_expr(lhs_str, local_dict=local_dict, evaluate=False)
        rhs_expr = parse_expr(rhs_str, local_dict=local_dict, evaluate=False)
        diff = sp.simplify(lhs_expr - rhs_expr)
    except Exception as exc:
        return _fail(f"SymPy 파싱/단순화 오류: {exc}")

    if diff == 0:
        return {
            "check_id": "C-T1-S",
            "claim_id": claim_id,
            "tier": 1,
            "tool": f"sympy/{sp.__version__}",
            "input": f"{lhs_str} == {rhs_str}",
            "result": "pass",
        }
    return _fail(f"항등식 불일치: simplify(lhs - rhs) = {diff}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="stem Tier 1 Pint · SymPy 검사 CLI")
    parser.add_argument("--mode", required=True, choices=("unit", "sympy"))
    parser.add_argument("--input", required=True, help="입력 JSON 문자열")
    parser.add_argument("--timeout", type=float, default=5.0)
    parser.add_argument("--claim-id", default="CL-000")
    return parser


def main(argv: list[str] | None = None) -> int:
    missing = check_dependencies()
    if missing:
        msg = (
            f"stem Tier 1 필수 패키지 누락: {', '.join(missing)}. "
            "격리 가상환경에 `pip install pint sympy`로 설치한 뒤 CLEW_STEM_PYTHON으로 지정하십시오."
        )
        print(json.dumps({"error": msg, "missing": missing}, ensure_ascii=False), file=sys.stderr)
        return 2

    args = build_parser().parse_args(argv)
    try:
        payload = json.loads(args.input)
        if not isinstance(payload, dict):
            raise ValueError("--input은 JSON 객체여야 한다")
    except (ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"result": "fail", "counterexample": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1

    fn = run_unit_check if args.mode == "unit" else run_sympy_check
    timeout = max(0.5, float(args.timeout))
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        fut = pool.submit(fn, payload, args.claim_id)
        try:
            rec = fut.result(timeout=timeout)
        except concurrent.futures.TimeoutError:
            rec = {
                "check_id": "C-T1-TIMEOUT",
                "claim_id": args.claim_id,
                "tier": 1,
                "tool": f"tier1/{args.mode}",
                "input": str(payload),
                "result": "fail",
                "counterexample": f"실행 시간 상한({timeout}s) 초과",
            }
    print(json.dumps(rec, ensure_ascii=False, sort_keys=True))
    return 0 if rec["result"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
