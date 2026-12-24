"""Human-readable incident report (Level 1 + Level 2 sections)."""
from __future__ import annotations

from .schemas import ApprovalPackage, Diagnosis


def _ev_line(e) -> str:
    return f"- **{e.id}** `{e.kind}` {('@' + e.component) if e.component else ''} [{e.source_ref}] {e.text.splitlines()[0][:230]}"


def render_report(d: Diagnosis, pkg: ApprovalPackage | None = None) -> str:
    L: list[str] = []
    a = L.append
    a(f"# Incident {d.incident_id}: {d.failure_class.replace('_', ' ')}")
    a(f"\n**Verdict:** {d.verdict.upper()} | **Severity:** {d.severity.level} | **Confidence:** {d.confidence:.2f} ({d.confidence_label})\n")
    a(f"> {d.summary}\n")
    if d.executive_summary:
        a(f"**Executive summary (LLM, from validated diagnosis):** {d.executive_summary}\n")
    a("## 1-2. Incident and initial signals")
    for s in d.initial_signals:
        a(f"- `{s.id}` {s.ts} [{s.severity_hint}] **{s.title}** ({s.component or 'component unknown'}) - {s.description}")
    if d.duplicate_alerts_suppressed:
        a(f"- Duplicate alerts suppressed: {', '.join(d.duplicate_alerts_suppressed)}")
    a("\n## 3. Classification and severity")
    a(f"- Failure class: **{d.failure_class}**\n- {d.severity.justification}")
    for k, v in d.severity.factors.items():
        a(f"  - {k}: {v}")
    a("\n## 4. Affected components\n- " + (", ".join(d.affected_components) or "none"))
    a("\n## 5. Investigation activities")
    for x in d.investigation_activities:
        a(f"- {x}")
    a(f"\n## 6. Evidence ({len(d.evidence)} items; key ones shown, full list in diagnosis.json)")
    keep = [e for e in d.evidence if e.id in set(d.supporting_evidence_ids)] or d.evidence[:8]
    for e in keep[:14]:
        a(_ev_line(e))
    a("\n## 7. Timeline (UTC)")
    for t in d.timeline:
        a(f"- {t.ts} `{t.component or '-'}` {t.event} ({', '.join(t.evidence)})")
    a("\n## 8. Hypotheses evaluated")
    a("| id | class | status | score | supporting | refuting | source |\n|---|---|---|---|---|---|---|")
    for h in d.hypotheses:
        a(f"| {h.id} | {h.failure_class} | **{h.status}** | {h.score:.2f} | {', '.join(h.supporting[:6]) or '-'} | {', '.join(h.refuting[:6]) or '-'} | {h.source} |")
    a("\n## 9. Dependencies\n- Upstream: " + (", ".join(d.upstream_dependencies) or "none") + "\n- Downstream: " + (", ".join(d.downstream_dependencies) or "none"))
    a("\n## 10. Root cause and causal chain")
    a(f"- **What:** {d.what_went_wrong}\n- **Where:** {d.where_it_failed}\n- **Why:** {d.root_cause}\n- **How it propagated:** {d.how_it_propagated}")
    a(f"- Root-cause component: `{d.root_cause_component}` change: `{d.root_cause_change}`")
    for l in d.causal_chain:
        a(f"  - {l.from_component} -> {l.to_component} ({l.relation}) evidence: {', '.join(l.evidence) or '-'}")
    a(f"- Supporting evidence: {', '.join(d.supporting_evidence_ids) or 'none'}")
    a("\n## 11. Confidence")
    for n in d.confidence_rationale:
        a(f"- {n}")
    a("\n## 12. Missing evidence and limitations")
    for m in d.missing_evidence:
        a(f"- MISSING: {m}")
    for m in d.limitations:
        a(f"- {m}")
    if d.security_findings:
        a("\n## Security findings")
        for s in d.security_findings:
            a(f"- {s}")
    a(f"\n## Resource usage\n`{d.usage.model_dump_json()}`")
    if pkg:
        r = pkg.remediation
        a("\n---\n# LEVEL 2 - Human approval package")
        a(f"**Status: {pkg.status}** | **Executed: {pkg.executed}** | agent recommends: `{pkg.diagnosis_summary['agent_recommended_decision']}`")
        a(f"\n> {r.notice}\n")
        a(f"**Recommended action:** {r.action}\n\n**Justification:** {r.justification}\n")
        a("### Proposed changes (NOT APPLIED)")
        for c in r.proposed_changes:
            a(f"- `{c.kind}` **{c.target}** - {c.description}")
            if c.diff:
                a("```diff\n" + c.diff.rstrip() + "\n```")
        a("### Risks / impact\n" + "\n".join(f"- {x}" for x in r.risks) + f"\n- Impact if applied: {r.impact_if_applied}")
        a("### Validation\n" + "\n".join(f"- {x}" for x in r.validation))
        a("### Rollback\n" + "\n".join(f"- {x}" for x in r.rollback))
        a(f"\n### Reviewer decision\nAllowed: {', '.join(pkg.allowed_decisions)}. "
          f"Record with `python -m k8s_copilot review <package.json> --decision approve|reject|request_further_investigation --reviewer NAME`.")
        if pkg.decision:
            a(f"\n**Recorded decision:** {pkg.decision.decision} by {pkg.decision.reviewer} at {pkg.decision.decided_at} - {pkg.decision.note}")
    return "\n".join(L) + "\n"
