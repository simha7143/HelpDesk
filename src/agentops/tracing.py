"""OpenTelemetry tracing with GenAI-style attributes.

* Every span goes to a JSONL file (reports/traces/<config>.jsonl) - works offline.
* If LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY are set, spans are ALSO sent to Langfuse over OTLP/HTTP
  (endpoint <LANGFUSE_HOST>/api/public/otel). Any other backend: set OTEL_EXPORTER_OTLP_ENDPOINT.
* Timestamps come from the virtual Clock, so durations are the modelled latencies.
"""
from __future__ import annotations

import base64
import json
import os
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.trace import Status, StatusCode

from .clock import Clock


class JsonlExporter(SpanExporter):
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._f = open(self.path, "w", encoding="utf-8")

    def export(self, spans) -> SpanExportResult:
        for s in spans:
            self._f.write(json.dumps({
                "trace_id": format(s.context.trace_id, "032x"),
                "span_id": format(s.context.span_id, "016x"),
                "parent_id": format(s.parent.span_id, "016x") if s.parent else None,
                "name": s.name,
                "start_ns": s.start_time, "end_ns": s.end_time,
                "duration_ms": round((s.end_time - s.start_time) / 1e6, 3),
                "status": s.status.status_code.name,
                "attributes": dict(s.attributes or {}),
            }) + "\n")
        self._f.flush()
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        self._f.close()


def _otlp_processor():
    """Optional real backend. Not exercised by the offline tests."""
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

    pk, sk = os.getenv("LANGFUSE_PUBLIC_KEY"), os.getenv("LANGFUSE_SECRET_KEY")
    if pk and sk:
        host = os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com").rstrip("/")
        auth = base64.b64encode(f"{pk}:{sk}".encode()).decode()
        return BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{host}/api/public/otel/v1/traces",
                                                   headers={"Authorization": f"Basic {auth}"}))
    if os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
        return BatchSpanProcessor(OTLPSpanExporter())
    return None


class Tracing:
    def __init__(self, clock: Clock, jsonl_path: str | Path | None = None, service: str = "helpdesk-agent", otlp: bool = True):
        self.clock = clock
        self.provider = TracerProvider(resource=Resource.create({"service.name": service}))
        self.exporter = JsonlExporter(jsonl_path) if jsonl_path else None
        if self.exporter:
            self.provider.add_span_processor(SimpleSpanProcessor(self.exporter))
        extra = _otlp_processor() if otlp else None
        if extra:
            self.provider.add_span_processor(extra)
        self.tracer = self.provider.get_tracer("agentops")

    @contextmanager
    def span(self, name: str, **attrs) -> Iterator[trace.Span]:
        s = self.tracer.start_span(name, start_time=self.clock.now_ns(),
                                   attributes={k: v for k, v in attrs.items() if v is not None})
        with trace.use_span(s, end_on_exit=False):
            try:
                yield s
            except Exception as exc:
                s.set_status(Status(StatusCode.ERROR, type(exc).__name__))
                raise
            finally:
                s.end(end_time=self.clock.now_ns())

    def close(self) -> None:
        self.provider.force_flush()
        self.provider.shutdown()
