"""OpenTelemetry tracing.

Every query produces one trace: agent.run -> planner / executor / tool.* / llm.* / critic spans.
Spans always go to a local SQLite store that powers the in-app Trace dashboard. If
OTEL_EXPORTER_OTLP_ENDPOINT is set (e.g. http://localhost:4318 for Jaeger, or a Langfuse OTLP URL)
they are also exported over OTLP/HTTP, so the same traces appear in Jaeger / Langfuse.
"""
import json
from pathlib import Path
import sqlite3
from threading import Lock

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor, SpanExporter, SpanExportResult

_store = None


class SQLiteSpanStore(SpanExporter):
    def __init__(self, path):
        self.lock = Lock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE IF NOT EXISTS spans (span_id TEXT PRIMARY KEY, trace_id TEXT, parent_id TEXT,
            name TEXT, start_ns INTEGER, end_ns INTEGER, status TEXT, attributes TEXT, events TEXT)""")
        self.db.execute("CREATE INDEX IF NOT EXISTS spans_trace ON spans(trace_id)")
        self.db.commit()

    def export(self, spans):
        rows = []
        for s in spans:
            rows.append((format(s.context.span_id, "016x"), format(s.context.trace_id, "032x"),
                         format(s.parent.span_id, "016x") if s.parent else None, s.name, s.start_time, s.end_time,
                         s.status.status_code.name, json.dumps(dict(s.attributes or {}), default=str),
                         json.dumps([{"name": e.name, "ts": e.timestamp, "attributes": dict(e.attributes or {})} for e in s.events], default=str)))
        with self.lock:
            self.db.executemany("INSERT OR REPLACE INTO spans VALUES (?,?,?,?,?,?,?,?,?)", rows)
            self.db.commit()
        return SpanExportResult.SUCCESS

    def shutdown(self):
        pass

    def list_traces(self, limit=50):
        with self.lock:
            rows = self.db.execute("""SELECT trace_id, name, start_ns, end_ns, status, attributes FROM spans
                WHERE parent_id IS NULL AND name='agent.run' ORDER BY start_ns DESC LIMIT ?""", (limit,)).fetchall()
            counts = dict(self.db.execute("SELECT trace_id, COUNT(*) FROM spans GROUP BY trace_id").fetchall())
        out = []
        for r in rows:
            attrs = json.loads(r["attributes"])
            out.append({"trace_id": r["trace_id"], "start_ns": r["start_ns"], "duration_ms": (r["end_ns"] - r["start_ns"]) / 1e6,
                        "status": r["status"], "spans": counts.get(r["trace_id"], 0),
                        "question": attrs.get("question", ""), "intent": attrs.get("agent.intent", ""),
                        "tool_calls": attrs.get("agent.tool_calls", 0), "tokens": attrs.get("agent.tokens", 0),
                        "outcome": attrs.get("agent.status", ""), "cached": attrs.get("cache.hit", False)})
        return out

    def is_empty(self):
        with self.lock:
            return self.db.execute("SELECT COUNT(*) FROM spans").fetchone()[0] == 0

    def import_export(self, path):
        """Load recorded executions from a trace export (deliverables/week-4/traces_export.json), so a fresh
        install shows real traces on the dashboard before anyone has asked a question."""
        rows = []
        for t in json.loads(Path(path).read_text(encoding="utf-8")):
            for s in t["spans"]:
                rows.append((s["span_id"], t["summary"]["trace_id"], s["parent_id"], s["name"], s["start_ns"], s["end_ns"], s["status"],
                             json.dumps(s["attributes"], default=str), json.dumps(s["events"], default=str)))
        with self.lock:
            self.db.executemany("INSERT OR IGNORE INTO spans VALUES (?,?,?,?,?,?,?,?,?)", rows)
            self.db.commit()
        return len(rows)

    def get_trace(self, trace_id):
        with self.lock:
            rows = self.db.execute("SELECT * FROM spans WHERE trace_id=? ORDER BY start_ns", (trace_id,)).fetchall()
        return [{"span_id": r["span_id"], "parent_id": r["parent_id"], "name": r["name"], "start_ns": r["start_ns"],
                 "end_ns": r["end_ns"], "status": r["status"], "attributes": json.loads(r["attributes"]),
                 "events": json.loads(r["events"])} for r in rows]


def setup_tracing(settings):
    global _store
    if _store is not None:
        return _store
    provider = TracerProvider(resource=Resource.create({"service.name": "banking-help-desk"}))
    _store = SQLiteSpanStore(settings.state_dir / "traces.db")
    recorded = Path(__file__).resolve().parent.parent / "deliverables" / "week-4" / "traces_export.json"
    if _store.is_empty() and recorded.exists():
        try:
            _store.import_export(recorded)
        except (ValueError, KeyError, OSError):
            pass
    provider.add_span_processor(SimpleSpanProcessor(_store))
    if settings.otlp_endpoint:
        try:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

            provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=settings.otlp_endpoint.rstrip("/") + "/v1/traces")))
        except ImportError:
            pass
    trace.set_tracer_provider(provider)
    return _store
