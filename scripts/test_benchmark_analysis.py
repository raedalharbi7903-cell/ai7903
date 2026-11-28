"""Benchmark evidence checks without relying on machine-specific latency bounds."""

import argparse
import unittest
from datetime import timedelta, timezone
from unittest.mock import patch

from benchmark_analysis import (
    DEFAULT_AS_OF,
    AnalysisService,
    _parse_as_of,
    attest,
    default_engines,
    fixture,
    measure,
    workload_fingerprint,
)


class BenchmarkAnalysisTests(unittest.TestCase):
    def test_fingerprints_normalize_time_offsets_and_identify_exact_workload(self):
        original = fixture(32, auxiliary=True)
        shifted = DEFAULT_AS_OF.astimezone(timezone(timedelta(hours=3)))
        self.assertEqual(original, fixture(32, as_of=shifted, auxiliary=True))
        digest = workload_fingerprint(original)
        for changed in (
            fixture(32),
            fixture(33, auxiliary=True),
            fixture(32, as_of=shifted + timedelta(hours=1), auxiliary=True),
        ):
            self.assertNotEqual(digest, workload_fingerprint(changed))
        self.assertEqual(len(digest), 64)
        with self.assertRaises(argparse.ArgumentTypeError):
            _parse_as_of("2026-06-01")

    def test_real_default_pipeline_executes_two_distinct_workloads(self):
        primary = measure(32, 2)
        complete = measure(32, 2, auxiliary=True)
        self.assertEqual(primary["executed"]["mtf_alignment"], "unavailable")
        self.assertEqual(primary["executed"]["correlation_observations"], 0)
        self.assertNotIn(primary["executed"]["decision"], {"buy", "sell"})
        self.assertIn(complete["executed"]["mtf_alignment"], {"aligned", "conflict"})
        self.assertEqual(complete["executed"]["correlation_observations"], 32)
        self.assertEqual(
            len(complete["executed"]["engine_statuses"]), len(default_engines())
        )
        for workload in (primary, complete):
            self.assertEqual(len(workload["durations_ms"]), 2)
            self.assertGreaterEqual(workload["p95_ms"], workload["p50_ms"])

    def test_expected_policy_rejection_is_not_an_execution_failure(self):
        result = measure(1024, 2)["executed"]
        self.assertEqual(
            (result["decision"], result["validation"]), ("no_trade", "fail")
        )
        self.assertTrue(result["validation_reasons"])

    def test_truncated_and_wrong_auxiliary_results_cannot_attest_work(self):
        result = AnalysisService().analyze(fixture(32))
        order = tuple(engine.name for engine in default_engines())
        with self.assertRaisesRegex(RuntimeError, "auxiliary workload"):
            attest(result, 32, True, order)
        with self.assertRaisesRegex(RuntimeError, "production pipeline"):
            attest(result.model_copy(update={"outputs": []}), 32, False, order)

    def test_warmup_is_excluded_and_input_mutation_is_detected(self):
        with patch("benchmark_analysis.perf_counter", side_effect=[1, 1.125, 2, 2.25]):
            result = measure(32, 2)
        self.assertEqual(result["durations_ms"], [125.0, 250.0])
        self.assertEqual((result["p50_ms"], result["p95_ms"]), (187.5, 250.0))

        class MutatingService(AnalysisService):
            def analyze(self, request):
                value = super().analyze(request)
                request.metadata["irrelevant_mutation"] = True
                return value

        with patch("benchmark_analysis.AnalysisService", MutatingService):
            with self.assertRaisesRegex(RuntimeError, "mutated"):
                measure(32, 2)
