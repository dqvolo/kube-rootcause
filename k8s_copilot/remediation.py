"""Level 2: remediation recommendation and human-approval package.

Everything produced here is a PROPOSAL. Diffs are generated in memory (difflib) from read-only
reads of the store; nothing is written to the platform and nothing is executed.
"""
from __future__ import annotations

import difflib
import json
import re
from datetime import datetime, timezone
from typing import Optional

from .playbooks import Playbook
from .schemas import ApprovalPackage, Diagnosis, ProposedChange, Remediation
from .sources import EvidenceStore


def _udiff(path: str, old: str, new: str) -> str:
    return "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), f"a/{path}", f"b/{path}", n=2))


def _invert_hunk(diff: str, files: list[str]) -> str:
    out = []
    for line in diff.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            out.append("-" + line[1:])
        elif line.startswith("-") and not line.startswith("---"):
            out.append("+" + line[1:])
        else:
            out.append(line)
    target = files[0] if files else "file"
    return f"--- a/{target}\n+++ b/{target}\n" + "\n".join(out) + "\n"


def _revert(store: EvidenceStore, diag: Diagnosis, ch: dict) -> list[ProposedChange]:
    comp = ch["component"]
    if ch.get("field"):
        cfg = store.get_config(comp)
        before_txt = json.dumps(cfg, indent=2) + "\n"
        fixed = dict(cfg)
        fixed[ch["field"]] = ch.get("before")
        return [ProposedChange(
            kind="config_change", target=f"configs/{comp}.json",
            description=f"Restore {ch['field']} from '{ch.get('after')}' back to '{ch.get('before')}' (reverts change {ch['id']}: {ch['summary']})",
            diff=_udiff(f"configs/{comp}.json", before_txt, json.dumps(fixed, indent=2) + "\n"))]
    if ch.get("diff"):
        files = ch.get("files") or ["unknown"]
        return [ProposedChange(
            kind="code_patch", target=", ".join(files),
            description=f"Revert commit {ch['id']} ({ch['summary']}). Equivalent: `git revert {ch['id']}` (to be run by a human, not by k8s-copilot)",
            diff=_invert_hunk(ch["diff"], files))]
    return [ProposedChange(kind="process", target=comp, description=f"Roll back change {ch['id']}: {ch['summary']}")]


def _schema_adapt(store: EvidenceStore, diag: Diagnosis, h) -> list[ProposedChange]:
    col = h.captures.get("col", "")
    sch = next((e for e in diag.evidence if e.id in h.supporting and e.kind == "schema" and e.facts.get("removed")), None)
    new = None
    if sch:
        rt = sch.facts.get("removed_types", {}).get(col)
        cands = [c for c, t in sch.facts.get("added_types", {}).items() if t == rt] or sch.facts.get("added", [])
        new = cands[0] if len(cands) == 1 else None
    changes: list[ProposedChange] = []
    files = sorted({g["path"] for g in store.grep_source(rf"\b{re.escape(col)}\b", 40)}) if col else []
    for path in files:
        old = store.read_source(path)
        if new:
            changes.append(ProposedChange(kind="code_patch", target=path,
                                          description=f"Replace column `{col}` with `{new}` (same type {sch.facts['removed_types'].get(col)}) to match the new upstream contract",
                                          diff=_udiff(path, old, re.sub(rf"\b{re.escape(col)}\b", new, old))))
        else:
            changes.append(ProposedChange(kind="process", target=path,
                                          description=f"`{col}` is referenced here but no unambiguous replacement column exists "
                                                      f"(candidates: {sch.facts.get('added') if sch else 'unknown'}); a human must choose the mapping"))
    changes.append(ProposedChange(kind="process", target="data contract",
                                  description="Ask the owning team of the producer to publish versioned schema changes (deprecation window) so consumers can migrate"))
    return changes


