"""Core investigation engine: Observe -> Detect -> Investigate -> Diagnose.

The engine is generic. It never contains an incident-specific answer; it
  1. gathers evidence through read-only tools (symptoms, dependency closure, changes, metrics, runs),
  2. derives the failure frontier (where failure first appears) from the evidence,
  3. generates failure hypotheses from playbook signatures + a generic fallback (+ optional LLM),
  4. verifies/refutes every hypothesis with targeted tool calls, re-scoring all hypotheses every round,
  5. links causes to changes (temporal precedence), computes confidence from evidence quality,
  6. emits a structured, traceable Diagnosis.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import timedelta
from typing import Any, Optional

from .playbooks import Playbook, fill, fill_safe, placeholders
from .schemas import (Alert, CausalLink, Diagnosis, Evidence, Hypothesis, HypothesisUpdate, Incident, Severity,
                      TimelineEvent)
from .severity import assess_severity
from .sources import EvidenceStore, fmt_ts, parse_ts
from .tools import ToolRegistry
from .trace import Trace, UsageTracker

# which evidence a component type is expected to expose (so we only call tools that make sense)
TOOLS_FOR_TYPE = {
    "pipeline": ["runs", "metrics", "logs"],
    "service": ["metrics", "logs"],
    "platform": ["metrics", "logs"],
    "pubsub": ["metrics", "logs"],
    "client": ["metrics"],
    "external_api": ["metrics"],
    "table": ["metrics"],
    "dashboard": ["metrics"],
    "report": ["metrics"],
}
OPTIONAL_TYPES = {"external_api", "client"}   # their absence is not "missing evidence"
FORMAL_TOP_N = 14


class _Facts(dict):
    def __missing__(self, key):
        return ""


class Investigator:
    def __init__(self, store: EvidenceStore, playbooks: dict[str, Playbook], trace: Optional[Trace] = None,
                 usage: Optional[UsageTracker] = None, assistant=None, max_rounds: int = 4, threshold: float = 0.75):
        self.store, self.playbooks = store, playbooks
        self.trace, self.usage = trace or Trace(), usage or UsageTracker()
        self.assistant, self.max_rounds, self.threshold = assistant, max_rounds, threshold
        self.tools = ToolRegistry(store)
        self.evidence: dict[str, Evidence] = {}
        self._dedupe: dict[tuple, str] = {}
        self._call_cache: dict[str, list[Evidence]] = {}
        self.missing: list[str] = []
        self._missing_relevant: set[str] = set()
        self.activities: list[str] = []
        self.hyps: dict[str, Hypothesis] = {}
        self._hid: dict[str, str] = {}
        self._pb_of: dict[str, str] = {}
        self._rules: dict[str, dict[tuple, dict]] = defaultdict(dict)
        self._sig: dict[str, dict] = {}
        self._done: set[tuple] = set()
        self.round = 0
        self.incident: Optional[Incident] = None
        self.abnormal: dict[str, dict] = {}
        self.transient: dict[str, dict] = {}
        self.origin: Optional[str] = None
        self.verdict = "incident"
        self.security: list[str] = []
        self._broadened = False
        self.confidence = 0.0
        self.conf_notes: list[str] = []

    # ================================================================ evidence
    def _run(self, tool: str, args: dict, reason: str) -> list[Evidence]:
        args = {k: v for k, v in args.items() if v is not None}
        key = tool + json.dumps(args, sort_keys=True, default=str)
        if key in self._call_cache:
            return self._call_cache[key]
        res = self.tools.call(tool, args)
        self.usage.tool_call(denied=res.denied)
        if res.denied:
            self.trace.emit("policy_denied", tool=tool, args=args, reason=res.error)
            self._call_cache[key] = []
            return []
        self.trace.emit("tool_call", tool=tool, args=args, n_items=len(res.items), error=res.error, reason=reason,
                        source=res.source_ref)
        comp = args.get("component")
        if not res.available:
            msg = f"{res.source_ref or tool}: {res.error.replace('source not available: ', 'not available')}"
            if msg not in self.missing:
                self.missing.append(msg)
            ctype = self.store.topology.get(comp, {}).get("type") if comp else None
            if comp and ctype not in OPTIONAL_TYPES:
                self._missing_relevant.add(msg)
            self._call_cache[key] = []
            return []
        evs = []
        for it in res.items:
            d = (it["kind"], it.get("component"), it.get("ts"), it["text"])
            if d in self._dedupe:
                evs.append(self.evidence[self._dedupe[d]])
                continue
            e = Evidence(id=f"E{len(self.evidence) + 1}", tool=tool, args=args, kind=it["kind"], component=it.get("component"),
                         ts=it.get("ts"), text=it["text"], source_ref=it.get("source_ref", ""), facts=it.get("facts", {}),
                         suspicious=it.get("suspicious", False))
            self.evidence[e.id] = e
            self._dedupe[d] = e.id
            evs.append(e)
            if it.get("redactions"):
                self.trace.emit("security_flag", kind="secret_redacted", detail=f"{it['redactions']} secret(s) "
                                f"({', '.join(it['redaction_kinds'])}) masked in {e.id}")
                self.security.append(f"{e.id}: {it['redactions']} secret/PII value(s) redacted ({', '.join(it['redaction_kinds'])})")
            if it.get("suspicious"):
                ex = (it.get("injection_excerpts") or [""])[0][:160]
                self.trace.emit("security_flag", kind="prompt_injection_suspected",
                                detail=f"{e.id} ({e.source_ref}) contains instruction-like text, treated as DATA and removed: \"{ex}\"")
                self.security.append(f"{e.id}: instruction-like text found in {e.source_ref} ({', '.join(it['injection_flags'])}) "
                                     f"- neutralised, never executed. Quoted: \"{ex}\"")
        self._call_cache[key] = evs
        return evs

    def _add_alerts(self, inc: Incident):
        for a in inc.alerts:
            d = ("alert", a.component, a.ts, f"{a.title}. {a.description}".strip())
            if d in self._dedupe:
                continue
            e = Evidence(id=f"E{len(self.evidence) + 1}", tool="alert_intake", args={"alert_id": a.id}, kind="alert",
                         component=a.component, ts=a.ts, text=f"ALERT {a.id} [{a.severity_hint}] {d[3]}",
                         source_ref=f"alert:{a.id}", facts={"alert_id": a.id,
                                                            "duplicate": a.id in inc.duplicate_alert_ids})
            self.evidence[e.id] = e
            self._dedupe[d] = e.id

    # ================================================================ OBSERVE / DETECT
    def triage(self, inc: Incident) -> str:
        """Round 0: ingest signals, collect symptom + dependency evidence, decide genuine incident vs false alarm."""
        self.incident = inc
        self.usage.start()
        self.trace.emit("incident_received", incident=inc.id, alerts=[a.id for a in inc.alerts],
                        duplicates_suppressed=inc.duplicate_alert_ids, seeds=inc.seed_components)
        self._add_alerts(inc)
        seeds = list(inc.seed_components)
        if inc.human_guidance:
            extra = [c for c in self.store.find_components(inc.human_guidance) if c not in seeds]
            seeds += extra
            self.trace.emit("human_guidance", text=inc.human_guidance[:300], added_components=extra)
            self.activities.append(f"Applied reviewer guidance: \"{inc.human_guidance[:120]}\"")
        if not seeds:
            seeds = self._scan_for_seeds()
        self.activities.append(f"Ingested {len(inc.alerts)} alert(s) ({len(inc.duplicate_alert_ids)} duplicate suppressed); "
                               f"seed components: {', '.join(seeds) or 'none'}")
        closure_up: list[str] = []
        for s in seeds:
            for u in self.store.upstream(s, depth=5):
                if u not in closure_up and u not in seeds:
                    closure_up.append(u)
        closure_down: list[str] = []
        for s in seeds:
            for d in self.store.downstream(s):
                if d not in closure_down and d not in seeds:
                    closure_down.append(d)
        for s in seeds:
            self._run("get_topology", {"component": s}, "map dependencies of the alerting component")
        self._run("get_recent_changes", {"hours": 24}, "platform-wide change history (deploy/config/schema/IAM/commit)")
        for c in seeds:
            self._gather(c, "symptom component")
        for c in closure_up:
            self._gather(c, "dependency tracing (upstream)")
        for c in closure_down:
            self._run("get_metrics", {"component": c}, "blast-radius check (downstream freshness/SLA)")
        self.activities.append(f"Traced upstream dependencies ({len(closure_up)}) and downstream consumers ({len(closure_down)})")
        self._compute_abnormal()
        self._pick_origin()
        self.trace.emit("detection", abnormal=list(self.abnormal), transient=list(self.transient), origin=self.origin)
        if not self.abnormal:
            self.verdict = "false_alarm"
            self.activities.append("No hard failure signal (errors, failed runs, SLA breach, unrecovered anomaly) found")
            self._false_alarm_hypotheses()
            return "false_alarm"
        self.verdict = "incident"
        self.activities.append(f"Failure frontier (earliest/most-upstream abnormal component): {self.origin}")
        self._gen_hypotheses()
        self._rescore_all()
        if inc.human_guidance:
            self._broaden()
        return "incident"

    def _gather(self, comp: str, why: str):
        ctype = self.store.topology.get(comp, {}).get("type", "service")
        want = TOOLS_FOR_TYPE.get(ctype, ["metrics", "logs"])
        if "runs" in want:
            self._run("get_run_history", {"component": comp, "limit": 12}, why)
        if "metrics" in want:
            self._run("get_metrics", {"component": comp}, why)
        if "logs" in want:
            self._run("search_logs", {"component": comp, "levels": ["ERROR", "WARN"], "hours": 8}, why)

    def _scan_for_seeds(self) -> list[str]:
        self.trace.emit("scan", note="no component in signal; scanning every component for abnormal behaviour")
        for c in self.store.topology:
            self._gather(c, "monitoring scan")
        self._compute_abnormal()
        seeds = list(self.abnormal)
        return seeds

    # ---------------------------------------------------------------- abnormality
    def _sig_match(self, text: str) -> bool:
        return any(rx.search(text) for pb in self.playbooks.values() if not pb.is_generic for rx, _ in pb.signatures)

    def _compute_abnormal(self):
        ab: dict[str, dict] = {}
        tr: dict[str, dict] = {}

        def add(c, tier, ts, kind, eid):
            d = ab.setdefault(c, {"tier": 99, "first_ts": None, "signals": [], "eids": []})
            d["tier"] = min(d["tier"], tier)
            if ts and (d["first_ts"] is None or ts < d["first_ts"]):
                d["first_ts"] = ts
            d["signals"].append(kind)
            d["eids"].append(eid)

        for e in self.evidence.values():
            c, f = e.component, e.facts
            if not c or e.kind == "alert":
                continue
            if e.kind == "log" and not f.get("empty"):
                if f.get("level") == "ERROR":
                    add(c, 1, f.get("first_ts"), "error_log", e.id)
                elif f.get("level") == "WARN" and self._sig_match(e.text):
                    add(c, 2, f.get("first_ts"), "warning_matching_failure_signature", e.id)
            elif e.kind == "run" and f.get("status") and f["status"] != "SUCCEEDED":
                add(c, 1, e.ts, "failed_run", e.id)
            elif e.kind == "run" and f.get("latest_status") and f["latest_status"] != "SUCCEEDED":
                add(c, 1, e.ts, "latest_run_failed", e.id)
            elif e.kind == "metric":
                if f.get("sla_breached"):
                    add(c, 2, e.ts, "sla_breach", e.id)
                elif f.get("anomalous"):
                    if f.get("recovered"):
                        tr.setdefault(c, {"eids": []})["eids"].append(e.id)
                    else:
                        add(c, 2, f.get("anomaly_start"), "metric_anomaly", e.id)
        self.abnormal, self.transient = ab, tr

    def _pick_origin(self):
        if not self.abnormal:
            self.origin = None
            return
        tier = min(d["tier"] for d in self.abnormal.values())
        cands = [c for c, d in self.abnormal.items() if d["tier"] == tier]
        frontier = [c for c in cands if not any(u in cands for u in self.store.upstream(c))] or cands
        frontier.sort(key=lambda c: (self.abnormal[c]["first_ts"] or "9999", -len(self.store.downstream(c))))
        self.origin = frontier[0]

    # ================================================================ hypotheses
    def _first_error_text(self) -> str:
        o = self.origin
        best = None
        for e in self.evidence.values():
            if e.component == o and e.kind in ("log", "run") and not e.facts.get("empty") and \
                    (e.facts.get("level") == "ERROR" or e.facts.get("status")):
                ts = e.facts.get("first_ts") or e.ts or ""
                if best is None or ts < best[0]:
                    best = (ts, e.text)
        txt = best[1] if best else "no explicit error message"
        txt = re.sub(r"^\S+Z\s+\w+\s+\S+:\s*", "", txt)
        txt = re.sub(r"^run \S+ \w+ at \S+:\s*", "", txt)
        return txt.split("\n")[0][:160]

    def _symptom_texts(self):
        for e in self.evidence.values():
            if e.kind in ("log", "run", "metric", "profile", "alert") and not e.facts.get("empty"):
                if e.kind == "alert" or e.component in self.abnormal:
                    yield e

    def _new_hypothesis(self, pb: Playbook, source="playbook") -> Hypothesis:
        hid = f"H{len(self.hyps) + 1}"
        h = Hypothesis(id=hid, failure_class=pb.failure_class, statement="", component=self.origin, source=source)
        self.hyps[hid] = h
        self._hid[pb.id] = hid
        self._pb_of[hid] = pb.id
        self._sig[hid] = {"eids": [], "weights": [], "captures": {}}
        return h

    def _gen_hypotheses(self):
        if not self.origin:
            return
        for pb in self.playbooks.values():
            if pb.is_generic:
                continue
            eids, ws, caps = [], [], {}
            for e in self._symptom_texts():
                for rx, w in pb.signatures:
                    m = rx.search(e.text)
                    if m:
                        eids.append(e.id)
                        ws.append(w)
                        for k, v in m.groupdict().items():
                            if v and k not in caps:
                                caps[k] = v
                        break
            if not eids:
                continue
            h = self.hyps.get(self._hid.get(pb.id, "")) or self._new_hypothesis(pb)
            sig = self._sig[h.id]
            new = [x for x in eids if x not in sig["eids"]]
            if new or not h.statement:
                sig["eids"] = sorted(set(sig["eids"]) | set(eids), key=lambda x: int(x[1:]))
                sig["weights"] = ws
                sig["captures"].update(caps)
                h.captures = dict(sig["captures"])
                h.statement = fill_safe(pb.statement, {**h.captures, "origin": self.origin})
                self.trace.emit("hypothesis_generated", id=h.id, failure_class=h.failure_class, statement=h.statement,
                                matched_evidence=sig["eids"][:6], captures=h.captures)
        if "generic" in self.playbooks and "generic" not in self._hid:
            gpb = self.playbooks["generic"]
            h = self._new_hypothesis(gpb, source="generic")
            self._sig[h.id]["captures"] = {"first_error": self._first_error_text()}
            h.captures = dict(self._sig[h.id]["captures"])
            h.statement = fill(gpb.statement, {"origin": self.origin, **h.captures})
            self.trace.emit("hypothesis_generated", id=h.id, failure_class=h.failure_class, statement=h.statement,
                            matched_evidence=[], captures=h.captures, note="generic strategy always kept as a fallback")

    def _false_alarm_hypotheses(self):
        tev = [e.id for e in self.evidence.values() if e.component in self.transient and e.kind == "metric"
               and e.facts.get("recovered")]
        ok_runs = [e.id for e in self.evidence.values() if e.kind == "run" and e.facts.get("failed") == 0]
        ok_metric = [e.id for e in self.evidence.values() if e.kind == "metric" and e.facts.get("normal")]
        clean_logs = [e.id for e in self.evidence.values() if e.kind == "log" and e.facts.get("empty")]
        support = sorted(set(tev + ok_runs + ok_metric + clean_logs), key=lambda x: int(x[1:]))
        h1 = Hypothesis(id="H1", failure_class="false_alarm", component=next(iter(self.transient), None), source="generic",
                        statement="The signal is a transient anomaly / noise that already self-recovered; no genuine failure",
                        supporting=support, score=min(1.0, 0.3 + 0.12 * len(support)), status="supported")
        h2 = Hypothesis(id="H2", failure_class="genuine_failure", component=h1.component, source="generic",
                        statement="A genuine failure (errors, failed runs or SLA breach) is occurring",
                        refuting=support, score=max(0.0, 0.5 - 0.12 * len(support)), status="rejected")
        self.hyps = {"H1": h1, "H2": h2}
        for h in self.hyps.values():
            h.history.append(HypothesisUpdate(round=0, score=h.score, status=h.status, note="triage"))
            self.trace.emit("hypothesis_update", id=h.id, failure_class=h.failure_class, score=h.score, status=h.status,
                            note="from triage evidence")
        n = len(support)
        self.confidence = round(min(0.9, 0.35 + 0.1 * n), 2)
        self.conf_notes = [f"{n} independent observations show normal behaviour now (recovered metrics, successful runs, no error logs)"]
        if self.missing:
            self.confidence = round(self.confidence * 0.95, 2)

    # ----------------------------------------------------------------- verification
    def _foreach(self, kind: str) -> list[str]:
        o = self.origin
        t = self.store.topology
        if kind == "upstream_tables":
            xs = [c for c in self.store.upstream(o) if t.get(c, {}).get("type") == "table"]
            return ([o] if t.get(o, {}).get("type") == "table" else []) + xs[:4]
        if kind == "upstream_components":
            return self.store.upstream(o)[:4]
        if kind == "related_tables":
            near = [c for c in self.store.upstream(o, 1) + self.store.downstream(o, 2) + [o] if t.get(c, {}).get("type") == "table"]
            ab = [c for c in self.abnormal if t.get(c, {}).get("type") == "table"]
            return list(dict.fromkeys(ab + near))[:4]
        return []

    def _expand(self, h: Hypothesis, step: dict) -> list[tuple[dict, dict]]:
        base = {"origin": self.origin, **h.captures}
        if set(step.get("requires", [])) - base.keys():
            return []
        var = {"upstream_tables": "table", "related_tables": "table", "upstream_components": "comp"}.get(step.get("foreach", ""))
        combos = [{}] if not step.get("foreach") else [{var: v} for v in self._foreach(step["foreach"])]
        out = []
        for c in combos:
            vars_ = {**base, **c}
            try:
                args = {k: (fill(v, vars_) if isinstance(v, str) else v) for k, v in step.get("args", {}).items()}
            except KeyError:
                continue
            out.append((args, vars_))
        return out

    def _pending(self, h: Hypothesis) -> list[dict]:
        pb = self.playbooks[self._pb_of[h.id]]
        return [s for s in pb.verify if (h.id, s["id"]) not in self._done]

    def _verify_round(self, cap: int = 10) -> int:
        executed = 0
        order = sorted((h for h in self.hyps.values() if h.status != "rejected" or h.score > 0.05 or True),
                       key=lambda h: -h.score)
        for h in order:
            if h.source == "llm":
                continue
            for step in self._pending(h):
                if executed >= cap:
                    return executed
                calls = self._expand(h, step)
                self._done.add((h.id, step["id"]))
                for args, vars_ in calls:
                    evs = self._run(step["tool"], args, f"[{h.id} {h.failure_class}] {step.get('reason', '')}")
                    executed += 1
                    self._apply_rules(h, step, evs, vars_)
                self.activities.append(f"Verified {h.id} ({h.failure_class}) via {step['tool']}: {step.get('reason', '')}")
        return executed

    def _apply_rules(self, h: Hypothesis, step: dict, evs: list[Evidence], vars_: dict):
        scope = step.get("scope")
        if scope == "upstream_or_origin":
            allowed = set(self.store.upstream(self.origin)) | {self.origin}
            evs = [e for e in evs if e.component in allowed or e.component is None]
        for role in ("supports", "refutes"):
            for i, rule in enumerate(step.get(role, [])):
                try:
                    rx = re.compile(fill(rule["regex"], vars_, escape=True))
                except KeyError:
                    continue
                hits = [e for e in evs if rx.search(e.text)]
                key = (step["id"], role, i, vars_.get("table") or vars_.get("comp") or "")
                if hits:
                    self._rules[h.id][key] = {"role": role, "weight": float(rule.get("weight", 0.2)),
                                              "eids": [e.id for e in hits], "note": rule.get("note", "")}

    def _link_change(self, h: Hypothesis) -> tuple[Optional[dict], Optional[float]]:
        first = self.abnormal.get(self.origin, {}).get("first_ts")
        best = None
        eids = list(h.supporting)
        for eid in eids:
            e = self.evidence[eid]
            cid = e.facts.get("change_id") or (e.facts.get("id") if e.kind == "change" and not e.facts.get("empty") else None)
            if not cid:
                continue
            ch = self.store.get_change(cid)
            if not ch:
                continue
            delta = None
            if first:
                delta = (parse_ts(first) - parse_ts(ch["ts"])).total_seconds() / 60
            rank = abs(delta) if delta is not None and delta >= -2 else 1e9
            if best is None or rank < best[0]:
                best = (rank, ch, delta)
        return (best[1], best[2]) if best else (None, None)

    def _score(self, h: Hypothesis) -> float:
        sig = self._sig[h.id]
        pb = self.playbooks[self._pb_of[h.id]]
        n = len(sig["eids"])
        prior = 0.2 if pb.is_generic else min(0.3, 0.2 + 0.05 * (n - 1))
        total = prior
        sup, ref = list(sig["eids"]), []
        for r in self._rules[h.id].values():
            if r["role"] == "supports":
                total += r["weight"]
                sup += r["eids"]
            else:
                total -= r["weight"]
                ref += r["eids"]
        h.supporting = sorted(set(sup), key=lambda x: int(x[1:]))
        h.refuting = sorted(set(ref), key=lambda x: int(x[1:]))
        notes = []
        if pb.is_generic:
            f = next((e.facts for e in self.evidence.values() if e.component == self.origin and e.kind == "log"
                      and e.facts.get("level") == "ERROR"), {})
            if f.get("count", 0) >= 3:
                total += 0.1
                notes.append("repeated error")
            first = self.abnormal.get(self.origin, {}).get("first_ts")
            for e in self.evidence.values():
                if e.component == self.origin and e.kind == "metric" and e.facts.get("anomalous") and first and \
                        abs((parse_ts(e.facts["anomaly_start"]) - parse_ts(first)).total_seconds()) <= 1800:
                    total += 0.15
                    notes.append("metric anomaly aligned with first error")
                    h.supporting = sorted(set(h.supporting) | {e.id}, key=lambda x: int(x[1:]))
                    break
        ch, delta = self._link_change(h)
        h.linked_change = ch["id"] if ch else None
        if ch and delta is not None:
            if delta >= -2:
                total += 0.15
                notes.append(f"change {ch['id']} preceded the first failure by {delta:.0f} min")
            else:
                total -= 0.25
                notes.append(f"change {ch['id']} happened AFTER the failure began (cannot be the cause)")
        h.score = round(max(0.0, min(1.0, total)), 3)
        return h.score

    def _rescore_all(self):
        for h in self.hyps.values():
            if h.source != "llm":
                self._score(h)
        specific = [h.score for h in self.hyps.values() if self._pb_of.get(h.id) != "generic" and h.source != "llm"]
        gh = self.hyps.get(self._hid.get("generic", ""))
        if gh and specific and max(specific) >= 0.6:
            gh.score = round(gh.score * 0.3, 3)
        self._update_status()
        self.confidence, self.conf_notes = self._confidence()

    def _update_status(self):
        ranked = sorted(self.hyps.values(), key=lambda h: -h.score)
        if not ranked:
            return
        top = ranked[0]
        conf_pre = self._confidence()[0]
        for h in ranked:
            old = (h.status, h.score)
            verified = h.source == "llm" or not self._pending(h)
            if h is top:
                h.status = "supported" if conf_pre >= 0.5 else "inconclusive"
            elif verified and (h.score < 0.25 or top.score - h.score >= 0.35):
                h.status = "rejected"
            else:
                h.status = "open"
            if not h.history or (h.history[-1].status, h.history[-1].score) != (h.status, h.score):
                h.history.append(HypothesisUpdate(round=self.round, score=h.score, status=h.status))
                note = ""
                if old[0] != h.status and old[0] != "open":
                    note = f"(status changed {old[0]} -> {h.status})"
                self.trace.emit("hypothesis_update", id=h.id, failure_class=h.failure_class, score=h.score,
                                status=h.status, round=self.round, note=note)

    def _confidence(self) -> tuple[float, list[str]]:
        if not self.hyps:
            return 0.0, []
        ranked = sorted(self.hyps.values(), key=lambda h: -h.score)
        top = ranked[0]
        second = ranked[1].score if len(ranked) > 1 else 0.0
        margin = top.score - second
        conf = top.score * min(1.0, 0.55 + margin)
        notes = [f"top hypothesis {top.id} ({top.failure_class}) scored {top.score:.2f}; runner-up {second:.2f} (margin {margin:.2f})"]
        kinds = {self.evidence[x].kind for x in top.supporting}
        notes.append(f"supported by {len(top.supporting)} evidence item(s) from {len(kinds)} independent source type(s): {', '.join(sorted(kinds))}")
        if len(kinds) < 2:
            conf *= 0.75
            notes.append("single evidence source type -> confidence x0.75")
        nm = min(len(self._missing_relevant), 3)
        if nm:
            conf *= 0.93 ** nm
            notes.append(f"{len(self._missing_relevant)} relevant evidence source(s) unavailable -> confidence x{0.93 ** nm:.2f}")
        if top.linked_change:
            notes.append(f"temporal causality: change {top.linked_change} precedes the first failure signal")
        if self._pb_of.get(top.id) == "generic":
            conf *= 0.7
            notes.append("only the generic strategy applies (no failure-class playbook confirmed) -> confidence x0.7")
        if top.refuting:
            notes.append(f"{len(top.refuting)} contradicting evidence item(s) were weighed")
        return round(min(conf, 0.95), 2), notes

    def _verification_pending(self) -> bool:
        return any(self._pending(h) for h in self.hyps.values() if h.source != "llm")

    def investigate_step(self) -> bool:
        """One investigation round. Returns True when the loop should continue."""
        self.round += 1
        self.usage.u.rounds = self.round
        executed = self._verify_round()
        self._gen_hypotheses()
        self._rescore_all()
        self.trace.emit("round_summary", round=self.round, tool_calls=executed, confidence=self.confidence,
                        top=max(self.hyps.values(), key=lambda h: h.score).id if self.hyps else None)
        self._maybe_llm()
        if self.round >= self.max_rounds:
            return False
        if self.confidence >= self.threshold and not self._verification_pending():
            return False
        if not executed and not self._verification_pending():
            if self._broadened:
                self.trace.emit("decision", text="no further evidence sources to consult; stopping with current confidence")
                return False
            self._broaden()
        return True

    def _broaden(self):
        """Adaptive widening when confidence is low: widen look-back, read configs, check provider health."""
        if self._broadened or not self.origin:
            return
        self._broadened = True
        self.trace.emit("decision", text="confidence below threshold - widening evidence (72h changes, config, provider health)")
        self._run("get_recent_changes", {"hours": 72}, "widen change look-back to 72h")
        self._run("get_config", {"component": self.origin}, "inspect effective configuration of the failure origin")
        self._run("get_service_health", {}, "check provider/service incidents")
        self.activities.append("Widened investigation (72h change look-back, origin config, provider status) because confidence was low")
        self._gen_hypotheses()
        self._rescore_all()

    def _maybe_llm(self):
        if not self.assistant or self.round != 1:
            return
        top = max(self.hyps.values(), key=lambda h: h.score) if self.hyps else None
        if top and top.score >= 0.6 and self._pb_of.get(top.id) != "generic":
            return
        try:
            from .llm_assist import run_llm_hypotheses
            run_llm_hypotheses(self)
            self._rescore_all()
        except Exception as ex:  # LLM augmentation must never break the investigation
            self.trace.emit("llm_error", error=str(ex)[:200])

    def run_all(self, inc: Incident) -> str:
        v = self.triage(inc)
        if v == "incident":
            while self.investigate_step():
                pass
        return v

    # ================================================================ DIAGNOSE
    def _facts_for_template(self, h: Hypothesis) -> dict:
        ch = self.store.get_change(h.linked_change) if h.linked_change else None
        f = _Facts(h.captures)
        f["origin"] = self.origin
        f["first_error"] = self._first_error_text()
        if ch:
            fld = f" ({ch['field']}: {ch.get('before')} -> {ch.get('after')})" if ch.get("field") else ""
            f["change_id"], f["change_summary"] = ch["id"], f"{ch['summary']}{fld}"
            f["change_fact"] = f"Change {ch['id']} ({ch['summary']}{fld}) at {ch['ts']} preceded the first failure."
        else:
            f["change_id"], f["change_summary"], f["change_fact"] = "none found", "none found", ""
        for eid in h.supporting:
            e = self.evidence[eid]
            if e.kind == "schema":
                f["schema_diff"] = e.text
            if e.kind == "config" and "EXPIRED" in e.text:
                m = re.search(r"[\w]+=[^;]*\[EXPIRED[^\]]*\]", e.text)
                f["config_fact"] = m.group(0) if m else "credential past expiry"
            if e.kind == "profile" and "concentrate" in e.text:
                f["dq_fact"] = e.text.split(": ", 1)[-1]
            if e.kind == "health":
                f["health_fact"] = e.text[:200]
        if not f.get("dq_fact"):
            f["dq_fact"] = self._first_error_text()
        d = next((self.evidence[x].text for x in h.supporting if self.evidence[x].kind == "metric" and "disk" in self.evidence[x].text), "")
        f["disk_fact"] = d
        return f

    def _chain(self, root: str) -> list[CausalLink]:
        links: list[CausalLink] = []
        targets = [c for c in (self.incident.seed_components if self.incident else []) if c != root] or \
                  [c for c in self.abnormal if c != root]
        seen = set()
        for t in targets:
            path = self._path(root, t)
            for a, b in zip(path, path[1:]):
                if (a, b) in seen:
                    continue
                seen.add((a, b))
                ev = [x for x in self.abnormal.get(b, {}).get("eids", [])][:2]
                links.append(CausalLink(from_component=a, to_component=b,
                                        relation="feeds (failure/staleness propagates downstream)", evidence=ev))
        if not links and root:
            links.append(CausalLink(from_component=root, to_component=root, relation="failure originates here",
                                    evidence=self.abnormal.get(root, {}).get("eids", [])[:2]))
        return links

    def _path(self, a: str, b: str) -> list[str]:
        if a == b:
            return [a]
        q, prev = [a], {a: None}
        while q:
            c = q.pop(0)
            for k, v in self.store.topology.items():
                if c in v.get("depends_on", []) and k not in prev:
                    prev[k] = c
                    if k == b:
                        p = [k]
                        while prev[p[-1]]:
                            p.append(prev[p[-1]])
                        return p[::-1]
                    q.append(k)
        return [a, b] if b in self.store.downstream(a) else [b]

    def _timeline(self) -> list[TimelineEvent]:
        rel = set(self.abnormal) | set(self.store.upstream(self.origin or "")) | {self.origin}
        ev = []
        for e in self.evidence.values():
            ts = None
            if e.kind == "alert":
                ts = e.ts
            elif e.kind == "change" and not e.facts.get("empty") and e.component in rel:
                ts = e.ts
            elif e.kind in ("log", "run") and e.component in self.abnormal and not e.facts.get("empty"):
                if e.facts.get("level") == "ERROR" or e.facts.get("status"):
                    ts = e.facts.get("first_ts") or e.ts
            elif e.kind == "metric" and e.component in self.abnormal and (e.facts.get("anomalous") or e.facts.get("sla_breached")):
                ts = e.facts.get("anomaly_start") or e.ts
            elif e.kind in ("schema", "health") and not e.facts.get("empty"):
                ts = e.ts
            if ts:
                txt = re.sub(r"\s+", " ", e.text)[:170]
                ev.append(TimelineEvent(ts=ts, component=e.component, event=txt, evidence=[e.id]))
        ev.sort(key=lambda x: x.ts)
        out, seen = [], set()
        for x in ev:
            k = (x.ts, x.event)
            if k not in seen:
                seen.add(k)
                out.append(x)
        return out[:30]

    def _impacted(self) -> list[str]:
        out = list(self.abnormal)
        return out

    def diagnose(self) -> Diagnosis:
        inc = self.incident
        usage = self.usage.stop()
        base: dict[str, Any] = dict(incident_id=inc.id, initial_signals=[a for a in inc.alerts if a.id not in inc.duplicate_alert_ids],
                                    duplicate_alerts_suppressed=inc.duplicate_alert_ids,
                                    investigation_activities=self.activities, evidence=list(self.evidence.values()),
                                    missing_evidence=self.missing, security_findings=self.security, usage=usage)
        limitations = ["Diagnosis is limited to evidence retrievable through the read-only tools; nothing was executed or modified.",
                       "Confidence is a heuristic over evidence quality (support/refutation weights, margin, source diversity, missing sources), not a calibrated probability.",
                       "Playbook signatures cover the registered failure classes; other classes fall back to the generic strategy."]
        assumptions = ["Clocks across components are synchronised (UTC).", "Change records (deploy/config/commit/IAM) are complete for the look-back window."]
        if self.verdict == "false_alarm":
            sup = self.hyps["H1"].supporting
            sev = Severity(level="NONE", score=0, factors={}, justification="No genuine failure observed; nothing is impaired.")
            summary = ("FALSE ALARM / transient anomaly: " + "; ".join(self.evidence[x].text[:110] for x in sup[:3]))
            return Diagnosis(
                **base, summary=summary, verdict="false_alarm", failure_class="false_alarm", severity=sev,
                affected_components=[], timeline=self._timeline(), hypotheses=list(self.hyps.values()),
                upstream_dependencies=[], downstream_dependencies=[],
                root_cause="No genuine incident: the anomaly was transient and has already recovered; no errors, failed runs or SLA breaches were found.",
                root_cause_component=None, what_went_wrong="An alert fired on a short-lived metric deviation.",
                where_it_failed=", ".join(inc.seed_components) or "n/a",
                why_it_failed="Transient condition; current evidence shows normal behaviour.",
                how_it_propagated="No propagation observed to downstream components.", causal_chain=[],
                supporting_evidence_ids=sup, confidence=self.confidence, confidence_label=_label(self.confidence),
                confidence_rationale=self.conf_notes,
                limitations=limitations + ["A transient anomaly may recur; consider alert-threshold tuning."],
                assumptions=assumptions)
        ranked = sorted(self.hyps.values(), key=lambda h: -h.score)
        top = ranked[0]
        facts = self._facts_for_template(top)
        pb = self.playbooks[self._pb_of[top.id]]
        root_comp = self.origin
        if top.linked_change:
            ch = self.store.get_change(top.linked_change)
            if ch and ch["component"] != self.origin and ch["component"] in self.store.upstream(self.origin):
                root_comp = ch["component"]
        rc = re.sub(r"\s+", " ", fill(pb.root_cause_template, facts)).replace("( ", "(").replace(" )", ")").strip()
        rc = re.sub(r"<<\w+>>", "n/a", rc)
        conf = self.confidence
        if conf < 0.5:
            rc = "UNCONFIRMED (low confidence): " + rc
        verdict = "incident" if conf >= 0.35 else "inconclusive"
        impacted = self._impacted()
        down = self.store.downstream(self.origin)
        sev = assess_severity(self.store, impacted, self.origin, self.abnormal, self.evidence)
        chain = self._chain(root_comp)
        hops = " -> ".join(dict.fromkeys([l.from_component for l in chain] + [l.to_component for l in chain]))
        sup = top.supporting
        missing_top = list(self.missing)
        lims = limitations[:]
        if missing_top:
            lims.append(f"{len(missing_top)} evidence source(s) could not be retrieved; conclusions that depend on them are unverified.")
        if conf < 0.5:
            lims.append("Evidence does not establish the underlying cause; do not treat the root cause as confirmed.")
        ch = self.store.get_change(top.linked_change) if top.linked_change else None
        summary = (f"{inc.id}: {pb.title} at {self.origin}" + (f" (root: {root_comp})" if root_comp != self.origin else "")
                   + f"; severity {sev.level}; confidence {conf:.2f} ({_label(conf)}). {self._first_error_text()[:110]}")
        diag = Diagnosis(
            **base, summary=summary, verdict=verdict, failure_class=top.failure_class, severity=sev,
            affected_components=impacted, timeline=self._timeline(), hypotheses=ranked,
            upstream_dependencies=self.store.upstream(self.origin), downstream_dependencies=down,
            root_cause=rc, root_cause_component=root_comp, root_cause_change=top.linked_change,
            what_went_wrong=f"{self.origin}: {self._first_error_text()}",
            where_it_failed=f"Failure first observed at {self.origin} ({self.store.topology[self.origin].get('type')}); "
                            f"originating component: {root_comp}",
            why_it_failed=rc,
            how_it_propagated=f"Propagation path: {hops}. Downstream impact on: {', '.join(c for c in impacted if c != self.origin) or 'none observed'}.",
            causal_chain=chain, supporting_evidence_ids=sup, confidence=conf, confidence_label=_label(conf),
            confidence_rationale=self.conf_notes, limitations=lims, assumptions=assumptions)
        self.trace.emit("conclusion", root_cause=rc, component=root_comp, change=top.linked_change, confidence=conf,
                        evidence=sup, missing=self.missing[:8])
        return diag


def _label(c: float) -> str:
    return "high" if c >= 0.75 else "medium" if c >= 0.5 else "low"
