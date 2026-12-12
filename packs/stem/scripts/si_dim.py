"""stem Tier 0 결정론 차원 검사기 (stdlib 전용). 통과해도 최대 sanity_checked만 낸다."""

import sys

sys.dont_write_bytecode = True
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

import argparse
import ast
import json
from fractions import Fraction

# SI 7개 기본 차원: (L, M, T, I, Theta, N, J)
DIM_ZERO = (Fraction(0),) * 7
BASE_UNITS: dict[str, tuple[Fraction, ...]] = {
    "1": DIM_ZERO,
    "rad": DIM_ZERO,
    "m": (Fraction(1), Fraction(0), Fraction(0), Fraction(0), Fraction(0), Fraction(0), Fraction(0)),
    "kg": (Fraction(0), Fraction(1), Fraction(0), Fraction(0), Fraction(0), Fraction(0), Fraction(0)),
    "s": (Fraction(0), Fraction(0), Fraction(1), Fraction(0), Fraction(0), Fraction(0), Fraction(0)),
    "A": (Fraction(0), Fraction(0), Fraction(0), Fraction(1), Fraction(0), Fraction(0), Fraction(0)),
    "K": (Fraction(0), Fraction(0), Fraction(0), Fraction(0), Fraction(1), Fraction(0), Fraction(0)),
    "mol": (Fraction(0), Fraction(0), Fraction(0), Fraction(0), Fraction(0), Fraction(1), Fraction(0)),
    "cd": (Fraction(0), Fraction(0), Fraction(0), Fraction(0), Fraction(0), Fraction(0), Fraction(1)),
    "Hz": (Fraction(0), Fraction(0), Fraction(-1), Fraction(0), Fraction(0), Fraction(0), Fraction(0)),
    "N": (Fraction(1), Fraction(1), Fraction(-2), Fraction(0), Fraction(0), Fraction(0), Fraction(0)),
    "J": (Fraction(2), Fraction(1), Fraction(-2), Fraction(0), Fraction(0), Fraction(0), Fraction(0)),
    "W": (Fraction(2), Fraction(1), Fraction(-3), Fraction(0), Fraction(0), Fraction(0), Fraction(0)),
    "Pa": (Fraction(-1), Fraction(1), Fraction(-2), Fraction(0), Fraction(0), Fraction(0), Fraction(0)),
    "V": (Fraction(2), Fraction(1), Fraction(-3), Fraction(-1), Fraction(0), Fraction(0), Fraction(0)),
}


def _dim_mul(a: tuple[Fraction, ...], b: tuple[Fraction, ...]) -> tuple[Fraction, ...]:
    return tuple(x + y for x, y in zip(a, b))


def _dim_div(a: tuple[Fraction, ...], b: tuple[Fraction, ...]) -> tuple[Fraction, ...]:
    return tuple(x - y for x, y in zip(a, b))


def _dim_pow(a: tuple[Fraction, ...], exp: Fraction) -> tuple[Fraction, ...]:
    return tuple(x * exp for x in a)


def _eval_dim_node(node: ast.AST, env: dict[str, tuple[Fraction, ...]]) -> tuple[Fraction, ...]:
    if isinstance(node, ast.Expression):
        return _eval_dim_node(node.body, env)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return DIM_ZERO
    if isinstance(node, ast.Name):
        if node.id not in env:
            raise ValueError(f"정의되지 않은 심볼/단위: {node.id}")
        return env[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        return _eval_dim_node(node.operand, env)
    if isinstance(node, ast.BinOp):
        left = _eval_dim_node(node.left, env)
        if isinstance(node.op, (ast.Add, ast.Sub)):
            right = _eval_dim_node(node.right, env)
            if left != right:
                raise ValueError(f"덧셈/뺄셈 차원 불일치: {left} != {right}")
            return left
        if isinstance(node.op, ast.Mult):
            return _dim_mul(left, _eval_dim_node(node.right, env))
        if isinstance(node.op, ast.Div):
            return _dim_div(left, _eval_dim_node(node.right, env))
        if isinstance(node.op, ast.Pow):
            exp = _eval_constant_number(node.right)
            return _dim_pow(left, exp)
    raise ValueError(f"허용되지 않는 AST 노드: {type(node).__name__}")


def _eval_constant_number(node: ast.AST) -> Fraction:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return Fraction(str(node.value))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_eval_constant_number(node.operand)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd):
        return _eval_constant_number(node.operand)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        return _eval_constant_number(node.left) / _eval_constant_number(node.right)
    raise ValueError("거듭제곱 지수는 무차원 상수여야 한다")


def parse_unit_dim(unit_expr: str) -> tuple[Fraction, ...]:
    tree = ast.parse(unit_expr.strip(), mode="eval")
    return _eval_dim_node(tree, BASE_UNITS)


def check_equation_dimensions(expr: str, unit_map: dict[str, str], claim_id: str = "CL-000") -> dict:
    """등식 양변의 SI 차원을 비교한다. 차원이 일치해도 최대 sanity_checked만 반환한다."""
    if "=" not in expr or expr.count("=") != 1:
        return {
            "check_id": "C-T0",
            "claim_id": claim_id,
            "tier": 0,
            "tool": "si_dim/1.0",
            "input": expr,
            "result": "fail",
            "counterexample": "단일 등식('=') 형식이 아니다",
        }
    lhs_str, rhs_str = (part.strip() for part in expr.split("=", 1))
    try:
        var_dims = {var: parse_unit_dim(u) for var, u in unit_map.items()}
        lhs_dim = _eval_dim_node(ast.parse(lhs_str, mode="eval"), var_dims)
        rhs_dim = _eval_dim_node(ast.parse(rhs_str, mode="eval"), var_dims)
    except (SyntaxError, ValueError, ZeroDivisionError) as exc:
        return {
            "check_id": "C-T0",
            "claim_id": claim_id,
            "tier": 0,
            "tool": "si_dim/1.0",
            "input": expr,
            "result": "fail",
            "counterexample": str(exc),
        }

    if lhs_dim != rhs_dim:
        return {
            "check_id": "C-T0",
            "claim_id": claim_id,
            "tier": 0,
            "tool": "si_dim/1.0",
            "input": expr,
            "result": "fail",
            "counterexample": f"차원 불일치: LHS={tuple(str(x) for x in lhs_dim)} != RHS={tuple(str(x) for x in rhs_dim)}",
        }
    return {
        "check_id": "C-T0",
        "claim_id": claim_id,
        "tier": 0,
        "tool": "si_dim/1.0",
        "input": expr,
        "result": "sanity_checked",
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="stem Tier 0 SI 차원 검사 CLI")
    parser.add_argument("--expr", required=True, help="등식 문자열 (예: 'E = 0.5 * m * v**2')")
    parser.add_argument("--units", required=True, help="변수별 단위 JSON 객체")
    parser.add_argument("--samples", type=int, default=5)
    parser.add_argument("--claim-id", default="CL-000")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        unit_map = json.loads(args.units)
        if not isinstance(unit_map, dict):
            raise ValueError("--units는 JSON 객체여야 한다")
    except (ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"result": "fail", "counterexample": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    rec = check_equation_dimensions(args.expr, unit_map, claim_id=args.claim_id)
    print(json.dumps(rec, ensure_ascii=False, sort_keys=True))
    return 0 if rec["result"] == "sanity_checked" else 1


if __name__ == "__main__":
    raise SystemExit(main())
