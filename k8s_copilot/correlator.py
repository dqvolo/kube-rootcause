"""Alert intake and correlation (Q17, Q23, Q24).

* duplicates      : same component + same normalised title -> suppressed, referenced from the incident
* symptoms        : alerts on components that are ancestors/descendants of each other within a time window
                    are grouped into ONE incident (they may share a root cause)
* independent     : alerts on unrelated components become SEPARATE incidents
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from .schemas import Alert, Incident
from .sources import EvidenceStore, fmt_ts, parse_ts


def _norm_title(t: str) -> str:
    return re.sub(r"\d+", "#", re.sub(r"[^a-z0-9 ]", "", t.lower())).strip()


def load_alerts(source: str | Path | list | dict, store: EvidenceStore) -> list[Alert]:
    """Accepts: path to JSON (list / {"alerts": [...]} / Alertmanager-style), python list, or free text."""
    data: Any = source
    if isinstance(source, (str, Path)) and Path(str(source)).exists():
        data = json.loads(Path(source).read_text(encoding="utf-8"))
    elif isinstance(source, str):
        return [alert_from_text(source, store)]
    if isinstance(data, dict):
        data = data.get("alerts", [data])
    alerts = []
    for i, a in enumerate(data, 1):
        if isinstance(a, Alert):
            alerts.append(a)
            continue
        labels = a.get("labels", {})
        ann = a.get("annotations", {})
        alerts.append(Alert(
            id=a.get("id") or a.get("fingerprint") or f"A{i}",
            ts=a.get("ts") or a.get("startsAt") or fmt_ts(store.now),
            title=a.get("title") or labels.get("alertname") or ann.get("summary") or "alert",
            description=a.get("description") or ann.get("description") or "",
            component=a.get("component") or labels.get("component") or labels.get("service"),
            severity_hint=a.get("severity_hint") or labels.get("severity", "warning"),
            source=a.get("source", "monitoring"), labels=labels))
    for a in alerts:
        if not a.component:
            hits = store.find_components(f"{a.title} {a.description}")
            a.component = hits[0] if hits else None
    return alerts


def alert_from_text(text: str, store: EvidenceStore) -> Alert:
    hits = store.find_components(text)
    return Alert(id="TXT-1", ts=fmt_ts(store.now), title=text.strip()[:120], description=text.strip(),
                 component=hits[0] if hits else None, source="free-text")


def _related(store: EvidenceStore, a: str | None, b: str | None) -> bool:
    if a is None or b is None:
        return False
    return a == b or b in store.upstream(a) or a in store.upstream(b)


def correlate(alerts: list[Alert], store: EvidenceStore, window_minutes: int = 240) -> list[Incident]:
    alerts = sorted(alerts, key=lambda a: a.ts)
    canonical: list[Alert] = []
    dup_of: dict[str, str] = {}
    for a in alerts:
        key = (a.component, _norm_title(a.title))
        match = next((c for c in canonical if (c.component, _norm_title(c.title)) == key
                      and abs((parse_ts(a.ts) - parse_ts(c.ts)).total_seconds()) <= 3600), None)
        if match:
            dup_of[a.id] = match.id
        else:
            canonical.append(a)
    parent = list(range(len(canonical)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, a in enumerate(canonical):
        for j in range(i + 1, len(canonical)):
            b = canonical[j]
            close = abs((parse_ts(a.ts) - parse_ts(b.ts)).total_seconds()) <= window_minutes * 60
            if close and _related(store, a.component, b.component):
                parent[find(j)] = find(i)
    groups: dict[int, list[Alert]] = {}
    for i, a in enumerate(canonical):
        groups.setdefault(find(i), []).append(a)
    incidents = []
    for g in groups.values():
        ids = {a.id for a in g}
        dups = [d for d, c in dup_of.items() if c in ids]
        members = g + [a for a in alerts if a.id in dups]
        seeds = []
        for a in g:
            if a.component and a.component not in seeds:
                seeds.append(a.component)
        iid = "INC-" + hashlib.sha1("|".join(sorted(ids)).encode()).hexdigest()[:6].upper()
        incidents.append(Incident(id=iid, alerts=sorted(members, key=lambda a: a.ts), duplicate_alert_ids=sorted(dups),
                                  seed_components=seeds))
    return sorted(incidents, key=lambda i: i.alerts[0].ts)
