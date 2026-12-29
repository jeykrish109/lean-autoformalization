"""Local trusted Lean only. A temporary directory is not a security sandbox."""
import os
from pathlib import Path
import re
import signal
import subprocess
from tempfile import TemporaryDirectory


def execute(source, workspace, filename, timeout=120):
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*\.lean", filename):
        raise ValueError("Expected a Lean basename")
    root = Path(workspace).resolve()
    with TemporaryDirectory(prefix="lean_", dir=root) as folder:
        path = Path(folder) / filename
        path.write_text(source, encoding="utf8")
        args = ["lake", "env", "lean", str(path.relative_to(root))]
        with subprocess.Popen(args, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, errors="replace", start_new_session=True) as child:
            try:
                out, err = child.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                if os.name == "posix":
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                else:
                    child.kill()
                child.wait()
                return subprocess.CompletedProcess(args, 124, "", f"Lean timed out after {timeout}s")
            return subprocess.CompletedProcess(args, child.returncode, out, err)
