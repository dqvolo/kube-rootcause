"""simlab.builder - builds a realistic, healthy "ShopStream" data platform as an evidence store on disk.

This package is the FAILURE-GENERATION side. It is deliberately separate from the `k8s_copilot` agent
package (the agent never imports it and never sees ground truth) - FAQ Q27/Q58.
"""
from __future__ import annotations

import json
import random
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

NOW = datetime(2026, 12, 24, 6, 0, 0, tzinfo=timezone.utc)
POINTS = 96            # 8h of 5-minute samples


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


TOPOLOGY = {
    "mobile-app": dict(type="client", criticality=3, owner="mobile-team", depends_on=[], aliases=["mobile app"],
                       description="Customer mobile app (iOS/Android)", business_impact="Order capture on mobile"),
    "orders-api": dict(type="service", criticality=4, owner="commerce-team", depends_on=["mobile-app"], aliases=["orders service"],
                       description="Orders microservice (Cloud Run)", business_impact="Order capture"),
    "payments-gateway-api": dict(type="external_api", criticality=4, owner="vendor", depends_on=[], aliases=["payments gateway"],
                                 description="Third-party payment processor API", business_impact="Payment authorisation data"),
    "warehouse": dict(type="platform", criticality=5, owner="platform-team", depends_on=[], aliases=["bigquery", "data warehouse"],
                      description="Managed analytical warehouse (BigQuery-like)", business_impact="All analytics and reporting"),
    "orders-topic": dict(type="pubsub", criticality=3, owner="data-platform", depends_on=["orders-api"], aliases=["orders topic", "pubsub"],
                         description="Pub/Sub topic carrying order events", business_impact="Order event transport"),
    "ingest-orders": dict(type="pipeline", criticality=4, sla_minutes=30, owner="data-platform", depends_on=["orders-topic", "warehouse"],
                          aliases=["orders ingestion", "ingest orders"], description="Dataflow job loading orders into raw.orders",
                          business_impact="Fresh order data for finance"),
    "ingest-payments": dict(type="pipeline", criticality=4, sla_minutes=30, owner="data-platform",
                            depends_on=["payments-gateway-api", "warehouse"], aliases=["payments ingestion", "ingest payments"],
                            description="Dataflow job pulling payments from the gateway into raw.payments",
                            business_impact="Fresh payment data for finance"),
    "raw.orders": dict(type="table", criticality=4, sla_minutes=60, owner="data-platform", depends_on=["ingest-orders"],
                       aliases=["raw orders"], description="Raw orders table", business_impact="Source of truth for orders"),
    "raw.payments": dict(type="table", criticality=4, sla_minutes=60, owner="data-platform", depends_on=["ingest-payments"],
                         aliases=["raw payments"], description="Raw payments table", business_impact="Source of truth for payments"),
    "transform-daily-revenue": dict(type="pipeline", criticality=5, sla_minutes=90, owner="analytics-eng",
                                    depends_on=["raw.orders", "raw.payments", "warehouse"],
                                    aliases=["daily revenue transform", "revenue transform", "transform job"],
                                    description="Airflow DAG running the daily revenue SQL/Python transformation",
                                    business_impact="Builds the revenue mart used for finance close"),
    "mart.daily_revenue": dict(type="table", criticality=5, sla_minutes=120, owner="analytics-eng", depends_on=["transform-daily-revenue"],
                               aliases=["daily revenue mart", "revenue mart"], description="Curated daily revenue mart",
                               business_impact="Revenue KPIs"),
    "revenue-dashboard": dict(type="dashboard", criticality=4, sla_minutes=60, owner="analytics-eng", depends_on=["mart.daily_revenue"],
                              aliases=["dashboard", "revenue dashboard"], description="Executive revenue dashboard (BI)",
                              business_impact="Executives monitor daily revenue"),
    "finance-report": dict(type="report", criticality=5, sla_minutes=120, owner="finance-eng", depends_on=["mart.daily_revenue"],
                           aliases=["finance report", "cfo report"], description="Daily finance close report emailed to the CFO at 08:00",
                           business_impact="Daily finance close and regulatory reporting"),
}

NOISE_WARN = {
    "orders-api": ["slow response 1.4s from metadata service (retry ok)", "deprecated header X-Legacy-Client used by a caller"],
    "ingest-orders": ["GC pause 0.9s", "checkpoint took 4.1s"],
    "ingest-payments": ["slow page fetch 2.2s (retry 1/3 succeeded)", "GC pause 0.7s"],
    "transform-daily-revenue": ["query used 82% of slot quota", "table scan larger than usual for partition"],
    "warehouse": ["maintenance window announced for next week"],
    "orders-topic": ["subscription ack latency 180ms"],
}


