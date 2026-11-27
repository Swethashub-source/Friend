"""Small encrypted files protected by the signed-in Windows account (DPAPI).

These files are credentials and a retry spool, not a second application database.
Never fall back to plaintext if encryption fails.
"""

import ctypes
import hashlib
import json
import os
from ctypes import wintypes
from pathlib import Path
from uuid import uuid4


def data_directory() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Friend"


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def protect(value: bytes, *, decrypt: bool = False) -> bytes:
    if os.name != "nt":
        raise OSError("Remembered sign-in is supported on Windows only.")
    buffer = ctypes.create_string_buffer(value)
    source = Blob(len(value), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    target = Blob()
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    function = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    function.argtypes = [
        ctypes.POINTER(Blob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(Blob),
    ]
    function.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)):
        raise OSError("Windows could not protect or open Friend's private storage.")
    try:
        return ctypes.string_at(target.data, target.size)
    finally:
        kernel.LocalFree(target.data)


class PrivateStore:
    def __init__(self, project_url: str, root: Path | None = None):
        scope = hashlib.sha256(project_url.encode()).hexdigest()[:24]
        self.root = (root or data_directory()) / scope

    def read(self, name: str):
        path = self.root / name
        if not path.exists():
            return None
        return json.loads(protect(path.read_bytes(), decrypt=True))

    def write(self, name: str, value) -> None:
        content = protect(json.dumps(value).encode())
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")
        with temporary.open("wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)

    def remove(self, name: str) -> None:
        (self.root / name).unlink(missing_ok=True)

    def installation_id(self) -> str:
        identity = self.read("installation.bin")
        if identity is None:
            identity = str(uuid4())
            self.write("installation.bin", identity)
        return identity


class ActivityOutbox:
    """Each operation stays assigned to its original account and project."""

    def __init__(self, store: PrivateStore):
        self.store = store

    @staticmethod
    def _folder(user_id: str) -> str:
        return "pending/" + hashlib.sha256(user_id.encode()).hexdigest()

    def put(self, user_id: str, session) -> None:
        name = self._folder(user_id) + "/" + session.id + ".bin"
        self.store.write(
            name,
            {
                "user_id": user_id,
                "id": session.id,
                "started_at": session.started_at.isoformat(),
                "ended_at": session.ended_at.isoformat(),
                "active_seconds": session.active_seconds,
                "idle_seconds": session.idle_seconds,
            },
        )

    def pending(self, user_id: str):
        folder = self.store.root / self._folder(user_id)
        for path in sorted(folder.glob("*.bin")):
            name = path.relative_to(self.store.root).as_posix()
            record = self.store.read(name)
            if record["user_id"] != user_id:
                raise ValueError("Activity queue owner mismatch")
            yield name, record

    def count(self, user_id: str) -> int:
        return len(list((self.store.root / self._folder(user_id)).glob("*.bin")))