def _rotate(store: EvidenceStore, diag: Diagnosis) -> list[ProposedChange]:
    comp = diag.root_cause_component
    ch = []
    try:
        cfg = store.get_config(comp)
        ref = cfg.get("secret_ref", "<secret>")
        if "secret_version" in cfg:
            before = json.dumps(cfg, indent=2) + "\n"
            new = dict(cfg)
            new["secret_version"] = "<NEW_VERSION_AFTER_ROTATION>"
            ch.append(ProposedChange(kind="config_change", target=f"configs/{comp}.json",
                                     description=f"Point {comp} at the newly rotated secret version of `{ref}` (illustrative placeholder; value is created by the secrets team)",
                                     diff=_udiff(f"configs/{comp}.json", before, json.dumps(new, indent=2) + "\n")))
    except Exception:
        ref = "<secret>"
    ch.append(ProposedChange(kind="infrastructure", target=str(ref),
                             description=f"Rotate/renew secret `{ref}` in the secret manager (human action), then re-enable automatic rotation and expiry alerting 14 days ahead"))
    return ch


def _dq(store: EvidenceStore, diag: Diagnosis, h) -> list[ProposedChange]:
    prof = next((e for e in diag.evidence if e.id in h.supporting and e.kind == "profile" and e.facts.get("column")), None)
    out = []
    if prof:
        col, table = prof.facts["column"], prof.component
        dim = (prof.facts.get("concentrations") or [{}])[0]
        sql = (f"-- proposed data-quality check (NOT applied)\nSELECT COUNT(*) AS violations\nFROM {table}\n"
               f"WHERE {col} IS NULL;\n-- fail the load if violations / total_rows > 0.01\n")
        path = f"checks/{table.replace('.', '_')}_{col}_not_null.sql"
        out.append(ProposedChange(kind="code_patch", target=path, description=f"Add a not-null contract check on {table}.{col} and quarantine failing rows",
                                  diff=_udiff(path, "", sql)))
        if dim:
            out.append(ProposedChange(kind="process", target=dim.get("dimension", "source"),
                                      description=f"Source segment {dim.get('dimension')}={dim.get('value')} produces {dim.get('null_ratio', 0):.0%} null `{col}`: ask the producer team to fix or roll back that release"))
    if h.linked_change:
        ch = store.get_change(h.linked_change)
        if ch:
            out.append(ProposedChange(kind="process", target=ch["component"], description=f"Roll back or hot-fix {ch['id']} ({ch['summary']}) at the producer"))
    return out