class EnvBuilder:
    def __init__(self, seed: int):
        self.rng = random.Random(seed)
        self.now = NOW
        self.topology = json.loads(json.dumps(TOPOLOGY))
        self.logs: dict[str, list[tuple[datetime, str, str]]] = {c: [] for c in self.topology}
        self.metrics: dict[str, dict[str, dict]] = {c: {} for c in self.topology}
        self.configs: dict[str, dict] = {}
        self.changes: list[dict] = []
        self.runs: dict[str, list[dict]] = {}
        self.schemas: dict[str, dict] = {}
        self.repo: dict[str, str] = {}
        self.health: list[dict] = []
        self.alerts: list[dict] = []
        self.tables: dict[str, tuple[list[str], list[tuple]]] = {}
        self.delete_logs: set[str] = set()
        self.delete_metrics: set[str] = set()
        self._build_healthy()

    # ------------------------------------------------------------- primitives
    def ago(self, minutes: float) -> datetime:
        return self.now - timedelta(minutes=minutes)

    def log(self, comp: str, ts: datetime, level: str, msg: str):
        self.logs[comp].append((ts, level, msg))

    def series(self, comp: str, name: str, unit: str, base: float, noise: float, override=None, floor=0.0, ndigits=2):
        """override(minutes_ago, baseline_value) -> value | None"""
        pts = []
        for i in range(POINTS):
            m = (POINTS - 1 - i) * 5
            ts = self.ago(m)
            v = base + self.rng.gauss(0, noise) if noise else base
            if override:
                o = override(m, v)
                if o is not None:
                    v = o
            pts.append([iso(ts), round(max(v, floor), ndigits)])
        self.metrics[comp][name] = {"unit": unit, "points": pts}

    def run_history(self, comp: str, interval: int, count: int = 12, first_fail_ago: float | None = None,
                    error: str | None = None, status_fail: str = "FAILED", duration_s: int = 300):
        """first_fail_ago = minutes before NOW when the first failing run started."""
        runs = []
        if first_fail_ago is None:
            starts = [self.ago(interval * (count - k) - interval // 2) for k in range(count)]
            bad = lambda s: False
        else:
            ff = self.ago(first_fail_ago)
            fails = []
            t = ff
            while t <= self.now - timedelta(minutes=1) and len(fails) < count - 3:
                fails.append(t)
                t += timedelta(minutes=interval)
            succ = [ff - timedelta(minutes=interval * (i + 1)) for i in range(count - len(fails))][::-1]
            starts = succ + fails
            bad = lambda s: s >= ff
        for s in starts:
            ok = not bad(s)
            runs.append({"run_id": f"{comp[:6]}-{iso(s)[5:16].replace('-', '').replace(':', '').replace('T', '')}", "start": iso(s),
                         "end": iso(s + timedelta(seconds=duration_s if ok else 25)),
                         "status": "SUCCEEDED" if ok else status_fail, "error": None if ok else error})
        self.runs[comp] = runs
        return [r for r in runs if r["status"] != "SUCCEEDED"]

    def change(self, cid, minutes_ago, comp, ctype, summary, author="dev1@shopstream.io", field=None, before=None, after=None,
               files=None, diff=None):
        c = {"id": cid, "ts": iso(self.ago(minutes_ago)), "component": comp, "type": ctype, "author": author, "summary": summary}
        if field:
            c.update(field=field, before=before, after=after)
        if files:
            c["files"] = files
        if diff:
            c["diff"] = diff
        self.changes.append(c)

    def alert(self, aid, minutes_ago, comp, title, desc, sev="critical"):
        self.alerts.append({"id": aid, "ts": iso(self.ago(minutes_ago)), "component": comp, "title": title,
                            "description": desc, "severity_hint": sev, "source": "cloud-monitoring"})

    def freshness_rising(self, comp: str, start_ago: float, rate: float = 2.0, base=10.0, noise=2.0):
        self.series(comp, "freshness_minutes", "min", base, noise,
                    lambda m, v: v + rate * (start_ago - m) if m < start_ago else None, ndigits=1)

    # ----------------------------------------------------------- healthy base
    def _build_healthy(self):
        r = self.rng
        for comp in self.topology:
            for k in range(0, 480, r.choice([20, 25, 30])):
                self.log(comp, self.ago(k + r.randint(0, 9)), "INFO", f"heartbeat ok ({comp})")
            for msg in NOISE_WARN.get(comp, []):
                if r.random() < 0.8:
                    self.log(comp, self.ago(r.randint(30, 460)), "WARN", msg)
        self.log("orders-api", self.ago(r.randint(300, 420)), "INFO", "deployed version v2.3.9 (rollout 100%)")
        self.series("mobile-app", "crash_free_pct", "%", 99.5, 0.1)
        self.series("orders-api", "request_rate", "rps", 120, 6)
        self.series("orders-api", "error_rate_pct", "%", 0.3, 0.05)
        self.series("payments-gateway-api", "availability_pct", "%", 99.9, 0.03)
        self.series("warehouse", "error_rate_pct", "%", 0.2, 0.03)
        self.series("warehouse", "query_latency_p95_s", "s", 1.5, 0.1)
        self.series("orders-topic", "backlog_messages", "msgs", 200, 20)
        self.series("ingest-orders", "latency_p95_s", "s", 0.8, 0.05)
        self.series("ingest-orders", "memory_usage_mb", "MB", 2400, 60)
        self.series("ingest-orders", "restart_count", "count", 0, 0)
        self.series("ingest-orders", "records_ingested", "rec/5m", 5000, 150, ndigits=0)
        self.series("ingest-orders", "disk_usage_pct", "%", 35, 1.0)
        self.series("ingest-payments", "records_ingested", "rec/5m", 3000, 120, ndigits=0)
        self.series("ingest-payments", "http_429_count", "count", 0, 0)
        self.series("ingest-payments", "http_401_count", "count", 0, 0)
        self.series("ingest-payments", "latency_p95_s", "s", 1.1, 0.06)
        for t in ("raw.orders", "raw.payments"):
            self.series(t, "freshness_minutes", "min", 10, 2, ndigits=1)
        self.series("raw.orders", "null_ratio_currency", "ratio", 0.001, 0.0003, ndigits=4)
        self.series("transform-daily-revenue", "duration_s", "s", 320, 15)
        self.series("mart.daily_revenue", "freshness_minutes", "min", 15, 3, ndigits=1)
        self.series("revenue-dashboard", "freshness_minutes", "min", 15, 3, ndigits=1)
        self.series("revenue-dashboard", "daily_revenue_usd", "usd", 98000, 2000, ndigits=0)
        self.series("finance-report", "freshness_minutes", "min", 20, 3, ndigits=1)
        self.run_history("ingest-orders", 10)
        self.run_history("ingest-payments", 10)
        self.run_history("transform-daily-revenue", 60, duration_s=320)
        self.configs = {
            "mobile-app": {"channel": "production"},
            "orders-api": {"runtime": "cloud-run", "min_instances": 2, "memory_limit": "1Gi"},
            "payments-gateway-api": {"base_url": "https://api.payments-gateway.example/v1"},
            "warehouse": {"region": "us-central1", "slots": 500},
            "orders-topic": {"retention_days": 7},
            "ingest-orders": {"runtime": "dataflow", "machine_type": "n2-standard-4", "memory_limit": "4Gi",
                              "max_concurrency": 8, "disk_gb": 50, "spill_dir": "/var/lib/dataflow/spill"},
            "ingest-payments": {"runtime": "dataflow", "max_concurrency": 4, "secret_ref": "payments-gateway-api-key",
                                "secret_version": 7, "secret_expires_at": iso(self.now + timedelta(days=30)), "retry_backoff_s": 5},
            "raw.orders": {"partition": "created_at", "retention_days": 400},
            "raw.payments": {"partition": "created_at", "retention_days": 400},
            "transform-daily-revenue": {"schedule": "0 * * * *", "sql_path": "transform/daily_revenue.sql", "timeout_min": 30},
            "mart.daily_revenue": {"partition": "day"},
            "revenue-dashboard": {"refresh_interval_min": 10},
            "finance-report": {"send_time_utc": "08:00", "recipients_group": "finance-leadership"},
        }
        self.schemas = {
            "raw.orders": {"table": "raw.orders", "versions": [{"version": 1, "ts": iso(self.now - timedelta(days=40)), "change_id": None,
                           "columns": [{"name": "order_id", "type": "STRING"}, {"name": "order_total", "type": "FLOAT64"},
                                       {"name": "currency", "type": "STRING"}, {"name": "channel", "type": "STRING"},
                                       {"name": "app_version", "type": "STRING"}, {"name": "created_at", "type": "TIMESTAMP"}]}]},
            "raw.payments": {"table": "raw.payments", "versions": [{"version": 1, "ts": iso(self.now - timedelta(days=40)), "change_id": None,
                             "columns": [{"name": "payment_id", "type": "STRING"}, {"name": "order_id", "type": "STRING"},
                                         {"name": "amount", "type": "FLOAT64"}, {"name": "status", "type": "STRING"}]}]},
            "mart.daily_revenue": {"table": "mart.daily_revenue", "versions": [{"version": 1, "ts": iso(self.now - timedelta(days=60)), "change_id": None,
                                   "columns": [{"name": "day", "type": "DATE"}, {"name": "gross_revenue", "type": "FLOAT64"},
                                               {"name": "paid_revenue", "type": "FLOAT64"}]}]},
        }
        self.repo = {
            "transform/daily_revenue.sql": (
                "-- Daily revenue mart (owner: analytics-eng)\n"
                "-- Builds mart.daily_revenue from raw orders joined with captured payments\n"
                "SELECT\n"
                "  DATE(o.created_at) AS day,\n"
                "  SUM(o.order_total) AS gross_revenue,\n"
                "  SUM(IF(p.status = 'CAPTURED', p.amount, 0)) AS paid_revenue\n"
                "FROM raw.orders AS o\n"
                "LEFT JOIN raw.payments AS p ON p.order_id = o.order_id\n"
                "WHERE o.created_at >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 2 DAY)\n"
                "GROUP BY day\n"),
            "transform/revenue.py": (
                "\"\"\"Revenue metrics helpers used by the daily revenue DAG.\"\"\"\n\n\n"
                "def avg_item_price(order):\n"
                "    # average price per item for an order\n"
                "    return order.total / order.item_count if order.item_count else 0.0\n\n\n"
                "def net_revenue(order):\n"
                "    return order.total - order.discount\n"),
        }
        # unrelated historical changes (noise, never the cause)
        self.change("CHG-1001", 460, "revenue-dashboard", "config", "dashboard auto-refresh interval changed",
                    field="refresh_interval_min", before=15, after=10, author="analyst1@shopstream.io")
        self.change("CHG-1002", 300, "orders-api", "deploy", "orders-api v2.3.9: log formatting tweak", author="dev2@shopstream.io",
                    files=["api/logging.py"])
        self.change("CHG-1003", 200, "finance-report", "config", "added a recipient to the finance report mailing list",
                    author="fin1@shopstream.io", field="recipients_group", before="finance-leadership", after="finance-leadership")
        # warehouse sample data
        rows = []
        for i in range(600):
            ver = r.choice(["5.0.1", "5.1.0", "5.1.0"])
            rows.append((f"o{i}", round(r.uniform(5, 300), 2), "USD", r.choice(["web", "mobile", "partner"]), ver,
                         iso(self.ago(r.randint(1, 400)))))
        self.tables["raw_orders"] = (["order_id", "order_total", "currency", "channel", "app_version", "created_at"], rows)
        self.tables["raw_payments"] = (["payment_id", "order_id", "amount", "status"],
                                       [(f"p{i}", f"o{i}", round(r.uniform(5, 300), 2), "CAPTURED") for i in range(500)])

    # ------------------------------------------------------------------ write
    def write(self, out: Path, mutate_schema_col=None):
        out = Path(out)
        if out.exists():
            import shutil
            shutil.rmtree(out)
        for d in ("logs", "metrics", "configs", "runs", "schemas", "repo"):
            (out / d).mkdir(parents=True, exist_ok=True)
        (out / "manifest.json").write_text(json.dumps({"name": "ShopStream data platform (simulated)", "now": iso(self.now)}, indent=1))
        (out / "topology.json").write_text(json.dumps({"components": self.topology}, indent=1))
        for comp, lines in self.logs.items():
            if comp in self.delete_logs:
                continue
            lines.sort(key=lambda x: x[0])
            (out / "logs" / f"{comp}.log").write_text("\n".join(f"{iso(t)} {lvl:<5} {m}" for t, lvl, m in lines) + "\n", encoding="utf-8")
        for comp, m in self.metrics.items():
            if m and comp not in self.delete_metrics:
                (out / "metrics" / f"{comp}.json").write_text(json.dumps({"metrics": m}))
        for comp, c in self.configs.items():
            (out / "configs" / f"{comp}.json").write_text(json.dumps(c, indent=2))
        for comp, runs in self.runs.items():
            (out / "runs" / f"{comp}.json").write_text(json.dumps(runs, indent=1))
        for t, s in self.schemas.items():
            (out / "schemas" / f"{t}.json").write_text(json.dumps(s, indent=1))
        for p, txt in self.repo.items():
            fp = out / "repo" / p
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(txt, encoding="utf-8")
        (out / "changes.json").write_text(json.dumps(sorted(self.changes, key=lambda c: c["ts"]), indent=1))
        (out / "service_health.json").write_text(json.dumps(self.health, indent=1))
        (out / "alerts.json").write_text(json.dumps({"alerts": sorted(self.alerts, key=lambda a: a["ts"])}, indent=1))
        db = out / "warehouse.db"
        conn = sqlite3.connect(db)
        for name, (cols, rows) in self.tables.items():
            conn.execute(f'CREATE TABLE "{name}" ({", ".join(f"{c}" for c in cols)})')
            conn.executemany(f'INSERT INTO "{name}" VALUES ({",".join("?" * len(cols))})', rows)
        conn.commit()
        conn.close()
