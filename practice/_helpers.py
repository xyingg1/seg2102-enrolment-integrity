"""Small helpers shared by the practice scripts."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
from common import (ADMIN_PW, DATA_ROOT, MONGO_HOST, PG_HOST, PG_PORT, mongo_admin, pg_admin)  # noqa: E402,F401


def title(t):
    print("\n" + "=" * 70 + f"\n{t}\n" + "=" * 70)


def tryit(label, fn):
    """Run one action and print ACCEPTED or REJECTED with the database's own error message."""
    print(f"\nTRY: {label}")
    try:
        r = fn()
        print("  -> ACCEPTED", "" if r is None else f"({r})")
        return True
    except Exception as e:  # noqa
        code = getattr(e, "code", None)
        msg = str(getattr(e, "details", {}) .get("errmsg", e) if hasattr(e, "details") and e.details else e).splitlines()[0]
        print(f"  -> REJECTED  code={code}  {type(e).__name__}: {msg[:110]}")
        return False
