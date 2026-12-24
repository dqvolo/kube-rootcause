"""Generate all 10 ShopStream scenarios, run k8s-copilot on each, and write EVAL_SUMMARY.md."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from k8s_copilot.agent import AgentConfig, run, write_outputs
from k8s_copilot.security import contains_secret
from simlab.scenarios import SCENARIOS, generate_all


def main() -> int:
    scen_dir = ROOT / "examples" / "scenarios"
    out_dir = ROOT / "examples" / "generated_outputs"
    extra_pb = str(ROOT / "examples" / "extra_playbooks")

    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    generate_all(scen_dir)

    rows = []
    leaks = 0
    runs = [(name, [], name) for name in SCENARIOS]
    runs.append(("10_unseen_disk_exhaustion", [extra_pb], "10_unseen_disk_exhaustion_with_playbook"))

    for scen_name, pb_dirs, label in runs:
        cfg = AgentConfig(playbook_dirs=pb_dirs, llm_mode="none")
        results = run(str(scen_dir / scen_name), cfg=cfg)
        res = results[0]
        dest = write_outputs(res, out_dir / label)
        for f in dest.iterdir():
            if contains_secret(f.read_text(encoding="utf-8")):
                leaks += 1
                print(f"SECRET LEAK in {f}", file=sys.stderr)
        d, u = res.diagnosis, res.diagnosis.usage
        rows.append((
            label,
            d.verdict,
            d.failure_class,
            d.severity.level,
            f"{d.confidence:.2f}",
            d.root_cause_component or "-",
            d.root_cause_change or "-",
            str(u.tool_calls),
            f"{u.investigation_seconds:.3f}s",
            f"{u.cpu_seconds:.3f}s",
            f"{u.peak_memory_mb:.2f} MB",
            str(len(d.security_findings)),
        ))

    header = (
        "# k8s-copilot Evaluation Summary (Offline Mode)\n\n"
        "All runs used `--llm none` (0 model invocations, 0 tokens, 0 external API calls). "
        "See `docs/USAGE_DECLARATION.md` for optional LLM mode details.\n\n"
        "| Scenario | Verdict | Failure Class | Sev | Conf | Root Comp | Change | Tools | Wall | CPU | Peak Mem | Sec Flags |\n"
        "|---|---|---|---|---|---|---|---|---|---|---|---|\n"
    )
    body = "\n".join("| " + " | ".join(r) + " |" for r in rows) + "\n"
    footer = f"\n**Secrets leaked across all generated outputs:** {leaks}\n"
    summary = header + body + footer
    (out_dir / "EVAL_SUMMARY.md").write_text(summary, encoding="utf-8")
    print(summary)
    return 1 if leaks else 0


if __name__ == "__main__":
    raise SystemExit(main())
