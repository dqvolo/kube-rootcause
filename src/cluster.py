"""Read-only root cause agent for a real kind/minikube cluster.  Run: python cluster.py"""
import json
import re
import subprocess

from langchain_core.tools import tool
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

import rca


def kubectl(*args):
    assert args[0] in ("get", "describe", "logs"), "read-only"
    p = subprocess.run(["kubectl", *args, "--request-timeout=20s"], capture_output=True,  # noqa: PLW1510
                       text=True, encoding="utf-8", errors="replace")
    return (p.stdout or p.stderr)[-4000:]


def safe(*names):
    return all(re.fullmatch(r"[a-z0-9][a-z0-9.-]*", n) for n in names)


@tool
def describe_pod(namespace: str, pod: str) -> str:
    """Details, container states and events of one pod."""
    return kubectl("describe", "pod", pod, "-n", namespace) if safe(namespace, pod) else "invalid name"

@tool
def pod_logs(namespace: str, pod: str, previous: bool = False) -> str:
    """Recent logs of a pod. previous=true shows the crashed container."""
    if not safe(namespace, pod):
        return "invalid name"
    return kubectl("logs", pod, "-n", namespace, "--tail=40", *(["--previous"] if previous else []))

@tool
def cluster_events() -> str:
    """Recent warning events across the cluster."""
    return kubectl("get", "events", "-A", "--field-selector=type=Warning", "--sort-by=.lastTimestamp")

@tool
def node_status() -> str:
    """Status of every node."""
    return kubectl("get", "nodes", "-o", "wide")


def detect():
    def items(kind):
        out = subprocess.run(["kubectl", "get", kind, "-A", "-o", "json"], capture_output=True, check=True)
        return json.loads(out.stdout)["items"]

    problems = []
    for n in items("nodes"):
        if not any(c["type"] == "Ready" and c["status"] == "True" for c in n["status"]["conditions"]):
            problems.append(f"node {n['metadata']['name']} is not Ready")
    for p in items("pods"):
        if p["status"].get("phase") == "Succeeded":
            continue
        statuses = p["status"].get("containerStatuses", [])
        crashed = p["metadata"]["namespace"] != "kube-system" and any(
            c.get("lastState", {}).get("terminated", {}).get("exitCode") for c in statuses)
        if crashed or not statuses or not all(c["ready"] for c in statuses):
            waiting = [c["state"]["waiting"].get("reason") for c in statuses if "waiting" in c.get("state", {})]
            reason = ", ".join(filter(None, waiting)) or p["status"].get("phase")
            problems.append(f"pod {p['metadata']['namespace']}/{p['metadata']['name']}: {reason}")
    return "; ".join(problems[:5])


def build_graph():
    g = StateGraph(rca.State)
    g.add_node("start", lambda s: {})
    g.add_node("workload", rca.investigator("workload", "the failing pods", [describe_pod, pod_logs]))
    g.add_node("infra", rca.investigator("infra", "nodes and cluster events", [node_status, cluster_events]))
    g.add_node("diagnose", rca.diagnose)
    g.add_node("review", rca.review)
    g.add_edge(START, "start")
    g.add_edge("start", "workload"); g.add_edge("start", "infra")
    g.add_edge(["workload", "infra"], "diagnose")
    g.add_conditional_edges("diagnose", lambda s: "start" if s["report"]["confidence"] < 0.75 and s["rounds"] < 3 else "review")
    g.add_conditional_edges("review", lambda s: END if s["action"] == "done" else "start")
    return g.compile(checkpointer=MemorySaver())


def main():
    problems = detect()
    if not problems:
        return print("Cluster looks healthy.")
    print("DETECTED:", problems)
    signal = f"Kubernetes cluster problems: {problems}. In the answer, where = namespace/pod or node."
    graph, cfg = build_graph(), {"configurable": {"thread_id": "1"}}
    graph.invoke({"signal": signal, "feedback": "", "evidence": [], "report": {}, "rounds": 0, "action": ""}, cfg)
    while graph.get_state(cfg).next:
        print(json.dumps(graph.get_state(cfg).values["report"], indent=2))
        graph.invoke(Command(resume=input("approve, or give feedback: ")), cfg)
    print("Diagnosis approved.")


if __name__ == "__main__":
    main()
