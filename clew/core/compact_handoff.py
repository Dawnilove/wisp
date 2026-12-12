"""호환 별칭 — 정본은 `clew.core.hooks.compact_handoff`다."""
import sys
from clew.core.hooks import compact_handoff as _target

sys.modules[__name__] = _target
