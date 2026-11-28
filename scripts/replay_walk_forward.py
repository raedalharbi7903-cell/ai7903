"""Run a bounded synthetic Research Lab replay over the production evaluator."""

import argparse
import hashlib
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from typing import Literal

from benchmark_analysis import fixture

from app.analysis.backtesting import BacktestConfig
from app.analysis.models import Candle, MarketData
from app.analysis.walk_forward import WalkForwardConfig, WalkForwardEvaluator

ROOT = Path(__file__).resolve().parents[1]
PRIMARY_COUNT = 32
FRAME_COUNT = 128
EXECUTION = BacktestConfig(
    strategy_version="synthetic-replay-fixed-v1",
    parameter_version="synthetic-replay-fixed-v1",
    fee_rate=0.0,
    slippage_rate=0.0,
)


def replay(window: Literal["expanding", "rolling"]) -> dict:
    # A longer auxiliary fixture lets the short replay start with LTF history.
    source = fixture(FRAME_COUNT, auxiliary=True)
    candles = [
        Candle.model_validate(item) for item in source.data["candles"][-PRIMARY_COUNT:]
    ]
    timeframes = {
        role: MarketData.model_validate(data)
        for role, data in source.metadata["timeframes"].items()
    }
    evaluation = WalkForwardEvaluator().run(
        candles,
        "synthetic-research-replay",
        "benchmark-generator-v2-replay-v1",
        WalkForwardConfig(
            version="synthetic-replay-folds-v1",
            training_size=12,
            test_size=6,
            window=window,
            gap_size=2,
        ),
        EXECUTION,
        timeframes=timeframes,
        instrument=source.data["instrument"],
        timeframe=source.data["timeframe"],
    )
    folds = []
    for entry in evaluation.folds:
        result = entry.result
        counts = Counter(decision.value for decision in result.decisions)
        if (
            len(result.decisions) != entry.fold.test_end - entry.fold.test_start - 1
            or not 0 <= result.validated_decisions <= len(result.decisions)
            or not 0 <= result.trades <= result.validated_decisions
        ):
            raise RuntimeError("Replay result does not match its fold membership")
        folds.append(
            {
                "membership_half_open": asdict(entry.fold),
                "train_first_timestamp": entry.train_first_timestamp,
                "train_last_timestamp": entry.train_last_timestamp,
                "first_decision_timestamp": entry.first_decision_timestamp,
                "last_decision_timestamp": entry.last_decision_timestamp,
                "last_outcome_timestamp": entry.last_outcome_timestamp,
                "primary_prefix_sha256": entry.primary_prefix_sha256,
                "auxiliary_prefix_sha256": entry.auxiliary_prefix_sha256,
                "analysis_version": result.analysis_version,
                "decision_counts": dict(counts),
                "validation_pass_count": result.validated_decisions,
                "validation_nonpass_count": len(result.decisions)
                - result.validated_decisions,
                "synthetic_execution_count": result.trades,
            }
        )
    return {
        "dataset_id": evaluation.dataset_id,
        "content_version": evaluation.content_version,
        "methodology_version": evaluation.methodology_version,
        "training_performed": evaluation.training_performed,
        "calibration_status": evaluation.calibration_status,
        "config": asdict(evaluation.config),
        "execution": asdict(EXECUTION),
        "input_counts": {
            "primary": len(candles),
            **{role: len(frame.candles) for role, frame in timeframes.items()},
        },
        "folds": folds,
    }


def build_report() -> dict:
    return {
        "schema_version": "1.0",
        "scope": "offline synthetic replay; fixed parameters; not empirical evidence",
        "limitations": [
            "Synthetic inputs and zero illustrative execution costs, not real markets",
            "Training intervals are warmup only; the gap is not statistical purging",
            "No empirical validation, probability calibration, or return claim",
            "Test membership ends with an outcome-only candle",
        ],
        "runs": [replay("expanding"), replay("rolling")],
    }


def check_published_replay(report: dict, receipt_path: Path) -> None:
    """Fail on drift between the founder UI receipt and the fixed evaluator."""
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    if receipt["scope"] != "offline_synthetic_fixed_parameter_replay":
        raise ValueError("Unexpected published replay scope")
    projected = []
    for run in report["runs"]:
        if (
            receipt["dataset_id"] != run["dataset_id"]
            or receipt["content_version"] != run["content_version"]
        ):
            raise ValueError("Published replay identity differs")
        projected.append(
            {
                "window": run["config"]["window"],
                "folds": [
                    {
                        "first_decision": fold["first_decision_timestamp"],
                        "last_outcome": fold["last_outcome_timestamp"],
                        "primary_sha256": fold["primary_prefix_sha256"],
                        "validation_pass": fold["validation_pass_count"],
                        "validation_nonpass": fold["validation_nonpass_count"],
                    }
                    for fold in run["folds"]
                ],
            }
        )
    if receipt["runs"] != projected:
        raise ValueError("Published replay differs from the actual evaluator")
    # Existing bundled evidence was generated on Windows; preserve its original
    # transport digest while accepting an equivalent LF serialization.
    serialized = json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
    valid_digests = {
        hashlib.sha256(text.encode("utf-8")).hexdigest()
        for text in (serialized, serialized.replace("\n", "\r\n"))
    }
    if receipt["source_sha256"] not in valid_digests:
        raise ValueError("Published replay digest differs")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-published", action="store_true")
    args = parser.parse_args()
    report = build_report()
    if args.check_published:
        check_published_replay(
            report, ROOT / "backend/app/operational_evidence/synthetic_replay.json"
        )
        print("Bundled synthetic replay evidence: PASS")
        return
    path = ROOT / ".verification" / "walk-forward-replay.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(
        json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    for run in report["runs"]:
        print(f"{run['config']['window']}: {len(run['folds'])} synthetic folds")
    print(f"Evidence: {path}")


if __name__ == "__main__":
    main()
