"""호환 별칭 — 정본은 `clew.core.hooks.session_length`다."""
import sys
from clew.core.hooks import session_length as _target

sys.modules[__name__] = _target
