"""호환 별칭 — 정본은 `clew.core.hooks.reply_guard`다."""
import sys
from clew.core.hooks import reply_guard as _target

sys.modules[__name__] = _target
