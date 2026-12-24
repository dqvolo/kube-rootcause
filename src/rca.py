"""Root cause agent for a simulated orders pipeline.
  python rca.py run [rename|nulls]   # load a batch, optionally with a fault
  python rca.py investigate          # detect, diagnose, ask a human
"""
import json
import operator
import os
import random
import sqlite3
import sys
from pathlib import Path
from typing import Annotated, TypedDict

from langchain_core.messages import HumanMessage, ToolMessage
from langchain_core.tools import tool
from langchain_groq import ChatGroq
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

import llm

DATA = Path(__file__).parent / "rca_data"
DB, SOURCE, LOG = DATA / "warehouse.db", DATA / "source.json", DATA / "pipeline.log"
COLS = ["order_id", "customer_id", "amount"]


# ---------- the platform being watched (the only code that writes) ----------
def run_pipeline(fault=None):
    DATA.mkdir(exist_ok=True)
    rows = [{"order_id": i, "customer_id": random.randint(1, 50),
             "amount": random.randint(100, 999)} for i in range(100)]
    if fault == "rename":
        for r in rows: r["cust_id"] = r.pop("customer_id")
    if fault == "nulls":
        for r in rows[:60]: r["amount"] = None
    SOURCE.write_text(json.dumps(rows))
    con = sqlite3.connect(DB)
    con.execute("create table if not exists orders(batch int, order_id int, customer_id int, amount int)")
    con.execute("create table if not exists runs(batch integer primary key, status text, loaded int)")
    batch = con.execute("insert into runs(status, loaded) values('running', 0)").lastrowid
    try:
        con.executemany("insert into orders values(?,?,?,?)", [(batch, *(r[c] for c in COLS)) for r in rows])
        status, loaded, msg = "success", len(rows), f"INFO batch {batch} loaded {len(rows)} rows"
    except KeyError as e:
        con.execute("delete from orders where batch=?", (batch,))
        status, loaded, msg = "failed", 0, f"ERROR batch {batch} load failed: KeyError {e}"
    con.execute("update runs set status=?, loaded=? where batch=?", (status, loaded, batch))
    con.commit(); con.close()
    with LOG.open("a") as f: f.write(msg + "\n")
    print(msg)


# ---------- read-only access ----------
def query(sql):
    con = sqlite3.connect(DB.resolve().as_uri() + "?mode=ro", uri=True)
    try: return con.execute(sql).fetchall()
    finally: con.close()


@tool
def read_pipeline_log() -> str:
    """Last 15 lines of the pipeline log."""
    return "\n".join(LOG.read_text().splitlines()[-15:])

@tool
def compare_columns() -> str:
    """Columns in the latest source batch vs columns in the warehouse table."""
    return f"source: {list(json.loads(SOURCE.read_text())[0])}; warehouse expects: {COLS}"

@tool
def batch_stats() -> str:
    """Status, rows loaded and null counts for the last 5 batches."""
    return str(query(
        "select r.batch, r.status, r.loaded, sum(o.order_id is not null and o.customer_id is null) null_customer,"
        " sum(o.order_id is not null and o.amount is null) null_amount"
        " from runs r left join orders o using(batch) group by r.batch order by r.batch desc limit 5"))

@tool
def source_nulls() -> str:
    """Null count per column in the latest source batch."""
    rows = json.loads(SOURCE.read_text())
    return f"{len(rows)} rows; " + str({c: sum(r[c] is None for r in rows) for c in rows[0]})


def detect():
    batch, status, loaded = query("select * from runs order by batch desc limit 1")[0]
    if status != "success" or loaded == 0:
        return f"Batch {batch}: status={status}, rows loaded={loaded}"
    for col in ("customer_id", "amount"):
        n = query(f"select count(*) from orders where batch={batch} and {col} is null")[0][0]
        if n / loaded > 0.1:
            return f"Batch {batch}: {n / loaded:.0%} of {col} is null"


# ---------- agent ----------
class State(TypedDict):
    signal: str
    feedback: str
    evidence: Annotated[list, operator.add]
    report: dict
    rounds: int
    action: str


