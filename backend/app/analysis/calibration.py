"""Reproducible calibration records; this module does not make empirical claims."""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import InitVar, dataclass, field
from datetime import UTC, datetime
from math import isfinite
from typing import Protocol

from app.analysis.models import MarketData, ValidationStatus
from app.analysis.providers import validate_market_data


@dataclass(frozen=True)
class CalibrationObservation:
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float | None


@dataclass(frozen=True)
class CalibrationConfig:
    version: str
    minimum_risk_reward: float = 1.0
    minimum_independent_families: int = 2
    confidence_labels: tuple[str, str, str] = ("low", "medium", "high")

    def __post_init__(self) -> None:
        if not self.version.strip():
            raise ValueError("Configuration version is required")
        if (
            isinstance(self.minimum_risk_reward, bool)
            or not isfinite(self.minimum_risk_reward)
            or self.minimum_risk_reward <= 0
        ):
            raise ValueError("Risk/reward must be finite and positive")
        if (
            type(self.minimum_independent_families) is not int
            or self.minimum_independent_families < 1
        ):
            raise ValueError("Independent family count must be a positive integer")
        if (
            len(self.confidence_labels) != 3
            or len(set(self.confidence_labels)) != 3
            or any(not label.strip() for label in self.confidence_labels)
        ):
            raise ValueError("Three distinct nonempty confidence labels are required")


@dataclass(frozen=True)
class CalibrationDataset:
    dataset_id: str
    role: str
    content_version: str
    market_data: InitVar[MarketData]
    observations: tuple[CalibrationObservation, ...] = field(init=False, repr=False)
    content_sha256: str = field(init=False)
    available_at: datetime = field(init=False)

    def __post_init__(self, market_data: MarketData) -> None:
        if any(
            not isinstance(value, str) or not value.strip() or value.strip() != value
            for value in (self.dataset_id, self.content_version)
        ):
            raise ValueError("Dataset identity and content version are required")
        if self.role not in ("development", "oos"):
            raise ValueError("Dataset role must be development or oos")
        if not isinstance(market_data, MarketData) or market_data.fixture is not True:
            raise ValueError("Calibration research requires explicit fixture data")
        data = MarketData.model_validate(market_data.model_dump(warnings="error"))
        if (
            data.market != "crypto"
            or any(candle.timestamp.utcoffset() is None for candle in data.candles)
            or validate_market_data(data) != ValidationStatus.PASS
            or any(not candle.complete for candle in data.candles)
            or data.source_timestamp.utcoffset() is None
            or data.source_timestamp < data.candles[-1].timestamp
        ):
            raise ValueError(
                "Calibration observations must be valid, ordered and closed"
            )
        observations = tuple(
            CalibrationObservation(
                candle.timestamp.astimezone(UTC),
                candle.open,
                candle.high,
                candle.low,
                candle.close,
                candle.volume,
            )
            for candle in data.candles
        )
        rows = [
            (
                item.timestamp.isoformat(),
                item.open,
                item.high,
                item.low,
                item.close,
                item.volume,
            )
            for item in observations
        ]
        # Dataset/provider aliases and equivalent timestamp offsets do not alter
        # observation identity. This does not attest market-data usage rights.
        encoded = json.dumps(rows, separators=(",", ":"), allow_nan=False).encode()
        object.__setattr__(self, "observations", observations)
        object.__setattr__(self, "content_sha256", hashlib.sha256(encoded).hexdigest())
        object.__setattr__(self, "available_at", data.source_timestamp.astimezone(UTC))


@dataclass(frozen=True)
class CalibrationResult:
    calibration_version: str
    config_version: str
    development_dataset_id: str
    development_content_version: str
    development_content_sha256: str
    development_available_at: datetime
    strategy_version: str
    objective: str
    parameters: dict[str, float]
    status: str = "uncalibrated"


class ParameterFitter(Protocol):
    def fit(self, dataset: CalibrationDataset) -> Mapping[str, float]: ...


class CalibrationWorkflow:
    """Keeps fitting and OOS evaluation structurally separate."""

    def fit(
        self,
        dataset: CalibrationDataset,
        config: CalibrationConfig,
        strategy_version: str,
        objective: str,
        fitter: ParameterFitter,
    ) -> CalibrationResult:
        ensure_development_only(dataset.role)
        if not strategy_version.strip() or not objective.strip():
            raise ValueError("Strategy version and fitting objective are required")
        parameters = {}
        for name, value in fitter.fit(dataset).items():
            if not isinstance(name, str) or not name.strip():
                raise ValueError("Fitted parameter names must be nonempty strings")
            if (
                isinstance(value, bool)
                or not isinstance(value, int | float)
                or not isfinite(value)
            ):
                raise ValueError(
                    "Fitted parameters must be finite numeric observations"
                )
            parameters[name] = float(value)
        if not parameters:
            raise ValueError("Fitter returned no parameters")
        return CalibrationResult(
            calibration_version="calibration-workflow-v2",
            config_version=config.version,
            development_dataset_id=dataset.dataset_id,
            development_content_version=dataset.content_version,
            development_content_sha256=dataset.content_sha256,
            development_available_at=dataset.available_at,
            strategy_version=strategy_version,
            objective=objective,
            parameters=parameters,
        )

    def evaluate(
        self, result: CalibrationResult, dataset: CalibrationDataset
    ) -> dict[str, str]:
        if dataset.role != "oos":
            raise ValueError("Calibration evaluation requires an out-of-sample dataset")
        if (
            dataset.dataset_id == result.development_dataset_id
            or dataset.content_sha256 == result.development_content_sha256
        ):
            raise ValueError("Development data cannot be reused as out-of-sample data")
        if dataset.observations[0].timestamp <= result.development_available_at:
            raise ValueError("Out-of-sample data must start after development data")
        return {
            "calibration_version": result.calibration_version,
            "dataset_id": dataset.dataset_id,
            "content_version": dataset.content_version,
            "content_sha256": dataset.content_sha256,
            "status": "evaluation_pending",
        }


def ensure_development_only(dataset_role: str) -> None:
    if dataset_role != "development":
        raise ValueError("Calibration may only use development data")
