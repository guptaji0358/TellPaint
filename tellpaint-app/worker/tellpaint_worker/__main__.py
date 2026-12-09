"""JSON-lines worker. stdin: one JSON request per line; stdout: one JSON event per line.

Requests : {"cmd":"run","id":..,"op":..,"workspace":..,"params":{..}} | {"cmd":"cancel","id":..}
           {"cmd":"capabilities"} | {"cmd":"diagnostics"} | {"cmd":"shutdown"}
Events   : {"event":"ready"} {"event":"phase","id","phase"} {"event":"progress","id","step","total"}
           {"event":"diagnostics","resources":{..}}
           {"event":"result","id","artifacts":[..],"meta":{..}} {"event":"error","id","error":{..}}
           {"event":"capabilities","backends":[..]}
Only JSON goes to stdout; diagnostics go to stderr.
"""
from __future__ import annotations

import json
import queue
import sys
import threading

from .errors import TellPaintError, Cancelled
from .jobs import run_job
from .remote.config import redact
from .registry import Registry
from .resources import resource_snapshot

_out_lock = threading.Lock()


def emit(obj: dict) -> None:
    with _out_lock:
        sys.stdout.write(json.dumps(obj) + "\n")
        sys.stdout.flush()


def main() -> int:
    reg = Registry()
    q: "queue.Queue[dict | None]" = queue.Queue()
    cancelled: set[str] = set()

    def reader():
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError as e:
                emit({"event": "error", "id": None, "error": {"code": "validation", "message": f"bad json: {e}", "hint": ""}})
                continue
            if msg.get("cmd") == "cancel":
                cancelled.add(str(msg.get("id")))
            else:
                q.put(msg)
        q.put(None)

    threading.Thread(target=reader, daemon=True).start()
    emit({"event": "ready"})
    while True:
        msg = q.get()
        if msg is None or msg.get("cmd") == "shutdown":
            return 0
        cmd = msg.get("cmd")
        if cmd == "capabilities":
            emit({"event": "capabilities", "backends": reg.describe()})
        elif cmd == "diagnostics":
            from .resources import resource_snapshot

            emit({"event": "diagnostics", "resources": resource_snapshot()})
        elif cmd == "run":
            jid = str(msg.get("id"))

            def check(jid=jid):
                if jid in cancelled:
                    raise Cancelled("job cancelled")

            try:
                check()
                emit({"event": "phase", "id": jid, "phase": "initializing"})
                result = run_job(reg, msg, lambda s, t, jid=jid: emit({"event": "progress", "id": jid, "step": s, "total": t}), check,
                                 phase=lambda ph, jid=jid: emit({"event": "phase", "id": jid, "phase": ph}))
                emit({"event": "result", "id": jid, **result})
            except TellPaintError as e:
                emit({"event": "error", "id": jid, "error": e.to_dict()})
            except Exception as e:  # never crash the worker on one bad job
                print(redact(f"worker internal error: {e!r}"), file=sys.stderr)
                emit({"event": "error", "id": jid, "error": {"code": "internal", "message": redact(str(e)), "hint": ""}})
        else:
            emit({"event": "error", "id": msg.get("id"), "error": {"code": "validation", "message": f"unknown cmd {cmd}", "hint": ""}})


if __name__ == "__main__":
    sys.exit(main())
