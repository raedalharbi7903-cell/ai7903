from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta, timezone

import pytest

from app.analysis.calibration import (
    CalibrationConfig,
    CalibrationDataset,
    CalibrationWorkflow,
)
from app.analysis.models import Candle, MarketData


def snapshot(start: int = 1, *, fixture: bool = True) -> MarketData:
    first = datetime(2026, 1, start, tzinfo=UTC)
    candles = [
        Candle(
            timestamp=first + timedelta(hours=index),
            open=100,
            high=102,
            low=98,
            close=101,
            volume=5,
        )
        for index in range(3)
    ]
    return MarketData(
        instrument="TEST-USDT",
        market="crypto",
        timeframe="1h",
        provider="synthetic",
        source_timestamp=candles[-1].timestamp,
        candles=candles,
        fixture=fixture,
    )


class FixedFitter:
    def fit(self, dataset: CalibrationDataset) -> dict[str, float]:
        return {"threshold": 1.25}


@pytest.mark.parametrize(
    "parameters",
    [
        {},
        {"threshold": float("nan")},
        {"threshold": float("inf")},
        {"threshold": True},
        {"threshold": "1.25"},
        {"": 1},
        {3: 1},
    ],
)
def test_invalid_fitter_results_cannot_be_recorded(parameters) -> None:
    class InvalidFitter:
        def fit(self, dataset):
            return parameters

    with pytest.raises(ValueError):
        CalibrationWorkflow().fit(
            CalibrationDataset("dev", "development", "v1", snapshot()),
            CalibrationConfig("v1"),
            "s1",
            "quality",
            InvalidFitter(),
        )


@pytest.mark.parametrize(
    "configuration",
    [
        {"version": ""},
        {"minimum_risk_reward": 0},
        {"minimum_risk_reward": float("nan")},
        {"minimum_risk_reward": True},
        {"minimum_independent_families": True},
        {"minimum_independent_families": 0},
        {"confidence_labels": ("low", "low", "high")},
    ],
)
def test_invalid_calibration_configuration_is_rejected(configuration) -> None:
    with pytest.raises(ValueError):
        CalibrationConfig(**{"version": "v1", **configuration})


@pytest.mark.parametrize(
    "identity,role,version",
    [
        ("", "development", "v1"),
        ("dev", "unknown", "v1"),
        ("dev", "oos", ""),
    ],
)
def test_dataset_provenance_must_be_explicit(identity, role, version) -> None:
    with pytest.raises(ValueError):
        CalibrationDataset(identity, role, version, snapshot())


def test_calibration_fits_only_development_data_reproducibly() -> None:
    workflow = CalibrationWorkflow()
    dataset = CalibrationDataset(
        "development-2026-01", "development", "ohlcv-v1", snapshot()
    )
    config = CalibrationConfig("config-v1")
    first = workflow.fit(
        dataset, config, "strategy-v1", "maximize_quality", FixedFitter()
    )
    second = workflow.fit(
        dataset, config, "strategy-v1", "maximize_quality", FixedFitter()
    )
    assert first == second
    assert first.status == "uncalibrated"
    assert first.development_dataset_id == dataset.dataset_id
    assert first.development_content_sha256 == dataset.content_sha256


def test_calibration_rejects_oos_fitting_and_keeps_evaluation_isolated() -> None:
    workflow = CalibrationWorkflow()
    oos = CalibrationDataset("oos-2026-02", "oos", "ohlcv-v1", snapshot(2))
    with pytest.raises(ValueError, match="development"):
        workflow.fit(
            oos, CalibrationConfig("config-v1"), "strategy-v1", "quality", FixedFitter()
        )
    result = workflow.fit(
        CalibrationDataset(
            "development-2026-01", "development", "ohlcv-v1", snapshot()
        ),
        CalibrationConfig("config-v1"),
        "strategy-v1",
        "quality",
        FixedFitter(),
    )
    assert workflow.evaluate(result, oos) == {
        "calibration_version": "calibration-workflow-v2",
        "dataset_id": "oos-2026-02",
        "content_version": "ohlcv-v1",
        "content_sha256": oos.content_sha256,
        "status": "evaluation_pending",
    }
    with pytest.raises(ValueError, match="out-of-sample"):
        workflow.evaluate(
            result,
            CalibrationDataset(
                "development-2026-01", "development", "ohlcv-v1", snapshot()
            ),
        )


def test_calibration_rejects_renamed_development_data_and_normalizes_offsets():
    workflow = CalibrationWorkflow()
    original = snapshot()
    development = CalibrationDataset("dev", "development", "v1", original)
    result = workflow.fit(
        development, CalibrationConfig("v1"), "strategy", "quality", FixedFitter()
    )
    offset = timezone(timedelta(hours=3))
    for candle in original.candles:
        candle.timestamp = candle.timestamp.astimezone(offset)
    original.provider = "another-alias"
    original.instrument = "SYNTHETIC-USDT"
    renamed = CalibrationDataset("holdout-alias", "oos", "v2", original)
    assert renamed.content_sha256 == development.content_sha256
    with pytest.raises(ValueError, match="cannot be reused"):
        workflow.evaluate(result, renamed)


@pytest.mark.parametrize("first_hour", [-1, 1, 2])
def test_calibration_rejects_nonchronological_or_touching_holdouts(first_hour):
    workflow = CalibrationWorkflow()
    result = workflow.fit(
        CalibrationDataset("dev", "development", "v1", snapshot()),
        CalibrationConfig("v1"),
        "strategy",
        "quality",
        FixedFitter(),
    )
    data = snapshot()
    for candle in data.candles:
        candle.timestamp += timedelta(hours=first_hour)
    data.source_timestamp = data.candles[-1].timestamp
    oos = CalibrationDataset("later-id", "oos", "v1", data)
    assert oos.content_sha256 != result.development_content_sha256
    with pytest.raises(ValueError, match="must start after"):
        workflow.evaluate(result, oos)


def test_disjoint_candles_cannot_use_development_snapshot_not_yet_available():
    workflow = CalibrationWorkflow()
    late = snapshot()
    late.source_timestamp = snapshot(2).candles[0].timestamp + timedelta(minutes=1)
    fitted = workflow.fit(
        CalibrationDataset("dev", "development", "v1", late),
        CalibrationConfig("v1"),
        "strategy",
        "quality",
        FixedFitter(),
    )
    with pytest.raises(ValueError, match="must start after"):
        workflow.evaluate(
            fitted, CalibrationDataset("day-two", "oos", "v1", snapshot(2))
        )


@pytest.mark.parametrize("case", ["live", "open", "reversed", "stale", "naive"])
def test_invalid_source_data_cannot_enter_calibration(case):
    data = snapshot(fixture=case != "live")
    if case == "open":
        data.candles[-1].complete = False
    elif case == "reversed":
        data.candles.reverse()
    elif case == "stale":
        data.source_timestamp = data.candles[0].timestamp
    elif case == "naive":
        data.candles[0].timestamp = data.candles[0].timestamp.replace(tzinfo=None)
    with pytest.raises(ValueError):
        CalibrationDataset("dev", "development", "v1", data)


def test_fitter_gets_an_immutable_snapshot_not_caller_owned_candles():
    data = snapshot()
    dataset = CalibrationDataset("dev", "development", "v1", data)
    data.candles[0].open = 900
    assert dataset.observations[0].open == 100
    with pytest.raises(FrozenInstanceError):
        dataset.observations[0].open = 500
