"""Keep graph digests stable through UTF-8 on hosts with a different locale."""

import io
import json
import sys

from graybench import upstream_graph_process
from graybench.graph_anchors import PublicAnchorRegistry
from graybench.graph_delta import DeltaGraphArena
from graybench.graph_limits import GraphLimits, transport_record
from graybench.graph_wire import GraphArena
from graybench.identity import canonical


def test_trusted_bridge_reads_utf8_even_with_non_utf8_stdio(tmp_path, monkeypatch, capsys):
    session = "utf8-bridge"
    limits = GraphLimits()
    anchors = PublicAnchorRegistry.capture()
    judge, candidate = (
        DeltaGraphArena(
            GraphArena(side=side, session=session, limits=limits, anchors=anchors),
            wire_limit=limits.message_bytes,
        )
        for side in ("judge", "candidate")
    )
    request = judge.snapshot({"args": (), "kwargs": {}}, sequence=1)
    roots = candidate.commit(candidate.prepare(request, sequence=1))
    result = candidate.snapshot({**roots, "result": "θ", "exception_args": None}, sequence=1)
    response = canonical(
        {
            "sequence": 1,
            "outcome": "returned",
            "response": {"protocol": 4, "sequence": 1, "exception": None, "graph": result},
        }
    )
    assert "θ".encode() in response

    task = tmp_path / "task.json"
    task.write_text(
        json.dumps(
            {
                "graph_session": session,
                "graph_limits": limits.record(),
                "graph_transport": transport_record("delta-v1", limits.message_bytes),
                "test": "def check(candidate):\n    assert candidate() == '\u03b8'\n",
                "entry_point": "answer",
                "prefix": "",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(upstream_graph_process, "Path", lambda _: task)
    monkeypatch.setattr(
        sys, "stdin", io.TextIOWrapper(io.BytesIO(response + b"\n"), encoding="cp1252")
    )
    upstream_graph_process.main()
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert len(events) == 2
    assert events[-1]["outcome"] == "pass", events[-1]
