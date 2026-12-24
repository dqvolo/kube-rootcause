"""Lightweight FastAPI webhook server for k8s-copilot (FAQ Q17, Q55).

Run:
    uvicorn k8s_copilot.api:app --port 8000

Endpoints:
    GET  /health       - liveness check
    POST /investigate  - ingest alert JSON or free-text incident description, run read-only investigation
    POST /review       - record a human decision on an existing approval package (never executes changes)
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .agent import AgentConfig, run, write_outputs
from .remediation import record_decision
from .schemas import ApprovalPackage

app = FastAPI(
    title="k8s-copilot Incident Investigation API",
    description="Read-only autonomous incident diagnosis & Level 2 human approval package API.",
    version="1.0.0",
)


class InvestigateRequest(BaseModel):
    env_dir: str = Field(description="Path to the evidence store directory.")
    alerts: Optional[list[dict[str, Any]]] = Field(None, description="Optional list of alert objects (uses <env_dir>/alerts.json if omitted).")
    text: str = Field("", description="Optional free-text incident description.")
    guidance: str = Field("", description="Optional reviewer guidance for re-investigation.")
    llm_mode: Literal["auto", "none", "gemini", "groq"] = "auto"
    playbook_dirs: list[str] = Field(default_factory=list)
    max_rounds: int = 4
    out_dir: Optional[str] = Field(None, description="If provided, write diagnosis/package/trace files under this root.")


class ReviewRequest(BaseModel):
    package_path: str = Field(description="Path to an approval_package.json file.")
    decision: Literal["approve", "reject", "request_further_investigation"]
    reviewer: str
    note: str = ""


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "mode": "read-only"}


@app.post("/investigate")
def investigate(req: InvestigateRequest) -> dict[str, Any]:
    env_path = Path(req.env_dir)
    if not env_path.is_dir():
        raise HTTPException(status_code=404, detail=f"evidence store not found: {req.env_dir}")
    cfg = AgentConfig(playbook_dirs=req.playbook_dirs, llm_mode=req.llm_mode, max_rounds=req.max_rounds)
    try:
        results = run(req.env_dir, alerts=req.alerts, text=req.text, guidance=req.guidance, cfg=cfg)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    incidents = []
    for res in results:
        out_path = str(write_outputs(res, req.out_dir)) if req.out_dir else None
        incidents.append({
            "incident_id": res.incident.id,
            "out_dir": out_path,
            "diagnosis": res.diagnosis.model_dump(),
            "approval_package": res.package.model_dump(),
        })
    return {"count": len(incidents), "incidents": incidents}


@app.post("/review")
def review(req: ReviewRequest) -> dict[str, Any]:
    path = Path(req.package_path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"approval package not found: {req.package_path}")
    pkg = ApprovalPackage.model_validate_json(path.read_text(encoding="utf-8"))
    pkg = record_decision(pkg, req.decision, req.reviewer, req.note)
    path.write_text(pkg.model_dump_json(indent=2), encoding="utf-8")
    return {
        "status": pkg.status,
        "executed": pkg.executed,
        "message": "Decision recorded. No remediation was executed.",
        "approval_package": pkg.model_dump(),
    }
