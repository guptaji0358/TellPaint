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
    reg = Registry(on_event=emit)  # lifecycle events go to stdout as {"event":"lifecycle",...}
    q: "queue.Queue[dict | None]" = queue.Queue()
    cancelled: set[str] = set()
    # Job IDs accepted and not yet finished (pending or running). Guarded by state_lock.
    # The reader thread claims an ID here before queueing it; the main loop releases it
    # before the terminal event is emitted, so a client may reuse the ID as soon as it sees the result.
    active: set[str] = set()
    state_lock = threading.Lock()

    def finish_job(jid: str) -> None:
        with state_lock:
            active.discard(jid)
            cancelled.discard(jid)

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
            cmd = msg.get("cmd")
            if cmd == "cancel":
                # Only a live job can be cancelled; a stale cancel must not poison a later reuse of the ID.
                with state_lock:
                    if str(msg.get("id")) in active:
                        cancelled.add(str(msg.get("id")))
            elif cmd == "run" and msg.get("id") is not None:
                jid = str(msg["id"])
                with state_lock:
                    duplicate = jid in active
                    if not duplicate:
                        active.add(jid)
                        cancelled.discard(jid)
                if duplicate:
                    # Reject only the new request; the original job is neither cancelled nor overwritten.
                    emit({"event": "error", "id": jid, "error": {
                        "code": "duplicate_job",
                        "message": f"job id {jid} is already pending or running",
                        "hint": "wait for the original job to finish, or use a different id"}})
                else:
                    q.put(msg)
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

            tracked = msg.get("id") is not None
            try:
                check()
                emit({"event": "phase", "id": jid, "phase": "initializing"})
                result = run_job(reg, msg, lambda s, t, jid=jid: emit({"event": "progress", "id": jid, "step": s, "total": t}), check,
                                 phase=lambda ph, jid=jid: emit({"event": "phase", "id": jid, "phase": ph}))
                final = {"event": "result", "id": jid, **result}
            except TellPaintError as e:
                final = {"event": "error", "id": jid, "error": e.to_dict()}
            except Exception as e:  # never crash the worker on one bad job
                print(redact(f"worker internal error: {e!r}"), file=sys.stderr)
                final = {"event": "error", "id": jid, "error": {"code": "internal", "message": redact(str(e)), "hint": ""}}
            if tracked:
                finish_job(jid)  # release the ID before its terminal event is visible to the client
            emit(final)
        else:
            emit({"event": "error", "id": msg.get("id"), "error": {"code": "validation", "message": f"unknown cmd {cmd}", "hint": ""}})


if __name__ == "__main__":
    sys.exit(main())
