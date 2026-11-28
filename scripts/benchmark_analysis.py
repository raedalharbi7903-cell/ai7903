"""Measure synthetic local service latency; not a production SLO or market result."""

import argparse
import hashlib
import json
import platform
import sys
from datetime import UTC, datetime, timedelta
from math import ceil, isfinite
from pathlib import Path
from statistics import median
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.analysis.engines import default_engines  # noqa: E402
from app.analysis.models import AnalysisInput, AnalysisResult  # noqa: E402
from app.analysis.service import AnalysisService  # noqa: E402

DEFAULT_AS_OF = datetime(2026, 6, 1, tzinfo=UTC)
FRAMES = (("htf", "4h", 240), ("itf", "1h", 60), ("ltf", "15m", 15))


def _candles(size: int, end: datetime, minutes: int, phase: int) -> list[dict]:
    candles = []
    for index in range(size):
        # Integer-generated binary fractions avoid platform-specific trig results.
        price = 100 + (index * 3 + ((index + phase) % 17) * 13) / 128
        candles.append(
            {
                "timestamp": end - timedelta(minutes=minutes * (size - 1 - index)),
                "open": price,
                "high": price + 1,
                "low": price - 1,
                "close": price + 0.25,
                "volume": 100 + (index + phase) % 19,
                "complete": True,
            }
        )
    return candles


def fixture(
    size: int, *, as_of: datetime = DEFAULT_AS_OF, auxiliary: bool = False
) -> AnalysisInput:
    if type(size) is not int or not 32 <= size <= 1024:
        raise ValueError("Synthetic size must be between 32 and 1024")
    if as_of.utcoffset() is None:
        raise ValueError("An explicit timezone-aware decision time is required")
    if type(auxiliary) is not bool:
        raise ValueError("An explicit auxiliary-data flag is required")
    end = as_of.astimezone(UTC)
    base = {
        "instrument": "SYNTHETIC-USDT",
        "market": "crypto",
        "fixture": True,
        "provider": "synthetic-benchmark",
        "source_timestamp": end,
    }
    metadata: dict = {"decision_timestamp": end}
    if auxiliary:
        metadata.update(
            {
                "timeframes": {
                    role: {
                        **base,
                        "timeframe": timeframe,
                        "candles": _candles(size, end, minutes, len(role) + minutes),
                    }
                    for role, timeframe, minutes in FRAMES
                },
                "benchmark_candles": _candles(size, end, 60, 5),
                "benchmark_provider": "synthetic-benchmark-reference",
            }
        )
    return AnalysisInput(
        data={**base, "timeframe": "1h", "candles": _candles(size, end, 60, 0)},
        metadata=metadata,
    )


