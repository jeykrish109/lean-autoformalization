"""One serialized Lean server for generated Mathlib statements, with CLI fallback."""
import atexit
from collections import OrderedDict
import json
import logging
import os
from pathlib import Path
import queue
import re
import signal
import subprocess
import tempfile
import threading
import time
import uuid

from app.services.lean_process import execute

LOG = logging.getLogger(__name__)
LOCK = threading.Lock()
CACHE = OrderedDict()
SERVER = None
ENV = None
DISABLED = False


def read_frames(stream, inbox):
    try:
        while True:
            headers = {}
            while True:
                line = stream.readline()
                if not line:
                    return
                if not line.strip():
                    break
                key, value = line.decode().split(":", 1)
                headers[key.lower()] = value
            inbox.put(json.loads(stream.read(int(headers["content-length"]))))
    except (OSError, ValueError, KeyError):
        pass
    finally:
        inbox.put(None)


class Server:
    def __init__(self, root, deadline):
        self.tmp = tempfile.TemporaryDirectory(dir=root, prefix="worker_")
        path = Path(self.tmp.name) / "Scratch.lean"
        path.touch()
        self.uri = path.as_uri()
        self.version = 0
        self.inbox = queue.Queue()
        self.process = subprocess.Popen(
            ["lake", "env", "lean", "--server"], cwd=root, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
        threading.Thread(target=read_frames, args=(self.process.stdout, self.inbox),
                         daemon=True).start()
        try:
            self.send("initialize", dict(processId=os.getpid(), rootUri=root.as_uri(),
                      capabilities={"textDocument":{"publishDiagnostics":{"versionSupport":True}}}), 0)
            self.wait(0, deadline)
            self.send("initialized", {})
        except Exception:
            self.close()
            raise

    def close(self):
        p = self.process
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        p.wait()
        p.stdin.close()
        p.stdout.close()
        self.tmp.cleanup()

    def write(self, obj):
        data = json.dumps(dict(jsonrpc="2.0", **obj)).encode()
        self.process.stdin.write(f"Content-Length: {len(data)}\r\n\r\n".encode() + data)
        self.process.stdin.flush()

    def send(self, method, params, ident=None):
        obj = dict(method=method, params=params)
        if ident is not None:
            obj["id"] = ident
        self.write(obj)

    def wait(self, ident, deadline):
        diagnostics = []
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError()
            msg = self.inbox.get(timeout=remaining)
            if msg is None:
                raise RuntimeError("Lean exited")
            if "method" in msg and "id" in msg:
                result = ([None] * len(msg["params"]["items"])
                          if msg["method"] == "workspace/configuration" else None)
                self.write(dict(id=msg["id"], result=result))
            elif msg.get("method") == "textDocument/publishDiagnostics":
                p = msg["params"]
                if p["uri"] == self.uri and p.get("version") == ident:
                    if p.get("isIncremental"):
                        raise ValueError("Expected complete diagnostics")
                    diagnostics = p["diagnostics"]
            elif msg.get("id") == ident:
                if "error" in msg:
                    raise RuntimeError(str(msg["error"]))
                return diagnostics

    def check(self, source, filename, deadline):
        self.version += 1
        v = self.version
        marker = uuid.uuid4().hex
        text = source + f'\n#eval "{marker}"\n'
        doc = dict(uri=self.uri, version=v)
        if v == 1:
            self.send("textDocument/didOpen", dict(textDocument=dict(doc, languageId="lean4", text=text)))
        else:
            self.send("textDocument/didChange", dict(textDocument=doc, contentChanges=[dict(text=text)]))
        self.send("textDocument/waitForDiagnostics", doc, v)
        diagnostics = self.wait(v, deadline)
        if not any(marker in d["message"] and d.get("severity") == 3 for d in diagnostics):
            raise RuntimeError("Missing current document marker")
        lines = []
        failed = False
        for d in diagnostics:
            if marker in d["message"] and d.get("severity") == 3:
                continue
            level = {1:"error", 2:"warning", 3:"info", 4:"info"}[d["severity"]]
            failed |= level == "error"
            pos = d["range"]["start"]
            lines.append(f"{filename}:{pos['line']+1}:{pos['character']}: {level}: {d['message']}")
        if not failed and sum("declaration uses `sorry`" in line for line in lines) < source.count("theorem cand"):
            raise RuntimeError("Missing declaration diagnostics")
        return subprocess.CompletedProcess(["lean", "--server"], int(failed), "\n".join(lines), "")


def close():
    global SERVER
    if SERVER is not None:
        SERVER.close()
        SERVER = None


atexit.register(close)


def compile_source(source, workspace, filename, timeout):
    global SERVER, ENV, DISABLED
    root = Path(workspace).resolve()
    # Restrict reuse to generated single-line propositions. Never cache /verify or proof scripts.
    safe = re.fullmatch(
        r"(?:import Mathlib(?:\.\w+)*\n)+\n(?:theorem cand\d+ : [^\n]+ := by\n  sorry\s*)+",
        source)
    if not safe or any(tok in source for tok in ("--", "/-", "#", "run_tac")):
        return execute(source, root, filename, timeout)
    with LOCK:
        config = tuple((root / f).read_bytes() if (root / f).is_file() else b""
                       for f in ("lean-toolchain", "lake-manifest.json", "lakefile.toml"))
        env = (root, config, os.getenv("LEAN_PERSISTENT") == "1" and os.name == "posix")
        if env != ENV:
            close()
            CACHE.clear()
            ENV, DISABLED = env, False
        key = filename, source
        if key in CACHE:
            CACHE.move_to_end(key)
            return CACHE[key]
        result = None
        if env[2] and not DISABLED and source.startswith("import Mathlib\n"):
            deadline = time.monotonic() + timeout
            try:
                if SERVER is None:
                    SERVER = Server(root, deadline)
                result = SERVER.check(source, filename, deadline)
            except Exception as exc:
                LOG.warning("Disabling Lean server for this process: %r", exc)
                close()
                DISABLED = True
                timeout = deadline - time.monotonic()
                if timeout <= 0:
                    return subprocess.CompletedProcess(["lean","--server"],124,"","Lean worker timeout")
        if result is None:
            result = execute(source, root, filename, timeout)
        if result.returncode == 0:
            CACHE[key] = result
            if len(CACHE) > 128:
                CACHE.popitem(last=False)
        return result


def warmup(root):
    """Load Mathlib before the API declares readiness, without caching the probe."""
    if os.getenv("LEAN_PERSISTENT") != "1" or os.name != "posix":
        return
    seconds = int(os.getenv("LEAN_STARTUP_TIMEOUT", "300"))
    if seconds <= 0:
        raise ValueError("LEAN_STARTUP_TIMEOUT must be positive")
    source = "import Mathlib\n\ntheorem cand0 : True := by\n  sorry"
    LOG.warning("Loading Mathlib before accepting requests (limit %ds)", seconds)
    result = compile_source(source, root, "Warmup.lean", seconds)
    CACHE.pop(("Warmup.lean", source), None)
    if result.returncode or DISABLED or SERVER is None:
        raise RuntimeError("Mathlib warmup failed. Check Lean logs or restart without "
                           f"LEAN_PERSISTENT. {result.stderr} {result.stdout[:300]}")
    LOG.warning("Mathlib worker ready")
