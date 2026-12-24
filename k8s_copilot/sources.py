"""Read-only access layer over an operational evidence store.

An "evidence store" is a directory that mirrors what a real data platform exposes
(Cloud Logging exports, monitoring metrics, run histories, config + change records,
schema registry, source repository, a SQL warehouse and a provider status feed).
This module can only READ. There is no write method; files are opened with mode "r"
and SQLite is opened with mode=ro. Paths are confined to the store root.
"""
from __future__ import annotations

import json
import re
import sqlite3
import statistics
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from .security import validate_readonly_sql

_LOG_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}T[\d:]+Z)\s+(DEBUG|INFO|WARN|WARNING|ERROR|FATAL|CRITICAL)\s+(.*)$")


class SourceUnavailable(Exception):
    """Requested evidence source does not exist (reported as MISSING evidence)."""


def parse_ts(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)


def fmt_ts(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class EvidenceStore:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise FileNotFoundError(f"evidence store not found: {self.root}")
        self.manifest = self._json("manifest.json", default={})
        self.now = parse_ts(self.manifest["now"]) if "now" in self.manifest else datetime.now(timezone.utc)
        self._topology = self._json("topology.json")["components"]

    # ---------------------------------------------------------------- safety
    def _safe(self, rel: str) -> Path:
        p = (self.root / rel).resolve()
        if p != self.root and self.root not in p.parents:
            raise PermissionError(f"path escapes the evidence store: {rel}")
        return p

    def _json(self, rel: str, default: Any = None) -> Any:
        p = self._safe(rel)
        if not p.exists():
            if default is not None:
                return default
            raise SourceUnavailable(rel)
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)

    # -------------------------------------------------------------- topology
    @property
    def topology(self) -> dict[str, dict]:
        return self._topology

    def upstream(self, comp: str, depth: int = 6) -> list[str]:
        seen, frontier = [], [comp]
        for _ in range(depth):
            nxt = []
            for c in frontier:
                for u in self._topology.get(c, {}).get("depends_on", []):
                    if u not in seen and u != comp:
                        seen.append(u)
                        nxt.append(u)
            frontier = nxt
        return seen

    def downstream(self, comp: str, depth: int = 8) -> list[str]:
        seen, frontier = [], [comp]
        for _ in range(depth):
            nxt = []
            for c in frontier:
                for k, v in self._topology.items():
                    if c in v.get("depends_on", []) and k not in seen and k != comp:
                        seen.append(k)
                        nxt.append(k)
            frontier = nxt
        return seen

    def find_components(self, text: str) -> list[str]:
        t = text.lower()
        hits = []
        for cid, meta in self._topology.items():
            names = [cid.lower()] + [a.lower() for a in meta.get("aliases", [])]
            if any(re.search(r"(?<![\w.\-])" + re.escape(n) + r"(?![\w\-])", t) for n in names):
                hits.append(cid)
        return hits

    def components_with_logs(self) -> list[str]:
        d = self._safe("logs")
        return sorted(p.stem for p in d.glob("*.log")) if d.exists() else []

    # ------------------------------------------------------------------ logs
    def get_logs(self, component: str, levels: Optional[list[str]] = None, pattern: Optional[str] = None,
                 since: Optional[datetime] = None, until: Optional[datetime] = None, limit: int = 500) -> list[dict]:
        p = self._safe(f"logs/{component}.log")
        if not p.exists():
            raise SourceUnavailable(f"logs/{component}.log")
        rx = re.compile(pattern, re.I) if pattern else None
        want = {l.upper() for l in levels} if levels else None
        rows: list[dict] = []
        with open(p, "r", encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                line = line.rstrip("\n")
                m = _LOG_RE.match(line)
                if not m:
                    if rows and line.strip():
                        rows[-1]["msg"] += "\n" + line
                    continue
                ts, lvl, msg = m.groups()
                lvl = "WARN" if lvl == "WARNING" else ("ERROR" if lvl in ("FATAL", "CRITICAL") else lvl)
                rows.append({"ts": ts, "level": lvl, "msg": msg, "line": n})
        out = []
        for r in rows:
            t = parse_ts(r["ts"])
            if since and t < since:
                continue
            if until and t > until:
                continue
            if want and r["level"] not in want:
                continue
            if rx and not rx.search(r["msg"]):
                continue
            out.append(r)
        return out[-limit:]

    # --------------------------------------------------------------- metrics
    def list_metrics(self, component: str) -> dict[str, dict]:
        p = self._safe(f"metrics/{component}.json")
        if not p.exists():
            raise SourceUnavailable(f"metrics/{component}.json")
        return self._json(f"metrics/{component}.json")["metrics"]

    @staticmethod
    def analyze_metric(points: list[list]) -> dict:
        """Robust (median/MAD) anomaly detection. Returns summary facts."""
        vals = [float(v) for _, v in points]
        n = len(vals)
        base_n = max(5, int(n * 0.6))
        base = vals[:base_n]
        med = statistics.median(base)
        mad = statistics.median([abs(v - med) for v in base]) or max(abs(med) * 0.02, 1e-6)
        scale = 1.4826 * mad
        z = [(v - med) / scale for v in vals]
        anom = [i for i in range(base_n, n) if abs(z[i]) > 6]
        # require at least 2 anomalous points (ignore single glitches)
        start = None
        for i in anom:
            if i + 1 in anom or i - 1 in anom:
                start = i
                break
        last_ok = all(abs(zz) <= 3 for zz in z[-3:])
        peak_i = max(range(n), key=lambda i: abs(z[i])) if n else 0
        return {
            "baseline": round(med, 3), "last": vals[-1], "peak": vals[peak_i] if start is not None else None,
            "anomalous": start is not None, "anomaly_start": points[start][0] if start is not None else None,
            "recovered": start is not None and last_ok,
            "direction": ("up" if z[peak_i] > 0 else "down") if start is not None else None,
        }

    # ---------------------------------------------------------------- config
    def get_config(self, component: str) -> dict:
        return self._json(f"configs/{component}.json")

    # --------------------------------------------------------------- changes
    def get_changes(self, component: Optional[str] = None, hours: float = 24, until: Optional[datetime] = None) -> list[dict]:
        allc = self._json("changes.json", default=[])
        until = until or self.now
        since = until - timedelta(hours=hours)
        out = [c for c in allc if (component is None or c.get("component") == component)
               and since <= parse_ts(c["ts"]) <= until]
        return sorted(out, key=lambda c: c["ts"])

    def get_change(self, change_id: str) -> Optional[dict]:
        return next((c for c in self._json("changes.json", default=[]) if c["id"] == change_id), None)

    # ------------------------------------------------------------------ runs
    def get_runs(self, component: str, limit: int = 12) -> list[dict]:
        p = self._safe(f"runs/{component}.json")
        if not p.exists():
            raise SourceUnavailable(f"runs/{component}.json")
        return sorted(self._json(f"runs/{component}.json"), key=lambda r: r["start"])[-limit:]

    # --------------------------------------------------------------- schemas
    def get_schema(self, table: str) -> dict:
        return self._json(f"schemas/{table}.json")

    # ---------------------------------------------------------------- source
    def list_source(self) -> list[str]:
        d = self._safe("repo")
        return sorted(str(p.relative_to(d)).replace("\\", "/") for p in d.rglob("*") if p.is_file()) if d.exists() else []

    def read_source(self, path: str) -> str:
        p = self._safe(f"repo/{path}")
        if not p.exists() or not p.is_file():
            raise SourceUnavailable(f"repo/{path}")
        return p.read_text(encoding="utf-8")

    def grep_source(self, pattern: str, limit: int = 30) -> list[dict]:
        rx = re.compile(pattern, re.I)
        hits = []
        for rel in self.list_source():
            for n, line in enumerate(self.read_source(rel).splitlines(), 1):
                if rx.search(line):
                    hits.append({"path": rel, "line": n, "text": line.strip()})
        return hits[:limit]

    # ---------------------------------------------------------------- health
    def get_service_health(self, service: Optional[str] = None) -> list[dict]:
        ev = self._json("service_health.json", default=[])
        return [e for e in ev if service is None or e.get("service") == service]

    # ------------------------------------------------------------- warehouse
    def _db(self) -> sqlite3.Connection:
        p = self._safe("warehouse.db")
        if not p.exists():
            raise SourceUnavailable("warehouse.db")
        conn = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        return conn

    def query_warehouse(self, sql: str, limit: int = 50) -> list[dict]:
        safe = validate_readonly_sql(sql)
        conn = self._db()
        try:
            conn.execute("PRAGMA query_only = ON")
            cur = conn.execute(safe)
            return [dict(r) for r in cur.fetchmany(limit)]
        finally:
            conn.close()

    @staticmethod
    def _tname(table: str) -> str:
        return re.sub(r"[^A-Za-z0-9_]", "_", table)

    def profile_table(self, table: str, null_threshold: float = 0.02) -> dict:
        """Generic data-quality profile: null ratios and where nulls concentrate."""
        t = self._tname(table)
        conn = self._db()
        try:
            conn.execute("PRAGMA query_only = ON")
            cols = [r["name"] for r in conn.execute(f'PRAGMA table_info("{t}")')]
            if not cols:
                raise SourceUnavailable(f"warehouse table {table}")
            total = conn.execute(f'SELECT COUNT(*) c FROM "{t}"').fetchone()["c"]
            nulls = {}
            for c in cols:
                n = conn.execute(f'SELECT COUNT(*) c FROM "{t}" WHERE "{c}" IS NULL').fetchone()["c"]
                nulls[c] = n / total if total else 0.0
            breakdowns = {}
            for c, ratio in nulls.items():
                if ratio <= null_threshold:
                    continue
                for d in cols:
                    if d == c:
                        continue
                    distinct = conn.execute(f'SELECT COUNT(DISTINCT "{d}") c FROM "{t}"').fetchone()["c"]
                    if not 1 < distinct <= 12:
                        continue
                    rows = conn.execute(
                        f'SELECT "{d}" v, COUNT(*) n, SUM(CASE WHEN "{c}" IS NULL THEN 1 ELSE 0 END) nn '
                        f'FROM "{t}" GROUP BY "{d}"').fetchall()
                    grp = {str(r["v"]): (r["nn"] / r["n"], r["n"]) for r in rows}
                    top = max(grp.items(), key=lambda kv: kv[1][0])
                    rest = [v[0] for k, v in grp.items() if k != top[0]]
                    if top[1][0] > 0.9 and (not rest or max(rest) < 0.1):
                        breakdowns.setdefault(c, []).append(
                            {"dimension": d, "value": top[0], "null_ratio": round(top[1][0], 3), "rows": top[1][1],
                             "others_max_null_ratio": round(max(rest), 3) if rest else 0.0})
            return {"table": table, "rows": total, "null_ratio": {c: round(v, 4) for c, v in nulls.items()},
                    "concentrations": breakdowns}
        finally:
            conn.close()
