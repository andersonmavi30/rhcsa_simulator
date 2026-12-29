"""Explicit filesystem operations for the current task's execution target.

Controller bookkeeping must use the ordinary filesystem, not this module.
Task code uses these operations within its existing execution-target context.
Remote arguments/results are JSON data, not interpolated Python or shell code.
A failed transport raises, never falls back to the controller filesystem.
"""
import builtins
import contextlib
import io
import json
import os
import pathlib
import shutil
import tempfile
from types import SimpleNamespace

from core.execution_target import get_active_target

# Only fixed operations called by trusted task code are supported. The protocol
# preserves whitespace, filenames with spaces and exact file contents.
_REMOTE = r'''
import json, os, pathlib, shutil, sys, tempfile
op, args, kwargs = json.loads(sys.argv[1])
operations = {
    "exists": os.path.exists, "lexists": os.path.lexists,
    "isfile": os.path.isfile, "isdir": os.path.isdir,
    "islink": os.path.islink, "getsize": os.path.getsize,
    "realpath": os.path.realpath, "listdir": os.listdir,
    "readlink": os.readlink, "access": os.access,
    "makedirs": os.makedirs, "chmod": os.chmod,
    "remove": os.remove, "rmdir": os.rmdir, "unlink": os.unlink,
    "copy": shutil.copy, "copy2": shutil.copy2, "move": shutil.move,
    "rmtree": shutil.rmtree, "which": shutil.which,
    "mkdtemp": tempfile.mkdtemp,
}
try:
    if op == "stat":
        st = os.stat(*args, **kwargs)
        value = {k: getattr(st, k) for k in (
            "st_mode", "st_ino", "st_dev", "st_nlink", "st_uid", "st_gid",
            "st_size", "st_atime", "st_mtime", "st_ctime",
            "st_atime_ns", "st_mtime_ns", "st_ctime_ns")}
    elif op == "read_text":
        with open(args[0], encoding="utf-8") as handle:
            value = handle.read()
    elif op == "write_text":
        with open(args[0], args[2], encoding="utf-8") as handle:
            value = handle.write(args[1])
    else:
        value = operations[op](*args, **kwargs)
    response = {"ok": True, "value": value}
except OSError as exc:
    response = {"ok": False, "errno": exc.errno, "error": str(exc)}
print("\nRHCSA_FS:" + json.dumps(response))
'''


def _remote_target():
    target = get_active_target()
    return target if target is not None and target.is_remote else None


def _call(op, local, *args, **kwargs):
    target = _remote_target()
    if target is None:
        return local(*args, **kwargs)
    args = [os.fspath(a) if isinstance(a, os.PathLike) else a for a in args]
    result = target.run(["python3", "-c", _REMOTE, json.dumps([op, args, kwargs])])
    if not result.success:
        raise OSError(f"{target.name}: filesystem {op} failed: {result.stderr}")
    try:
        rows = [line[len("RHCSA_FS:"):] for line in result.stdout.splitlines()
                if line.startswith("RHCSA_FS:")]
        if len(rows) != 1:
            raise ValueError("missing or ambiguous response")
        response = json.loads(rows[0])
        if not isinstance(response, dict) or type(response.get("ok")) is not bool:
            raise ValueError("invalid response envelope")
        if response["ok"] and "value" not in response:
            raise ValueError("missing response value")
        if not response["ok"] and not isinstance(response.get("error"), str):
            raise ValueError("missing response error")
        if response["ok"] and op in {"exists", "lexists", "isfile", "isdir", "islink", "access"} and type(response["value"]) is not bool:
            raise ValueError("invalid predicate response")
        if response["ok"] and op == "stat" and not isinstance(response["value"], dict):
            raise ValueError("invalid stat response")
    except (ValueError, TypeError) as exc:
        target.validation_error = f"{target.name}: invalid filesystem response ({op}: {exc})"
        raise OSError(target.validation_error) from exc
    if not response["ok"]:
        raise OSError(response.get("errno"), response["error"])
    value = response["value"]
    return SimpleNamespace(**value) if op == "stat" else value


def exists(path): return _call("exists", os.path.exists, path)
def lexists(path): return _call("lexists", os.path.lexists, path)
def isfile(path): return _call("isfile", os.path.isfile, path)
def isdir(path): return _call("isdir", os.path.isdir, path)
def islink(path): return _call("islink", os.path.islink, path)
def getsize(path): return _call("getsize", os.path.getsize, path)
def realpath(path): return _call("realpath", os.path.realpath, path)
def listdir(path): return _call("listdir", os.listdir, path)
def readlink(path): return _call("readlink", os.readlink, path)
def stat(path): return _call("stat", os.stat, path)
def access(path, mode): return _call("access", os.access, path, mode)
def makedirs(path, **kwargs): return _call("makedirs", os.makedirs, path, **kwargs)
def chmod(path, mode): return _call("chmod", os.chmod, path, mode)
def remove(path): return _call("remove", os.remove, path)
def rmdir(path): return _call("rmdir", os.rmdir, path)
def unlink(path): return _call("unlink", os.unlink, path)
def copy(src, dst): return _call("copy", shutil.copy, src, dst)
def copy2(src, dst): return _call("copy2", shutil.copy2, src, dst)
def move(src, dst): return _call("move", shutil.move, src, dst)
def rmtree(path, **kwargs): return _call("rmtree", shutil.rmtree, path, **kwargs)
def which(name): return _call("which", shutil.which, name)
def mkdtemp(**kwargs): return _call("mkdtemp", tempfile.mkdtemp, **kwargs)


def read_text(path):
    return _call("read_text", lambda p: pathlib.Path(p).read_text(), path)


def write_text(path, text, mode="w"):
    def local(p, value, m):
        with builtins.open(p, m) as file:
            return file.write(value)
    if mode not in ("w", "a"):
        raise ValueError("unsupported write mode")
    return _call("write_text", local, path, text, mode)


@contextlib.contextmanager
def open_text(path, mode="r"):
    """Task-only text stream; remote writes commit only after a clean body."""
    if _remote_target() is None:
        with builtins.open(path, mode) as file:
            yield file
        return
    if mode == "r":
        with io.StringIO(read_text(path)) as file:
            yield file
    elif mode in ("w", "a"):
        with io.StringIO() as file:
            yield file
            write_text(path, file.getvalue(), mode)
    else:
        raise ValueError("unsupported remote file mode")


class _TaskPath:
    """The small Path API used by task and validator code."""
    def __init__(self, path): self.path = os.fspath(path)
    def __str__(self): return self.path
    def __fspath__(self): return self.path
    def exists(self): return exists(self.path)
    def is_file(self): return isfile(self.path)
    def is_dir(self): return isdir(self.path)
    def is_symlink(self): return islink(self.path)
    def stat(self): return stat(self.path)
    def read_text(self): return read_text(self.path)
    def write_text(self, value): return write_text(self.path, value)
    def unlink(self): return unlink(self.path)
    def readlink(self): return readlink(self.path)
    def is_socket(self):
        import stat as s
        return s.S_ISSOCK(stat(self.path).st_mode)
    def is_block_device(self):
        import stat as s
        return s.S_ISBLK(stat(self.path).st_mode)
    def is_char_device(self):
        import stat as s
        return s.S_ISCHR(stat(self.path).st_mode)


def path(value):
    return _TaskPath(value) if _remote_target() is not None else pathlib.Path(value)
