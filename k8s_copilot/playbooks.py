"""Failure-class playbooks: data-driven investigation strategies.

A playbook is a JSON file (no code). It declares:
  signatures : regexes that recognise the failure class in observed errors (named groups are captured)
  verify     : read-only tool calls that CONFIRM or REFUTE the hypothesis, with regexes over what the
               tool returns (support/refute weights). Nothing here contains an incident-specific answer.
  remediation: strategy + generic risk/validation/rollback text used at Level 2.

ADDING A NEW FAILURE CLASS = dropping a new *.json file in k8s_copilot/playbooks/ or in a directory passed
with --playbooks / K8S_COPILOT_PLAYBOOKS. No Python change is needed. See docs/TECHNICAL_DESIGN.md.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

BUILTIN_DIR = Path(__file__).parent / "playbooks"
_REQUIRED = {"id", "failure_class", "signatures", "verify", "statement", "root_cause_template", "remediation"}
_VAR = re.compile(r"<<(\w+)>>")


class Playbook:
    def __init__(self, data: dict[str, Any], path: str = ""):
        missing = _REQUIRED - set(data)
        if missing:
            raise ValueError(f"playbook {path or data.get('id')} is missing keys: {sorted(missing)}")
        self.data, self.path = data, path
        self.id: str = data["id"]
        self.failure_class: str = data["failure_class"]
        self.title: str = data.get("title", self.id)
        self.signatures = [(re.compile(s["regex"]), float(s.get("weight", 0.3))) for s in data["signatures"]]
        self.verify: list[dict] = data["verify"]
        self.statement: str = data["statement"]
        self.root_cause_template: str = data["root_cause_template"]
        self.remediation: dict = data["remediation"]

    @property
    def is_generic(self) -> bool:
        return self.id == "generic"


def fill(template: str, variables: dict[str, Any], escape: bool = False) -> str:
    """Replace <<var>> placeholders. Missing variables raise KeyError (caller decides to skip the step)."""
    def rep(m):
        v = variables[m.group(1)]
        return re.escape(str(v)) if escape else str(v)
    return _VAR.sub(rep, template)


def fill_safe(template: str, variables: dict[str, Any]) -> str:
    """Like fill() but unknown placeholders become '?' (used for human-readable statements)."""
    return _VAR.sub(lambda m: str(variables.get(m.group(1), "?")), template)


def placeholders(template: str) -> set[str]:
    return set(_VAR.findall(template))


def load_playbooks(extra_dirs: list[str] | None = None) -> dict[str, Playbook]:
    dirs = [BUILTIN_DIR]
    env = os.environ.get("K8S_COPILOT_PLAYBOOKS")
    for d in (extra_dirs or []) + ([env] if env else []):
        if d:
            dirs.append(Path(d))
    out: dict[str, Playbook] = {}
    for d in dirs:
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.json")):
            with open(f, "r", encoding="utf-8") as fh:
                pb = Playbook(json.load(fh), str(f))
            out[pb.id] = pb
    return out