def build_remediation(store: EvidenceStore, diag: Diagnosis, playbooks: dict[str, Playbook], pb_of_top: str) -> Remediation:
    pb = playbooks.get(pb_of_top) or playbooks["generic"]
    rem = pb.remediation
    top = diag.hypotheses[0] if diag.hypotheses else None
    risks, validation, rollback = list(rem["risks"]), list(rem["validation"]), list(rem["rollback"])
    ids = ", ".join(diag.supporting_evidence_ids[:8])

    if diag.verdict == "false_alarm":
        return Remediation(
            action="No remediation required. Keep the alert open for one observation window, then close it; consider raising the alert threshold or requiring a longer sustained duration.",
            strategy="observe", target_components=diag.initial_signals and [a.component for a in diag.initial_signals if a.component] or [],
            justification=f"Evidence {ids} shows the metric recovered, runs succeed, no errors and SLAs met.",
            proposed_changes=[ProposedChange(kind="none", target="-", description="No change proposed")],
            risks=["The anomaly may recur; monitoring remains in place"], impact_if_applied="None.",
            validation=["Confirm the alert does not re-fire in the next 2 observation windows"], rollback=["Not applicable"])

    if diag.confidence < 0.5 or top is None:
        return Remediation(
            action="Do NOT apply any change yet. Collect the missing evidence listed below and re-run the investigation (request further investigation).",
            strategy="request_more_evidence", target_components=[c for c in [diag.root_cause_component] if c],
            justification=f"Confidence is only {diag.confidence:.2f} ({diag.confidence_label}); the available evidence ({ids or 'none'}) does not establish the cause. "
                          "Acting on an unconfirmed diagnosis could worsen the incident.",
            proposed_changes=[ProposedChange(kind="process", target=m, description=f"Obtain: {m}") for m in diag.missing_evidence[:6]]
                             or [ProposedChange(kind="process", target="owning team", description="Escalate to the component owner with this evidence bundle")],
            risks=["Delay in remediation while evidence is gathered", "Pipelines remain failing / stale in the meantime"],
            impact_if_applied="No system change.", validation=["Re-run investigation with the new evidence and compare confidence"],
            rollback=["Not applicable"])

    strat = rem.get("strategy")
    ch = store.get_change(top.linked_change) if top.linked_change else None
    changes: list[ProposedChange] = []
    if strat == "schema_adapt":
        changes = _schema_adapt(store, diag, top)
    elif strat == "revert_change" and ch:
        changes = _revert(store, diag, ch)
    elif strat == "rotate_credential":
        changes = _rotate(store, diag)
    elif strat == "data_quality_guard":
        changes = _dq(store, diag, top)
    elif strat == "provider_wait":
        changes = [ProposedChange(kind="process", target=diag.root_cause_component or "provider",
                                  description="No platform change. Track the provider incident, pause non-critical backfills, re-run failed jobs after recovery")]
    else:
        changes = [ProposedChange(kind="process", target=diag.root_cause_component or "owner",
                                  description=rem["action"] + (" (no linked change was found to revert)" if strat == "revert_change" else ""))]
    if not changes:
        changes = [ProposedChange(kind="process", target="owner", description=rem["action"])]
    if strat == "revert_change" and ch:
        risks.append(f"Reverting {ch['id']} also reverts its stated intent: {ch['summary']}")
    return Remediation(
        action=rem["action"], strategy=strat or "manual", target_components=[c for c in [diag.root_cause_component, diag.affected_components[0] if diag.affected_components else None] if c],
        justification=f"{diag.root_cause} Supported by evidence {ids}. This is the smallest change that removes the cause rather than the symptom.",
        proposed_changes=changes, risks=risks, impact_if_applied=rem["impact"], validation=validation, rollback=rollback)


def build_package(diag: Diagnosis, rem: Remediation) -> ApprovalPackage:
    rec = "request_further_investigation" if rem.strategy == "request_more_evidence" else "approve"
    if diag.verdict == "false_alarm":
        rec = "approve"
    return ApprovalPackage(
        package_id=f"PKG-{diag.incident_id}", incident_id=diag.incident_id,
        diagnosis_summary={
            "summary": diag.summary, "verdict": diag.verdict, "failure_class": diag.failure_class,
            "severity": diag.severity.level, "severity_justification": diag.severity.justification,
            "root_cause": diag.root_cause, "root_cause_component": diag.root_cause_component,
            "root_cause_change": diag.root_cause_change, "confidence": diag.confidence,
            "confidence_label": diag.confidence_label, "affected_components": diag.affected_components,
            "supporting_evidence_ids": diag.supporting_evidence_ids, "missing_evidence": diag.missing_evidence,
            "agent_recommended_decision": rec},
        remediation=rem)


def record_decision(pkg: ApprovalPackage, decision: str, reviewer: str, note: str = "") -> ApprovalPackage:
    from .schemas import ApprovalDecision
    status = {"approve": "APPROVED", "reject": "REJECTED", "request_further_investigation": "FURTHER_INVESTIGATION_REQUESTED"}[decision]
    pkg.decision = ApprovalDecision(decision=decision, reviewer=reviewer, note=note,
                                    decided_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    pkg.status = status
    # NOTE: deliberately no execution path exists. Approval only records the human decision.
    return pkg
