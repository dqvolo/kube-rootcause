r"""LangGraph orchestration of the agent and output writing.

Graph:  triage --(false alarm)--------------------------> diagnose
          \--(incident)--> investigate <-loop-> investigate --> diagnose
        diagnose -> recommend -> approval_package -> END   (the graph TERMINATES at the human approval gate)
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, TypedDict

from langgraph.graph import END, START, StateGraph

from .correlator import alert_from_text, correlate, load_alerts
from .investigator import Investigator
from .llm_assist import get_assistant
from .playbooks import load_playbooks
from .remediation import build_package, build_remediation
from .report import render_report
from .schemas import ApprovalPackage, Diagnosis, Incident, Remediation
from .security import redact
from .sources import EvidenceStore
from .trace import Trace, UsageTracker


class _S(TypedDict, total=False):
    inv: Any
    incident: Incident
    verdict: str
    more: bool
    diagnosis: Diagnosis
    remediation: Remediation
    package: ApprovalPackage


@dataclass
class AgentConfig:
    playbook_dirs: list[str] = field(default_factory=list)
    max_rounds: int = 4
    threshold: float = 0.75
    llm_mode: str = "auto"            # auto | gemini | groq | none
    llm: Any = None                    # inject a LangChain chat model (tests)


@dataclass
class Result:
    incident: Incident
    diagnosis: Diagnosis
    package: ApprovalPackage
    trace: Trace
    out_dir: Optional[Path] = None


def _build_graph():
    def triage(s: _S) -> _S:
        v = s["inv"].triage(s["incident"])
        return {"verdict": v}

    def investigate(s: _S) -> _S:
        return {"more": s["inv"].investigate_step()}

    def diagnose(s: _S) -> _S:
        inv: Investigator = s["inv"]
        diag = inv.diagnose()
        if inv.assistant and diag.verdict != "false_alarm":
            try:
                diag.executive_summary = inv.assistant.summarize(json.loads(diag.model_dump_json()))
            except Exception as ex:
                inv.trace.emit("llm_error", error=str(ex)[:160])
        diag.usage = inv.usage.stop()
        return {"diagnosis": diag}

    def recommend(s: _S) -> _S:
        inv: Investigator = s["inv"]
        d = s["diagnosis"]
        top_pb = inv._pb_of.get(d.hypotheses[0].id, "generic") if d.hypotheses and d.verdict != "false_alarm" else "generic"
        rem = build_remediation(inv.store, d, inv.playbooks, top_pb)
        inv.trace.emit("recommendation", strategy=rem.strategy, action=rem.action[:200], executed=False)
        return {"remediation": rem}

    def package(s: _S) -> _S:
        pkg = build_package(s["diagnosis"], s["remediation"])
        s["inv"].trace.emit("approval_gate", package=pkg.package_id, status=pkg.status, executed=pkg.executed,
                            note="workflow terminates here; awaiting human decision")
        return {"package": pkg}

    g = StateGraph(_S)
    for n, f in [("triage", triage), ("investigate", investigate), ("diagnose", diagnose),
                 ("recommend", recommend), ("approval_package", package)]:
        g.add_node(n, f)
    g.add_edge(START, "triage")
    g.add_conditional_edges("triage", lambda s: "diagnose" if s["verdict"] == "false_alarm" else "investigate")
    g.add_conditional_edges("investigate", lambda s: "investigate" if s["more"] else "diagnose")
    g.add_edge("diagnose", "recommend")
    g.add_edge("recommend", "approval_package")
    g.add_edge("approval_package", END)
    return g.compile()


_GRAPH = None


def investigate_incident(store: EvidenceStore, incident: Incident, cfg: AgentConfig) -> Result:
    global _GRAPH
    _GRAPH = _GRAPH or _build_graph()
    trace, usage = Trace(), UsageTracker()
    assistant = get_assistant(cfg.llm_mode, usage, trace, cfg.llm)
    inv = Investigator(store, load_playbooks(cfg.playbook_dirs), trace, usage, assistant, cfg.max_rounds, cfg.threshold)
    final = _GRAPH.invoke({"inv": inv, "incident": incident}, {"recursion_limit": 60})
    return Result(incident, final["diagnosis"], final["package"], trace)


def run(env_dir: str, alerts: Any = None, text: str = "", guidance: str = "", cfg: Optional[AgentConfig] = None) -> list[Result]:
    """Entry point: signal(s) -> correlated incidents -> one investigation per incident."""
    cfg = cfg or AgentConfig()
    store = EvidenceStore(env_dir)
    if text:
        alert_list = [alert_from_text(text, store)]
    else:
        src = alerts if alerts is not None else Path(env_dir) / "alerts.json"
        alert_list = load_alerts(src, store)
    incidents = correlate(alert_list, store)
    for inc in incidents:
        inc.human_guidance = guidance
    return [investigate_incident(store, inc, cfg) for inc in incidents]


def scan(env_dir: str, cfg: Optional[AgentConfig] = None) -> list:
    """Scheduled-monitoring mode: scan every component, emit alerts for hard failure signals."""
    from .schemas import Alert
    cfg = cfg or AgentConfig()
    store = EvidenceStore(env_dir)
    inv = Investigator(store, load_playbooks(cfg.playbook_dirs))
    inv._run("get_recent_changes", {"hours": 24}, "monitoring scan")
    inv._scan_for_seeds()
    out = []
    for i, (c, d) in enumerate(sorted(inv.abnormal.items(), key=lambda kv: kv[1]["first_ts"] or ""), 1):
        out.append(Alert(id=f"SCAN-{i}", ts=d["first_ts"] or store.now.strftime("%Y-%m-%dT%H:%M:%SZ"), component=c,
                         title=f"Monitoring scan: {c} abnormal ({', '.join(sorted(set(d['signals'])))})",
                         description="; ".join(inv.evidence[x].text[:140] for x in d["eids"][:2]), source="scan",
                         severity_hint="warning"))
    return out


def write_outputs(res: Result, out_root: str | Path) -> Path:
    d = Path(out_root) / res.incident.id
    d.mkdir(parents=True, exist_ok=True)
    safe = lambda s: redact(s)[0]    # defence in depth: nothing unredacted ever reaches disk
    (d / "diagnosis.json").write_text(safe(res.diagnosis.model_dump_json(indent=2)), encoding="utf-8")
    (d / "approval_package.json").write_text(safe(res.package.model_dump_json(indent=2)), encoding="utf-8")
    (d / "report.md").write_text(safe(render_report(res.diagnosis, res.package)), encoding="utf-8")
    (d / "trace.md").write_text(safe(res.trace.to_markdown()), encoding="utf-8")
    res.trace.write_jsonl(d / "trace.jsonl")
    (d / "trace.jsonl").write_text(safe((d / "trace.jsonl").read_text(encoding="utf-8")), encoding="utf-8")
    (d / "usage.json").write_text(res.diagnosis.usage.model_dump_json(indent=2), encoding="utf-8")
    res.out_dir = d
    return d
