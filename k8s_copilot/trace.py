"""Investigation trace (Q47) and resource usage tracker (Q78)."""
from __future__ import annotations

import json
import time
import tracemalloc
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .schemas import Usage


class Trace:
    """Append-only, auditable record of everything the agent did and decided."""

    def __init__(self):
        self.events: list[dict[str, Any]] = []

    def emit(self, type_: str, **data: Any) -> dict:
        ev = {"seq": len(self.events) + 1, "at": datetime.now(timezone.utc).strftime("%H:%M:%S.%f")[:-3], "type": type_}
        ev.update(data)
        self.events.append(ev)
        return ev

    def write_jsonl(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            for e in self.events:
                f.write(json.dumps(e, default=str) + "\n")

    def to_markdown(self) -> str:
        lines = ["# Investigation trace", ""]
        for e in self.events:
            t = e["type"]
            body = {k: v for k, v in e.items() if k not in ("seq", "at", "type")}
            if t == "tool_call":
                lines.append(f"{e['seq']:>3}. **tool** `{e['tool']}({json.dumps(e['args'])})` -> {e['n_items']} item(s)"
                             f"{' (UNAVAILABLE: ' + e['error'] + ')' if e.get('error') else ''}  _why: {e.get('reason','')}_")
            elif t == "policy_denied":
                lines.append(f"{e['seq']:>3}. **DENIED** `{e['tool']}` - {e['reason']}")
            elif t == "security_flag":
                lines.append(f"{e['seq']:>3}. **SECURITY** {e['kind']}: {e['detail']}")
            elif t == "hypothesis_update":
                lines.append(f"{e['seq']:>3}. hypothesis `{e['id']}` {e['failure_class']}: score {e['score']:.2f} -> {e['status']} {e.get('note','')}")
            else:
                lines.append(f"{e['seq']:>3}. **{t}** {json.dumps(body, default=str)[:400]}")
        return "\n".join(lines) + "\n"


class UsageTracker:
    def __init__(self):
        self.u = Usage()
        self._t0 = 0.0
        self._c0 = 0.0
        self._models: set[str] = set()

    def start(self):
        self._t0, self._c0 = time.perf_counter(), time.process_time()
        if not tracemalloc.is_tracing():
            tracemalloc.start()
        tracemalloc.reset_peak()

    def stop(self) -> Usage:
        self.u.investigation_seconds = round(time.perf_counter() - self._t0, 3)
        self.u.cpu_seconds = round(time.process_time() - self._c0, 3)
        self.u.peak_memory_mb = round(tracemalloc.get_traced_memory()[1] / 1e6, 2)
        self.u.models_used = sorted(self._models)
        return self.u

    def tool_call(self, denied: bool = False):
        self.u.tool_calls += 1
        if denied:
            self.u.tool_calls_denied += 1

    def model_call(self, model: str, tokens_in: int = 0, tokens_out: int = 0):
        self.u.model_invocations += 1
        self.u.external_api_calls += 1
        self.u.tokens_input += tokens_in
        self.u.tokens_output += tokens_out
        self._models.add(model)
