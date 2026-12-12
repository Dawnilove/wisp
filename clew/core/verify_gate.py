"""호환 별칭 — 정본은 `clew.core.hooks.verify_gate`다."""
import sys
from clew.core.hooks import verify_gate as _target

sys.modules[__name__] = _target