def investigator(name, focus, tools):
    def node(state):
        fast = ChatGroq(model="openai/gpt-oss-120b", temperature=0) if os.getenv("GROQ_API_KEY") else llm.get_llm()
        model = fast.bind_tools(tools)
        print(name, "investigator uses", type(fast).__name__)
        msgs = [HumanMessage(f"You investigate a data pipeline anomaly, focusing on {focus}. "
                             f"Call tools to gather evidence.\nSignal: {state['signal']}\n{state['feedback']}")]
        found = []
        for _ in range(4):
            reply = model.invoke(msgs)
            msgs.append(reply)
            if not reply.tool_calls:
                break
            for call in reply.tool_calls:
                out = {t.name: t for t in tools}[call["name"]].invoke(call["args"])
                msgs.append(ToolMessage(out, tool_call_id=call["id"]))
                found.append(f"{name}/{call['name']}: {out}")  # recorded by code, not by the model
        return {"evidence": found}
    return node


def diagnose(state):
    evidence = list(dict.fromkeys(state["evidence"]))
    numbered = "\n".join(f"[{i}] {e}" for i, e in enumerate(evidence))
    text = llm.get_llm().invoke(
        f"Signal: {state['signal']}\n{state['feedback']}\nEvidence:\n{numbered}\n\n"
        'Reply with JSON only: {"what": str, "where": str, "why": str, "confidence": 0 to 1, '
        '"evidence_ids": [int]}. Use only the evidence. where = the pipeline stage and column (source batch, load step or warehouse), never a tool name. why = the earliest cause the evidence proves; if the deeper cause is unknown, say so and keep confidence at 0.85 or below.').text
    try:
        r = json.loads(text[text.index("{"):text.rindex("}") + 1])
        cited = [evidence[i] for i in r.pop("evidence_ids") if 0 <= i < len(evidence)]
        r["confidence"] = float(r["confidence"]) if cited else 0.0  # no evidence, no confidence
        r["evidence"] = cited
    except (ValueError, KeyError, TypeError):
        r = {"what": "unparseable model reply", "confidence": 0.0, "evidence": []}
    return {"report": r, "rounds": state["rounds"] + 1}


def review(state):
    answer = interrupt(state["report"]).strip()
    if answer.lower() == "approve":
        return {"action": "done"}
    return {"action": "retry", "feedback": f"Reviewer guidance: {answer}", "rounds": 0}


def build_graph():
    g = StateGraph(State)
    g.add_node("logs", investigator("logs", "logs and run history", [read_pipeline_log, batch_stats]))
    g.add_node("data", investigator("data", "schema and data quality", [compare_columns, source_nulls, batch_stats]))
    g.add_node("start", lambda s: {})
    g.add_node("diagnose", diagnose)
    g.add_node("review", review)
    g.add_edge(START, "start")
    g.add_edge("start", "logs"); g.add_edge("start", "data")
    g.add_edge(["logs", "data"], "diagnose")
    g.add_conditional_edges("diagnose", lambda s: "start" if s["report"]["confidence"] < 0.75 and s["rounds"] < 3 else "review")
    g.add_conditional_edges("review", lambda s: END if s["action"] == "done" else "start")
    return g.compile(checkpointer=MemorySaver())


def investigate():
    signal = detect() if DB.exists() else sys.exit("Run the pipeline first: python rca.py run")
    if not signal:
        return print("No anomaly detected.")
    print("DETECTED:", signal)
    graph, cfg = build_graph(), {"configurable": {"thread_id": "1"}}
    graph.invoke({"signal": signal, "feedback": "", "evidence": [], "report": {}, "rounds": 0, "action": ""}, cfg)
    while graph.get_state(cfg).next:
        print(json.dumps(graph.get_state(cfg).values["report"], indent=2))
        graph.invoke(Command(resume=input("approve, or give feedback: ")), cfg)
    print("Diagnosis approved.")


if __name__ == "__main__":
    cmd, *args = sys.argv[1:] or ["investigate"]
    run_pipeline(*args) if cmd == "run" else investigate()
