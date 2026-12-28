import json
import logging
import time

from fastapi import FastAPI, Request, Response
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

from app.config import settings
from app.database import engine

log = logging.getLogger("inventory")

REQUESTS = Counter("http_requests_total", "Number of requests", ["method", "path", "status"])
DURATION = Histogram("http_request_duration_seconds", "Request duration", ["method", "path"])
FAILED_LOGINS = Counter("failed_logins_total", "Number of failed logins")


class JsonFormatter(logging.Formatter):
    """Write each log as one JSON line with the trace id of its request."""

    def format(self, record):
        line = {
            "time": self.formatTime(record),
            "level": record.levelname,
            "message": record.getMessage(),
            "trace_id": format(trace.get_current_span().get_span_context().trace_id, "032x"),
        }
        line.update(getattr(record, "data", {}))
        if record.exc_info:
            line["error"] = self.formatException(record.exc_info)
        return json.dumps(line, ensure_ascii=False)


def setup_logs():
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False


def setup_traces(app: FastAPI):
    provider = TracerProvider(resource=Resource.create({"service.name": "server-inventory"}))
    if settings.otlp_endpoint:
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(settings.otlp_endpoint)))
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app, excluded_urls="/metrics,/health")
    SQLAlchemyInstrumentor().instrument(engine=engine.sync_engine)


def stop_traces():
    """Send the last traces before the app stops."""
    trace.get_tracer_provider().shutdown()


async def watch_requests(request: Request, call_next):
    """Record a log line and metrics for every request."""
    start = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    except Exception:
        log.exception("request crashed")
        raise
    finally:
        seconds = time.perf_counter() - start
        route = request.scope.get("route")
        # The route template keeps /servers/1 and /servers/2 in one metric.
        path = getattr(route, "path", "unknown")
        REQUESTS.labels(request.method, path, status).inc()
        DURATION.labels(request.method, path).observe(seconds)
        data = {"method": request.method, "path": path, "status": status, "ms": round(seconds * 1000, 1)}
        log.info("request", extra={"data": data})


async def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


def setup_telemetry(app: FastAPI):
    setup_logs()
    app.middleware("http")(watch_requests)
    app.add_api_route("/metrics", metrics, include_in_schema=False)
    setup_traces(app)