def workload_fingerprint(request: AnalysisInput) -> str:
    raw = json.dumps(
        request.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def attest(
    result: AnalysisResult, size: int, auxiliary: bool, engine_order: tuple[str, ...]
) -> dict:
    outputs = {output.engine_name: output for output in result.outputs}
    if (
        tuple(output.engine_name for output in result.outputs) != engine_order
        or any(output.status == "failed" for output in result.outputs)
        or result.decision == "insufficient_data"
        or (result.decision in {"buy", "sell"} and result.validation != "pass")
    ):
        raise RuntimeError("Benchmark did not execute a validated production pipeline")
    data = outputs["data"]
    validation = outputs["validation"]
    if (
        data.status != "completed"
        or data.data.get("fixture") is not True
        or data.data.get("freshness") != "fresh"
        or data.data.get("candles") != size
        or validation.status != "completed"
        or validation.data.get("validation") != result.validation
    ):
        raise RuntimeError("Benchmark did not process the expected synthetic data")
    mtf = outputs["multi_timeframe"]
    correlation = outputs["correlation"]
    alignment = mtf.data.get("alignment")
    if auxiliary:
        if (
            mtf.status != "completed"
            or alignment not in {"aligned", "conflict"}
            or set(mtf.data.get("timeframes", {})) != {role for role, _, _ in FRAMES}
            or correlation.status != "completed"
            or correlation.data.get("sample_size") != size
        ):
            raise RuntimeError("Benchmark did not execute its auxiliary workload")
    elif (
        alignment != "unavailable"
        or correlation.status != "degraded"
        or result.decision in {"buy", "sell"}
    ):
        raise RuntimeError("The missing-auxiliary benchmark did not degrade safely")
    return {
        "engine_statuses": {
            name: output.status.value for name, output in outputs.items()
        },
        "mtf_alignment": alignment,
        "correlation_observations": correlation.data.get("sample_size", 0),
        "decision": result.decision.value,
        "validation": result.validation.value,
        "validation_reasons": validation.data.get("reasons", []),
    }


def measure(
    size: int, samples: int, *, as_of: datetime = DEFAULT_AS_OF, auxiliary: bool = False
) -> dict:
    if type(samples) is not int or not 2 <= samples <= 1000:
        raise ValueError("Samples must be between 2 and 1000")
    service = AnalysisService()
    request = fixture(size, as_of=as_of, auxiliary=auxiliary)
    fingerprint = workload_fingerprint(request)
    engine_order = tuple(engine.name for engine in default_engines())
    # One explicit warm-up: validate it, but exclude it from measurements.
    detected = attest(service.analyze(request), size, auxiliary, engine_order)
    durations = []
    for _ in range(samples):
        start = perf_counter()
        result = service.analyze(request)
        elapsed = (perf_counter() - start) * 1000
        if not isfinite(elapsed) or elapsed < 0:
            raise RuntimeError("Invalid benchmark timing")
        if attest(result, size, auxiliary, engine_order) != detected:
            raise RuntimeError("Benchmark workload produced inconsistent execution")
        durations.append(elapsed)
    if workload_fingerprint(request) != fingerprint:
        raise RuntimeError("Benchmark workload mutated during measurement")
    ordered = sorted(durations)
    return {
        "workload": "with_auxiliary" if auxiliary else "primary_only",
        "workload_sha256": fingerprint,
        "decision_timestamp": request.metadata["decision_timestamp"].isoformat(),
        "executed": detected,
        "candles": size,
        "samples": samples,
        "p50_ms": median(ordered),
        "p95_ms": ordered[ceil(samples * 0.95) - 1],
        "max_ms": max(ordered),
        "durations_ms": durations,
    }


def _parse_as_of(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("Expected ISO 8601 datetime") from error
    if parsed.utcoffset() is None:
        raise argparse.ArgumentTypeError("Decision time must have a timezone offset")
    return parsed.astimezone(UTC)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--samples", type=int, default=20)
    parser.add_argument("--as-of", type=_parse_as_of, default=DEFAULT_AS_OF)
    args = parser.parse_args()
    if not 2 <= args.samples <= 1000:
        parser.error("--samples must be between 2 and 1000")
    results = [
        measure(size, args.samples, as_of=args.as_of, auxiliary=auxiliary)
        for size in (32, 256, 1024)
        for auxiliary in (False, True)
    ]
    report = ROOT / ".verification" / "latency-baseline.json"
    report.parent.mkdir(exist_ok=True)
    report.write_text(
        json.dumps(
            {
                "schema_version": "2.0",
                "recorded_at": datetime.now(UTC).isoformat(),
                "runtime": {
                    "python": platform.python_version(),
                    "platform": platform.system(),
                    "architecture": platform.machine(),
                },
                "scope": "warm sequential in-process synthetic AnalysisService",
                "excluded": ["HTTP", "database", "external providers", "concurrency"],
                "percentiles": {"p50": "median", "p95": "nearest_rank"},
                "production_slo_verified": False,
                "results": results,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    for item in results:
        print(
            f"{item['workload']} / {item['candles']} primary candles: "
            f"p50={item['p50_ms']:.3f}ms, "
            f"p95={item['p95_ms']:.3f}ms, max={item['max_ms']:.3f}ms"
        )


if __name__ == "__main__":
    main()
