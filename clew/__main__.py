"""`py -3 -m clew <명령>` 진입점. 명령 모듈은 필요할 때만 import 한다."""

import importlib
import sys

COMMANDS = (
    "init", "doctor", "uninstall", "sync", "rollback", "evolve", "pending", "approve", "reject",
    "edit", "later", "privacy", "report", "cost", "update", "packs", "status", "mcp", "vault", "project",
    "profile", "lens", "relay", "rules", "proof", "shield",
)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    # CP949 콘솔 · 파이프에서도 한글 출력이 깨지거나 죽지 않게 한다.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if not argv or argv[0] not in COMMANDS:
        print(f"사용법: clew <{' | '.join(COMMANDS)}>", file=sys.stderr)
        return 2
    return importlib.import_module(f"clew.commands.{argv[0]}").run(argv[1:])


if __name__ == "__main__":
    sys.exit(main())
