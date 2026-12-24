import sqlite3
import sys
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))
import rca


class Fake:
    def bind_tools(self, tools):
        self.tools = tools
        return self
    def invoke(self, x):
        if isinstance(x, str):
            return AIMessage('{"what":"w","where":"x","why":"y","confidence":0.9,"evidence_ids":[0]}')
        if len(x) > 1:
            return AIMessage("done")
        return AIMessage("", tool_calls=[{"name": self.tools[0].name, "args": {}, "id": "1"}])


@pytest.mark.parametrize("fault,expected", [(None, None), ("rename", "failed"), ("nulls", "amount is null")])
def test_detect_and_diagnose(tmp_path, monkeypatch, fault, expected):
    for name in ("DB", "SOURCE", "LOG"):
        monkeypatch.setattr(rca, name, tmp_path / name)
    monkeypatch.setattr(rca, "DATA", tmp_path)
    monkeypatch.setattr(rca.llm, "get_llm", Fake)
    rca.run_pipeline()
    rca.run_pipeline(fault)
    signal = rca.detect()
    with pytest.raises(sqlite3.OperationalError):
        rca.query("delete from orders")
    if not expected:
        assert signal is None
        return
    assert expected in signal
    out = rca.build_graph().invoke(
        {"signal": signal, "feedback": "", "evidence": [], "report": {}, "rounds": 0, "action": ""},
        {"configurable": {"thread_id": "1"}})
    assert out["report"]["evidence"]
