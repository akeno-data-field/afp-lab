"""In-process serialization and bounded retries for Windows shared-file races."""
import json
import os
import tempfile
import threading
import time

_LOCK = threading.RLock()


def _retry(operation):
    for attempt in range(7):
        try:
            return operation()
        except OSError as exc:
            # WinError 5 / 32 / 33; a persistent permission issue still fails.
            if not isinstance(exc, PermissionError) and getattr(exc, 'winerror', None) not in (5,32,33):
                raise
            if attempt == 6:
                raise
            time.sleep(.025 * 2**attempt)


def atom(path, data):
    with _LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.write-')
        try:
            with os.fdopen(fd,'w',encoding='utf-8') as f:
                json.dump(data,f,ensure_ascii=False,allow_nan=False,indent=2)
                f.flush()
                os.fsync(f.fileno())
            _retry(lambda: os.replace(tmp,path))
        finally:
            if os.path.exists(tmp):
                _retry(lambda: os.unlink(tmp))


def read(path):
    with _LOCK:
        return _retry(lambda: json.loads(path.read_text(encoding='utf-8')))
