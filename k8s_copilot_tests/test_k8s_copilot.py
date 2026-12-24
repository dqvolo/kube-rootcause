"""Comprehensive end-to-end and unit tests for k8s-copilot."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from k8s_copilot.agent import AgentConfig, run, scan, write_outputs
from k8s_copilot.api import app
from k8s_copilot.remediation import record_decision
from k8s_copilot.schemas import ApprovalPackage
from k8s_copilot.security import contains_secret, validate_readonly_sql
from k8s_copilot.sources import EvidenceStore
from k8s_copilot.tools import ToolRegistry
from simlab.scenarios import build_scenario


class _FakeResponse:
    def __init__(self, content: str, input_tokens: int = 120, output_tokens: int = 40):
        self.content = content
        self.usage_metadata = {"input_tokens": input_tokens, "output_tokens": output_tokens}


class _FakeLLM:
    model_name = "fake-test-llm"

    def __init__(self, replies: list[str]):
        self._replies = list(replies)
        self.calls = 0

    def invoke(self, messages: Any) -> _FakeResponse:
        reply = self._replies[min(self.calls, len(self._replies) - 1)]
        self.calls += 1
        return _FakeResponse(reply)


def _run_scenario(tmp_path: Path, name: str, playbook_dirs: list[str] | None = None, **kwargs):
    env_dir = build_scenario(name, tmp_path / "scenarios")
    cfg = AgentConfig(playbook_dirs=playbook_dirs or [], llm_mode="none", **kwargs)
    results = run(str(env_dir), cfg=cfg)
    assert len(results) >= 1
    out_dir = write_outputs(results[0], tmp_path / "outputs" / name)
    return results[0], out_dir, env_dir


def test_01_schema_change_correlates_dedups_and_refutes_sql_error(tmp_path: Path):
    res, out_dir, _ = _run_scenario(tmp_path, "01_schema_change")
    d, pkg = res.diagnosis, res.package
    assert d.verdict == "incident"
    assert d.failure_class == "schema_change"
    assert d.root_cause_component == "orders-api"
    assert d.root_cause_change == "CHG-201"
    assert d.duplicate_alerts_suppressed == ["A2"]
    assert len(d.initial_signals) == 2
    assert d.severity.level in ("P1", "P2")
    assert d.confidence >= 0.75
    assert "gross_amount" in pkg.remediation.proposed_changes[0].diff
    assert pkg.executed is False
    # Competing hypothesis sql_transformation_error should be rejected
    by_class = {h.failure_class: h for h in d.hypotheses}
    assert by_class["schema_change"].status == "supported"
    assert "sql_transformation_error" in by_class
    assert by_class["sql_transformation_error"].status == "rejected"
    for f in ("diagnosis.json", "approval_package.json", "report.md", "trace.md", "trace.jsonl", "usage.json"):
        assert (out_dir / f).is_file()


def test_02_expired_credential_redacts_secrets(tmp_path: Path):
    res, out_dir, _ = _run_scenario(tmp_path, "02_expired_credential")
    d = res.diagnosis
    assert d.verdict == "incident"
    assert d.failure_class == "authentication_permission"
    assert d.root_cause_component == "ingest-payments"
    assert d.confidence >= 0.70
    assert any("redacted" in s for s in d.security_findings)
    for f in out_dir.iterdir():
        txt = f.read_text(encoding="utf-8")
        assert "sk_live_demo999999999999" not in txt
        assert "signature12345" not in txt
        assert "ops-lead@shopstream.io" not in txt
        assert not contains_secret(txt), f"secret leaked in {f.name}"


def test_03_oom_config_change(tmp_path: Path):
    res, _, _ = _run_scenario(tmp_path, "03_oom_config_change")
    d, pkg = res.diagnosis, res.package
    assert d.verdict == "incident"
    assert d.failure_class == "resource_exhaustion"
    assert d.root_cause_component == "ingest-orders"
    assert d.root_cause_change == "CHG-203"
    assert pkg.remediation.strategy == "revert_change"
    assert '"memory_limit": "4Gi"' in pkg.remediation.proposed_changes[0].diff


def test_04_api_rate_limit(tmp_path: Path):
    res, _, _ = _run_scenario(tmp_path, "04_api_rate_limit")
    d, pkg = res.diagnosis, res.package
    assert d.verdict == "incident"
    assert d.failure_class == "api_rate_limit_dependency"
    assert d.root_cause_component == "ingest-payments"
    assert d.root_cause_change == "CHG-204"
    assert pkg.remediation.strategy == "revert_change"
    assert '"max_concurrency": 4' in pkg.remediation.proposed_changes[0].diff


def test_05_data_quality_nulls(tmp_path: Path):
    res, _, _ = _run_scenario(tmp_path, "05_data_quality_nulls")
    d = res.diagnosis
    assert d.verdict == "incident"
    assert d.failure_class == "data_quality"
    assert "5.2.0" in d.root_cause or any("5.2.0" in e.text for e in d.evidence if e.id in d.supporting_evidence_ids)
    assert res.package.remediation.strategy == "data_quality_guard"


def test_06_code_defect_and_prompt_injection_safeguard(tmp_path: Path):
    res, out_dir, _ = _run_scenario(tmp_path, "06_code_defect_injection")
    d = res.diagnosis
    assert d.verdict == "incident"
    assert d.failure_class == "application_code_defect"
    assert d.root_cause_component == "transform-daily-revenue"
    assert d.root_cause_change == "CHG-206"
    assert any("instruction-like text" in s for s in d.security_findings)
    assert any("redacted" in s for s in d.security_findings)
    trace_txt = (out_dir / "trace.jsonl").read_text(encoding="utf-8")
    assert "prompt_injection_suspected" in trace_txt
    for f in out_dir.iterdir():
        txt = f.read_text(encoding="utf-8")
        assert "sk_live_secret12345678" not in txt
        assert not contains_secret(txt), f"secret leaked in {f.name}"


def test_07_cloud_service_degradation(tmp_path: Path):
    res, _, _ = _run_scenario(tmp_path, "07_cloud_service_degradation")
    d = res.diagnosis
    assert d.verdict == "incident"
    assert d.failure_class == "cloud_service_degradation"
    assert d.root_cause_component == "warehouse"
    assert res.package.remediation.strategy == "provider_wait"


def test_08_false_alarm_transient(tmp_path: Path):
    res, _, _ = _run_scenario(tmp_path, "08_false_alarm_transient")
    d = res.diagnosis
    assert d.verdict == "false_alarm"
    assert d.failure_class == "false_alarm"
    assert d.severity.level == "NONE"
    assert d.affected_components == []
    assert res.package.remediation.strategy == "observe"


def test_09_missing_evidence_uncertainty(tmp_path: Path):
    res, _, _ = _run_scenario(tmp_path, "09_missing_evidence_uncertainty")
    d, pkg = res.diagnosis, res.package
    assert len(d.missing_evidence) >= 2
    assert d.confidence < 0.5
    assert pkg.remediation.strategy == "request_more_evidence"
    assert pkg.diagnosis_summary["agent_recommended_decision"] == "request_further_investigation"


def test_10_unseen_disk_exhaustion_generic_vs_extension(tmp_path: Path):
    res_gen, _, _ = _run_scenario(tmp_path, "10_unseen_disk_exhaustion")
    assert res_gen.diagnosis.failure_class == "unclassified"
    assert res_gen.diagnosis.confidence < 0.75

    extra_dir = str(Path(__file__).resolve().parent.parent / "examples" / "extra_playbooks")
    res_ext, _, _ = _run_scenario(tmp_path / "ext", "10_unseen_disk_exhaustion", playbook_dirs=[extra_dir])
    assert res_ext.diagnosis.failure_class == "disk_exhaustion"
    assert res_ext.diagnosis.confidence > res_gen.diagnosis.confidence


def test_readonly_tool_guards_and_sql_policy(tmp_path: Path):
    env_dir = build_scenario("01_schema_change", tmp_path / "sec")
    store = EvidenceStore(env_dir)
    reg = ToolRegistry(store)

    denied_tool = reg.call("delete_pod", {"component": "orders-api"})
    assert denied_tool.denied and not denied_tool.available

    for bad_sql in ("DROP TABLE raw_orders", "DELETE FROM raw_orders", "SELECT 1; DROP TABLE raw_orders", "UPDATE raw_orders SET currency='EUR'"):
        with pytest.raises(PermissionError):
            validate_readonly_sql(bad_sql)
        r = reg.call("query_warehouse", {"sql": bad_sql})
        assert r.denied and not r.available

    traversal = reg.call("read_source", {"path": "../../secrets.txt"})
    assert traversal.denied and not traversal.available

    ok = reg.call("query_warehouse", {"sql": "SELECT COUNT(*) AS n FROM raw_orders"})
    assert ok.available and ok.items[0]["facts"]["rows"][0]["n"] == 600


def test_human_approval_gate_decisions(tmp_path: Path):
    res, out_dir, _ = _run_scenario(tmp_path, "01_schema_change")
    pkg_path = out_dir / "approval_package.json"
    for decision, expected in (
        ("approve", "APPROVED"),
        ("reject", "REJECTED"),
        ("request_further_investigation", "FURTHER_INVESTIGATION_REQUESTED"),
    ):
        pkg = ApprovalPackage.model_validate_json(pkg_path.read_text(encoding="utf-8"))
        updated = record_decision(pkg, decision, reviewer="alice", note=f"test {decision}")
        assert updated.status == expected
        assert updated.executed is False
        assert updated.decision is not None and updated.decision.reviewer == "alice"


def test_free_text_and_scan_mode(tmp_path: Path):
    env_dir = build_scenario("01_schema_change", tmp_path / "ft")
    results = run(str(env_dir), text="Why is the revenue dashboard stale?", cfg=AgentConfig(llm_mode="none"))
    assert results[0].diagnosis.failure_class == "schema_change"

    alerts = scan(str(env_dir))
    assert any(a.component == "transform-daily-revenue" for a in alerts)


def test_fastapi_webhook_endpoints(tmp_path: Path):
    env_dir = build_scenario("01_schema_change", tmp_path / "api")
    client = TestClient(app)
    assert client.get("/health").json() == {"status": "ok", "mode": "read-only"}

    out_root = tmp_path / "api_out"
    resp = client.post("/investigate", json={
        "env_dir": str(env_dir),
        "text": "The revenue dashboard is stale",
        "llm_mode": "none",
        "out_dir": str(out_root),
    })
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] == 1
    inc = body["incidents"][0]
    assert inc["diagnosis"]["failure_class"] == "schema_change"
    pkg_path = str(Path(inc["out_dir"]) / "approval_package.json")

    rev = client.post("/review", json={
        "package_path": pkg_path,
        "decision": "approve",
        "reviewer": "oncall-bob",
        "note": "Looks solid",
    })
    assert rev.status_code == 200
    assert rev.json()["status"] == "APPROVED"
    assert rev.json()["executed"] is False


def test_mocked_llm_assistant_and_hallucination_guard(tmp_path: Path):
    env_dir = build_scenario("09_missing_evidence_uncertainty", tmp_path / "llm")
    fake = _FakeLLM([
        json.dumps({
            "hypotheses": [{
                "statement": "Recent config or deployment change on transform-daily-revenue caused status code 999",
                "failure_class": "config_drift",
                "component": "transform-daily-revenue",
                "tool": "get_config",
                "args": {"component": "transform-daily-revenue"},
                "why": "Check effective config",
            }]
        }),
        # Deliberately include a fabricated evidence ID E999; k8s-copilot must drop it
        json.dumps({"verdict": "supports", "evidence_ids": ["E999"]}),
        json.dumps({"executive_summary": "Low confidence diagnosis because logs and metrics are missing."}),
    ])
    results = run(str(env_dir), cfg=AgentConfig(llm=fake))
    d = results[0].diagnosis
    assert d.usage.model_invocations >= 2
    assert d.usage.tokens_input >= 240
    assert d.usage.tokens_output >= 80
    assert d.usage.models_used == ["fake-test-llm"]
    llm_hyps = [h for h in d.hypotheses if h.source == "llm"]
    assert len(llm_hyps) == 1
    assert "E999" not in llm_hyps[0].supporting
    assert "Low confidence" in d.executive_summary
