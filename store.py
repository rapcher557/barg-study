import contextlib
import fcntl
import json
import os
import tempfile
import threading
from pathlib import Path

class Database:
    def __init__(self, path):
        self.folder = Path(path)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.file = self.folder / "pariya.json"
        self.pending_restore=None
        self.busy=0
        self.mutex = threading.RLock()

    @contextlib.contextmanager
    def working(self):
        with self.mutex:
            self.busy+=1
        try:
            yield
        finally:
            with self.mutex:
                self.busy-=1

    @contextlib.contextmanager
    def transaction(self, write=False):
        with self.mutex, (self.folder / ".database.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
            if self.file.exists():
                with self.file.open(encoding="utf-8") as f:
                    data = json.load(f)
                if data.get("schema") != 1:
                    raise RuntimeError("Unsupported database schema")
            else:
                data = {"schema": 1, "users": {}, "offset": 0, "jobs": {}}
            yield data
            if write:
                fd, temporary = tempfile.mkstemp(dir=self.folder, prefix=".pariya-")
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as out:
                        json.dump(data, out, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
                        out.flush()
                        os.fsync(out.fileno())
                    os.replace(temporary, self.file)
                    directory = os.open(self.folder, os.O_RDONLY)
                    try:
                        os.fsync(directory)
                    finally:
                        os.close(directory)
                finally:
                    Path(temporary).unlink(missing_ok=True)

def account(db, uid):
    return db["users"].setdefault(uid, {"exams": {}, "insight": {}, "prompts": {}})
