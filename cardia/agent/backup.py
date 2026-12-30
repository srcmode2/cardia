"""Backup/restore drill: sqlite online backup + integrity check on copy.
Restore is verified on a copy, never over the live DB."""
import hashlib, os, sqlite3
from . import core

def backup(dest):
    if os.path.abspath(dest) == os.path.abspath(core.DB):
        raise core.InputError("backup destination must not be the live database")
    src = core.db()
    dst = sqlite3.connect(dest)
    with dst:
        src.backup(dst)
    dst.close(); src.close()
    return {"path": dest, "bytes": os.path.getsize(dest),
            "sha256": hashlib.sha256(open(dest, "rb").read()).hexdigest()}

def verify_restore(path):
    from urllib.parse import quote
    c = sqlite3.connect(f"file:{quote(os.path.abspath(path))}?mode=ro", uri=True)
    ok = c.execute("PRAGMA integrity_check").fetchone()[0]
    counts = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("patients", "recordings", "tasks", "audit")}
    c.close()
    return {"integrity_check": ok, "counts": counts, "restorable": ok == "ok"}
