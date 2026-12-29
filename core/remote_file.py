"""Compare-and-replace a specific remote configuration file atomically."""
# The caller supplies the exact observed content, not a regex or a glob.
# Preserve the original mode, owner and extended attributes (including SELinux
# when supported). Reject symlinks, unexpected changes and nonregular files.
REPLACE_SCRIPT = """
import os, pathlib, shutil, stat, sys, tempfile
p = pathlib.Path(sys.argv[1])
old, new = sys.argv[2:]
st = p.lstat()
if not stat.S_ISREG(st.st_mode) or p.read_text() != old:
    raise RuntimeError('Configuration changed or is not a regular file')
fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix='.rhcsa-')
try:
    with os.fdopen(fd, 'w') as f:
        f.write(new)
        f.flush()
        os.fsync(f.fileno())
    os.chown(tmp, st.st_uid, st.st_gid)
    shutil.copystat(p, tmp)
    if p.lstat().st_ino != st.st_ino or p.read_text() != old:
        raise RuntimeError('Configuration changed during cleanup')
    os.replace(tmp, p)
finally:
    if os.path.exists(tmp):
        os.unlink(tmp)
"""


def replace_remote_file(target, path, old, new):
    if old == new:
        return True
    return target.run(["python3", "-c", REPLACE_SCRIPT, path, old, new], timeout=30).success
