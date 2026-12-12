"""호환 별칭 — 정본은 `clew.core.hooks.token_gate`다."""
import sys
from clew.core.hooks import token_gate as _target

sys.modules[__name__] = _target
