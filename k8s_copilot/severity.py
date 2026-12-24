"""Incident severity & impact assessment (Q46). Transparent additive score, every factor is reported."""
from __future__ import annotations

from datetime import timezone

from .schemas import Severity
from .sources import EvidenceStore, parse_ts


def assess_severity(store: EvidenceStore, impacted: list[str], origin: str, abnormal: dict, evidence: dict) -> Severity:
    topo = store.topology
    comps = list(dict.fromkeys([origin] + impacted))
    crit_c = max(comps, key=lambda c: topo.get(c, {}).get("criticality", 1))
    crit = topo.get(crit_c, {}).get("criticality", 1)
    downstream_hit = [c for c in impacted if c != origin and c in store.downstream(origin)]
    sla = [e for e in evidence.values() if e.kind == "metric" and e.facts.get("sla_breached")]
    first = abnormal.get(origin, {}).get("first_ts")
    minutes = int((store.now - parse_ts(first)).total_seconds() / 60) if first else 0
    business = [f"{c}: {topo[c].get('business_impact')}" for c in comps if topo.get(c, {}).get("criticality", 0) >= 4
                and topo[c].get("business_impact")]
    s_crit = 2 * crit
    s_down = min(len(downstream_hit), 5)
    s_sla = 3 if sla else 0
    s_dur = 2 if minutes > 120 else 1 if minutes > 30 else 0
    score = s_crit + s_down + s_sla + s_dur
    level = "P1" if score >= 16 else "P2" if score >= 11 else "P3" if score >= 7 else "P4"
    factors = {
        "max_component_criticality": f"{crit}/5 ({crit_c}) -> +{s_crit}",
        "affected_downstream_dependencies": f"{len(downstream_hit)} ({', '.join(downstream_hit) or 'none'}) -> +{s_down}",
        "sla_violations": f"{len(sla)} ({', '.join(sorted({e.component for e in sla}))}) -> +{s_sla}" if sla else "0 -> +0",
        "disruption_duration_minutes": f"{minutes} -> +{s_dur}",
        "business_impact": business[:3] or ["not specified"],
    }
    just = (f"{level} (score {score}/20): highest criticality {crit}/5 at {crit_c}; {len(downstream_hit)} downstream dependenc"
            f"{'y' if len(downstream_hit) == 1 else 'ies'} impacted; "
            f"{'SLA breached on ' + ', '.join(sorted({e.component for e in sla})) if sla else 'no SLA breach observed'}; "
            f"disruption ongoing for ~{minutes} min.")
    return Severity(level=level, score=score, factors=factors, justification=just)
