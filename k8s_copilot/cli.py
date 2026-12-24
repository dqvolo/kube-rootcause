"""Command line interface:  python -m k8s_copilot <command>"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from .agent import AgentConfig, Result, run, scan, write_outputs
from .playbooks import load_playbooks
from .remediation import record_decision
from .schemas import ApprovalPackage
from .security import redact

console = Console(highlight=False)


def show(res: Result, verbose: bool):
    d, p = res.diagnosis, res.package
    color = {"incident": "red", "false_alarm": "green", "inconclusive": "yellow"}[d.verdict]
    console.print(Panel(f"[bold]{d.incident_id}[/] verdict=[{color}]{d.verdict.upper()}[/] class=[bold]{d.failure_class}[/] "
                        f"severity=[bold]{d.severity.level}[/] confidence=[bold]{d.confidence:.2f}[/] ({d.confidence_label})\n{d.summary}",
                        title="LEVEL 1 - DIAGNOSIS"))
    console.print(f"[bold]Root cause:[/] {d.root_cause}")
    console.print(f"[bold]Root-cause component:[/] {d.root_cause_component}   [bold]change:[/] {d.root_cause_change}")
    console.print(f"[bold]Propagation:[/] {d.how_it_propagated}")
    t = Table(title="Hypotheses evaluated", show_lines=False)
    for c in ("id", "class", "status", "score", "supporting", "refuting", "source"):
        t.add_column(c)
    for h in d.hypotheses:
        st = {"supported": "[green]supported[/]", "rejected": "[red]rejected[/]"}.get(h.status, h.status)
        t.add_row(h.id, h.failure_class, st, f"{h.score:.2f}", ",".join(h.supporting[:5]), ",".join(h.refuting[:5]), h.source)
    console.print(t)
    console.print(f"[bold]Supporting evidence:[/] {', '.join(d.supporting_evidence_ids)}")
    if verbose:
        for e in d.evidence:
            if e.id in d.supporting_evidence_ids:
                console.print(f"  [cyan]{e.id}[/] {e.source_ref}: {e.text.splitlines()[0][:200]}", markup=True, highlight=False)
    for n in d.confidence_rationale:
        console.print(f"  - {n}")
    for m in d.missing_evidence[:6]:
        console.print(f"  [yellow]MISSING[/] {m}")
    for s in d.security_findings[:5]:
        console.print(f"  [magenta]SECURITY[/] {s[:230]}")
    r = p.remediation
    console.print(Panel(f"[bold]{r.action}[/]\n\n{r.justification}\n\n[bold red]{r.notice}[/]\n"
                        f"Status: [bold]{p.status}[/]  executed={p.executed}  agent recommends: {p.diagnosis_summary['agent_recommended_decision']}",
                        title="LEVEL 2 - HUMAN APPROVAL PACKAGE"))
    for c in r.proposed_changes:
        console.print(f"  [bold]{c.kind}[/] {c.target}: {c.description}")
        if c.diff and verbose:
            console.print(redact(c.diff).__getitem__(0), markup=False)
    u = d.usage
    console.print(f"[dim]usage: {u.investigation_seconds}s, {u.rounds} round(s), {u.tool_calls} tool calls ({u.tool_calls_denied} denied), "
                  f"{u.model_invocations} model calls, {u.tokens_input}+{u.tokens_output} tokens, peak mem {u.peak_memory_mb} MB[/]")
    if res.out_dir:
        console.print(f"[dim]outputs: {res.out_dir}[/]")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="k8s-copilot", description="k8s-copilot: read-only incident investigation agent")
    sub = ap.add_subparsers(dest="cmd", required=True)
    inv = sub.add_parser("investigate", help="investigate alert(s) / free text against an evidence store")
    inv.add_argument("--env", required=True, help="evidence store directory")
    inv.add_argument("--alerts", help="alerts JSON file (default: <env>/alerts.json)")
    inv.add_argument("--text", help="free-text incident description instead of an alert file")
    inv.add_argument("--guidance", default="", help="human reviewer guidance for re-investigation")
    inv.add_argument("--out", default="outputs", help="output root directory")
    inv.add_argument("--llm", default="auto", choices=["auto", "none", "gemini", "groq"])
    inv.add_argument("--playbooks", action="append", default=[], help="extra playbook directory (failure-class extension)")
    inv.add_argument("--max-rounds", type=int, default=4)
    inv.add_argument("-v", "--verbose", action="store_true")
    sc = sub.add_parser("scan", help="scheduled-monitoring scan: emit alerts for abnormal components")
    sc.add_argument("--env", required=True)
    rv = sub.add_parser("review", help="record the human decision on an approval package (never executes anything)")
    rv.add_argument("package")
    rv.add_argument("--decision", required=True, choices=["approve", "reject", "request_further_investigation"])
    rv.add_argument("--reviewer", required=True)
    rv.add_argument("--note", default="")
    sub.add_parser("playbooks", help="list loaded failure-class playbooks").add_argument("--playbooks", action="append", default=[])
    a = ap.parse_args(argv)

    if a.cmd == "playbooks":
        for pb in load_playbooks(a.playbooks).values():
            console.print(f"[bold]{pb.id}[/] -> {pb.failure_class}: {pb.title}")
        return 0
    if a.cmd == "scan":
        alerts = scan(a.env)
        console.print_json(json.dumps([x.model_dump() for x in alerts]))
        return 0
    if a.cmd == "review":
        path = Path(a.package)
        pkg = ApprovalPackage.model_validate_json(path.read_text(encoding="utf-8"))
        pkg = record_decision(pkg, a.decision, a.reviewer, a.note)
        path.write_text(pkg.model_dump_json(indent=2), encoding="utf-8")
        console.print(f"Recorded decision [bold]{pkg.decision.decision}[/] -> status {pkg.status}. "
                      f"[bold red]Nothing was executed (executed={pkg.executed}).[/]")
        if a.decision == "request_further_investigation":
            console.print("Re-run with: python -m k8s_copilot investigate --env <env> --guidance \"<your guidance>\"")
        return 0
    cfg = AgentConfig(playbook_dirs=a.playbooks, llm_mode=a.llm, max_rounds=a.max_rounds)
    results = run(a.env, alerts=a.alerts, text=a.text or "", guidance=a.guidance, cfg=cfg)
    for r in results:
        write_outputs(r, a.out)
        show(r, a.verbose)
    return 0


if __name__ == "__main__":
    sys.exit(main())
