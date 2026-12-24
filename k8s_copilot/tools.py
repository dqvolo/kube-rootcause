"""Read-only tool registry. The ONLY way the agent (rule engine or LLM) touches the platform.

Guards (Q50-Q53, Q57):
  * allow-list: unknown tool names are denied and traced
  * argument validation (types, bounds, known components)
  * read-only SQL validation + SQLite opened mode=ro
  * path confinement inside the evidence store
  * every returned text is redacted and scanned for prompt injection before use
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Callable, Optional

from .security import sanitize
from .sources import EvidenceStore, SourceUnavailable, fmt_ts, parse_ts


@dataclass
class ToolResult:
    tool: str
    args: dict
    available: bool = True
    error: str = ""
    denied: bool = False
    items: list[dict] = field(default_factory=list)
    source_ref: str = ""


@dataclass
class ToolSpec:
    name: str
    description: str
    params: dict[str, str]
    fn: Callable[..., list[dict]]
    source_ref: Callable[[dict], str]


def _norm(msg: str) -> str:
    m = re.sub(r"\b[0-9a-f]{8,}\b", "#", msg)
    m = re.sub(r"\d+", "#", m)
    return m[:200]


def _clean(v):
    from .security import redact
    if isinstance(v, str):
        return redact(v)[0]
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_clean(x) for x in v]
    return v


def _item(kind, component, ts, text, facts=None, ref=""):
    s = sanitize(text)
    return {"kind": kind, "component": component, "ts": ts, "text": s.text, "facts": _clean(facts or {}),
            "source_ref": ref, "suspicious": s.suspicious, "injection_flags": s.injection_flags,
            "redactions": s.redactions, "redaction_kinds": sorted(s.redaction_kinds),
            "injection_excerpts": s.injection_excerpts}


class ToolRegistry:
    def __init__(self, store: EvidenceStore):
        self.store = store
        self.tools: dict[str, ToolSpec] = {}
        self._register()

    # ------------------------------------------------------------ public API
    def describe(self) -> str:
        return "\n".join(f"- {t.name}({', '.join(f'{k}: {v}' for k, v in t.params.items())}): {t.description}"
                         for t in self.tools.values())

    def call(self, name: str, args: dict) -> ToolResult:
        spec = self.tools.get(name)
        if spec is None:
            return ToolResult(name, args, available=False, denied=True,
                              error=f"tool '{name}' is not in the read-only allow-list")
        try:
            args = self._validate(spec, dict(args))
            ref = spec.source_ref(args)
            items = spec.fn(**args)
            return ToolResult(name, args, items=items, source_ref=ref)
        except PermissionError as e:
            return ToolResult(name, args, available=False, denied=True, error=f"policy: {e}")
        except SourceUnavailable as e:
            return ToolResult(name, args, available=False, error=f"source not available: {e}", source_ref=str(e))
        except (KeyError, ValueError, FileNotFoundError, sqlite3_error()) as e:
            return ToolResult(name, args, available=False, error=f"{type(e).__name__}: {e}")

    # ------------------------------------------------------------ validation
    def _validate(self, spec: ToolSpec, args: dict) -> dict:
        allowed = set(spec.params)
        extra = set(args) - allowed
        if extra:
            raise PermissionError(f"unexpected argument(s) {sorted(extra)}")
        for k in ("component", "service"):
            if args.get(k) is not None and not isinstance(args[k], str):
                raise PermissionError(f"{k} must be a string")
        if "hours" in args:
            args["hours"] = float(args["hours"])
            if not 0 < args["hours"] <= 24 * 60:
                raise PermissionError("hours out of range")
        if "limit" in args:
            args["limit"] = max(1, min(int(args["limit"]), 200))
        if "levels" in args and args["levels"] is not None:
            if isinstance(args["levels"], str):
                args["levels"] = [args["levels"]]
            args["levels"] = [str(l).upper() for l in args["levels"]]
        if args.get("component") and args["component"] not in self.store.topology \
                and spec.name not in ("get_service_health",):
            raise SourceUnavailable(f"unknown component '{args['component']}'")
        return args

    # ----------------------------------------------------------------- tools
    def _register(self):
        s = self.store

        def reg(name, desc, params, fn, ref):
            self.tools[name] = ToolSpec(name, desc, params, fn, ref)

        reg("get_topology", "Upstream/downstream dependencies, criticality, SLA and owner of a component.",
            {"component": "str"}, self._topology, lambda a: "topology.json")
        reg("search_logs", "Error/warning log lines of a component (deduplicated), optional regex.",
            {"component": "str", "levels": "list[str]=ERROR,WARN", "pattern": "regex?", "hours": "float=8"},
            self._logs, lambda a: f"logs/{a['component']}.log")
        reg("get_metrics", "Metric time series analysis (robust anomaly detection, SLA/freshness check).",
            {"component": "str", "metric": "str?"}, self._metrics, lambda a: f"metrics/{a['component']}.json")
        reg("get_run_history", "Recent execution history of a pipeline/job (status, errors).",
            {"component": "str", "limit": "int=12"}, self._runs, lambda a: f"runs/{a['component']}.json")
        reg("get_recent_changes", "Deploys, config, schema, IAM and commit changes (optionally for one component).",
            {"component": "str?", "hours": "float=24"}, self._changes, lambda a: "changes.json")
        reg("get_config", "Current configuration of a component (secrets are redacted; expiry fields evaluated).",
            {"component": "str"}, self._config, lambda a: f"configs/{a['component']}.json")
        reg("get_schema", "Schema registry history of a table; reports columns removed/added by the latest change.",
            {"component": "str"}, self._schema, lambda a: f"schemas/{a['component']}.json")
        reg("find_in_source", "Search the source repository (regex).",
            {"pattern": "regex", "limit": "int=15"}, self._grep, lambda a: "repo/")
        reg("read_source", "Read a source file from the repository (read-only).",
            {"path": "str"}, self._read, lambda a: f"repo/{a['path']}")
        reg("get_service_health", "Cloud provider / managed service status incidents.",
            {"service": "str?"}, self._health, lambda a: "service_health.json")
        reg("profile_table", "Data-quality profile of a warehouse table: null ratios and where nulls concentrate.",
            {"component": "str"}, self._profile, lambda a: "warehouse.db")
        reg("query_warehouse", "Run a single read-only SELECT against the warehouse.",
            {"sql": "str", "limit": "int=50"}, self._sql, lambda a: "warehouse.db")

    # --- implementations: each returns list[item] -------------------------
    def _topology(self, component):
        t = self.store.topology[component]
        up, down = self.store.upstream(component), self.store.downstream(component)
        txt = (f"{component} ({t.get('type')}, criticality {t.get('criticality')}/5, SLA {t.get('sla_minutes')} min, "
               f"owner {t.get('owner')}). Upstream: {', '.join(up) or 'none'}. Downstream: {', '.join(down) or 'none'}. "
               f"Business role: {t.get('business_impact', 'n/a')}")
        return [_item("topology", component, None, txt, {"upstream": up, "downstream": down}, "topology.json")]

    def _logs(self, component, levels=None, pattern=None, hours=8.0):
        levels = levels or ["ERROR", "WARN"]
        since = self.store.now - timedelta(hours=hours)
        rows = self.store.get_logs(component, levels=levels, pattern=pattern, since=since, until=self.store.now)
        ref = f"logs/{component}.log"
        if not rows:
            return [_item("log", component, None,
                          f"No {'/'.join(levels)} log lines for {component} in the last {hours:g}h"
                          + (f" matching /{pattern}/" if pattern else ""), {"empty": True}, ref)]
        groups: dict[str, list[dict]] = {}
        for r in rows:
            groups.setdefault(r["level"] + _norm(r["msg"]), []).append(r)
        items = []
        ordered = sorted(groups.values(), key=lambda g: g[0]["ts"])
        for g in ordered[:14]:
            first, last = g[0], g[-1]
            suffix = f" (x{len(g)}, first {first['ts']}, last {last['ts']})" if len(g) > 1 else ""
            items.append(_item("log", component, first["ts"],
                               f"{first['ts']} {first['level']} {component}: {first['msg']}{suffix}",
                               {"count": len(g), "first_ts": first["ts"], "last_ts": last["ts"], "level": first["level"],
                                "line": first["line"]}, f"{ref}:{first['line']}"))
        return items

    def _metrics(self, component, metric=None):
        mets = self.store.list_metrics(component)
        sla = self.store.topology[component].get("sla_minutes")
        items, normal = [], []
        for name, m in mets.items():
            if metric and name != metric:
                continue
            a = self.store.analyze_metric(m["points"])
            unit = m.get("unit", "")
            ref = f"metrics/{component}.json#{name}"
            if a["anomalous"]:
                state = "recovered by now" if a["recovered"] else "STILL ABNORMAL at latest sample"
                items.append(_item("metric", component, a["anomaly_start"],
                                   f"metric {name} on {component}: baseline {a['baseline']}{unit}, peak {a['peak']}{unit}, "
                                   f"latest {a['last']}{unit}; anomalous ({a['direction']}) from {a['anomaly_start']}; {state}",
                                   {"metric": name, **a}, ref))
            else:
                normal.append(name)
            if name.startswith("freshness") and sla and a["last"] > sla:
                items.append(_item("metric", component, m["points"][-1][0],
                                   f"SLA VIOLATION: {name} on {component} is {a['last']:g} min, SLA is {sla} min",
                                   {"metric": name, "sla_breached": True, "last": a["last"], "sla": sla}, ref))
        if normal and not metric:
            items.append(_item("metric", component, None,
                               f"no anomalies in metrics of {component}: {', '.join(normal)}", {"normal": normal},
                               f"metrics/{component}.json"))
        return items

    def _runs(self, component, limit=12):
        runs = self.store.get_runs(component, limit)
        ref = f"runs/{component}.json"
        failed = [r for r in runs if r["status"] != "SUCCEEDED"]
        ok = [r for r in runs if r["status"] == "SUCCEEDED"]
        items = []
        for r in failed[-4:]:
            items.append(_item("run", component, r["start"],
                               f"run {r['run_id']} {r['status']} at {r['start']}: {r.get('error') or 'no error message'}",
                               {"status": r["status"], "run_id": r["run_id"]}, ref))
        last_ok = ok[-1]["end"] if ok else None
        items.append(_item("run", component, runs[-1]["start"] if runs else None,
                           f"{component}: {len(failed)} of last {len(runs)} runs not successful; last success: {last_ok or 'none in window'}",
                           {"failed": len(failed), "total": len(runs), "last_success": last_ok,
                            "latest_status": runs[-1]["status"] if runs else None}, ref))
        return items

    def _changes(self, component=None, hours=24.0):
        ch = self.store.get_changes(component, hours)
        scope = component or "platform"
        if not ch:
            return [_item("change", component, None, f"No changes recorded for {scope} in the last {hours:g}h",
                          {"empty": True}, "changes.json")]
        items = []
        for c in ch:
            fld = f" ({c['field']}: {c.get('before')} -> {c.get('after')})" if c.get("field") else ""
            files = f" files: {', '.join(c['files'])}." if c.get("files") else ""
            diff = f"\n{c['diff']}" if c.get("diff") else ""
            items.append(_item("change", c["component"], c["ts"],
                               f"{c['id']} [{c['type']}] {c['component']} at {c['ts']} by {c.get('author','?')}: "
                               f"{c['summary']}{fld}.{files}{diff}",
                               {k: v for k, v in c.items() if k != "diff"}, "changes.json"))
        return items

    def _config(self, component):
        cfg = self.store.get_config(component)
        ref = f"configs/{component}.json"
        parts, expired = [], []
        for k, v in cfg.items():
            if isinstance(v, (dict, list)):
                v = json.dumps(v)
            note = ""
            if isinstance(v, str) and re.match(r"^\d{4}-\d{2}-\d{2}T", v) and ("expir" in k or k.endswith("_at")):
                delta = (self.store.now - parse_ts(v)).total_seconds() / 60
                if "expir" in k and delta > 0:
                    note = f" [EXPIRED {delta:.0f} min before now]"
                    expired.append(k)
                elif "expir" in k:
                    note = f" [valid for another {-delta:.0f} min]"
            parts.append(f"{k}={v}{note}")
        return [_item("config", component, None, f"config of {component}: " + "; ".join(parts),
                      {"expired_fields": expired, "keys": sorted(cfg)}, ref)]

    def _schema(self, component):
        sc = self.store.get_schema(component)
        vs = sc["versions"]
        ref = f"schemas/{component}.json"
        if len(vs) < 2:
            return [_item("schema", component, vs[-1]["ts"], f"schema {component} v{vs[-1]['version']}: "
                          + ", ".join(c["name"] for c in vs[-1]["columns"]), {"removed": [], "added": []}, ref)]
        a, b = {c["name"]: c["type"] for c in vs[-2]["columns"]}, {c["name"]: c["type"] for c in vs[-1]["columns"]}
        removed, added = sorted(set(a) - set(b)), sorted(set(b) - set(a))
        retyped = sorted(k for k in set(a) & set(b) if a[k] != b[k])
        txt = (f"schema {component} v{vs[-1]['version']} ({vs[-1]['ts']}, change {vs[-1].get('change_id') or 'unknown'}): "
               f"removed columns: {', '.join(removed) or 'none'}; added columns: {', '.join(added) or 'none'}; "
               f"type changes: {', '.join(f'{k} {a[k]}->{b[k]}' for k in retyped) or 'none'}")
        return [_item("schema", component, vs[-1]["ts"], txt,
                      {"removed": removed, "added": added, "retyped": retyped, "change_id": vs[-1].get("change_id"),
                       "added_types": {k: b[k] for k in added}, "removed_types": {k: a[k] for k in removed}}, ref)]

    def _grep(self, pattern, limit=15):
        hits = self.store.grep_source(pattern, limit)
        if not hits:
            return [_item("source", None, None, f"No source matches for /{pattern}/", {"empty": True}, "repo/")]
        return [_item("source", None, None, f"{h['path']}:{h['line']}: {h['text']}", h, f"repo/{h['path']}:{h['line']}")
                for h in hits]

    def _read(self, path):
        txt = self.store.read_source(path)
        numbered = "\n".join(f"{i:>3}| {l}" for i, l in enumerate(txt.splitlines()[:80], 1))
        return [_item("source", None, None, f"source file {path}:\n{numbered}", {"path": path},
                      f"repo/{path}")]

    def _health(self, service=None):
        ev = self.store.get_service_health(service)
        if not ev:
            return [_item("health", service, None, f"No provider/service incidents reported for {service or 'any service'}",
                          {"empty": True}, "service_health.json")]
        return [_item("health", e["service"], e["start"],
                      f"provider status: {e['service']} {e['status']} since {e['start']} - {e['summary']}"
                      f"{' (resolved ' + e['end'] + ')' if e.get('end') else ' (ongoing)'}", e, "service_health.json")
                for e in ev]

    def _profile(self, component):
        p = self.store.profile_table(component)
        bad = {c: r for c, r in p["null_ratio"].items() if r > 0.02}
        if not bad:
            return [_item("profile", component, None,
                          f"data profile of {component}: {p['rows']} rows, no column has more than 2% nulls",
                          {"profile": p, "clean": True}, "warehouse.db")]
        items = []
        for c, r in bad.items():
            conc = "; ".join(
                f"nulls concentrate where {d['dimension']}={d['value']} ({d['null_ratio']:.0%} of {d['rows']} rows null, "
                f"other groups <= {d['others_max_null_ratio']:.0%})" for d in p["concentrations"].get(c, []))
            items.append(_item("profile", component, None,
                               f"data profile of {component}: column {c} has {r:.1%} nulls over {p['rows']} rows"
                               + (f"; {conc}" if conc else "; no single dimension explains them"),
                               {"column": c, "null_ratio": r, "concentrations": p["concentrations"].get(c, [])},
                               "warehouse.db"))
        return items

    def _sql(self, sql, limit=50):
        rows = self.store.query_warehouse(sql, limit)
        return [_item("profile", None, None, f"query result ({len(rows)} rows): {json.dumps(rows, default=str)[:900]}",
                      {"rows": rows}, "warehouse.db")]


def sqlite3_error():
    import sqlite3
    return sqlite3.Error
