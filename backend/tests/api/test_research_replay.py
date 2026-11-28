from app.api.v1 import research_replay


def test_bundled_replay_is_synthetic_and_consistent():
    evidence = research_replay.read_evidence()
    assert evidence is not None
    assert {run.window for run in evidence.runs} == {"expanding", "rolling"}
    folds = [fold for run in evidence.runs for fold in run.folds]
    assert len(folds) == 6
    assert sum(fold.validation_pass for fold in folds) == 29
    assert sum(fold.validation_nonpass for fold in folds) == 1


def test_replay_does_not_expose_missing_invalid_or_oversized_evidence(
    tmp_path, monkeypatch
):
    file = tmp_path / "receipt.json"
    monkeypatch.setattr(research_replay, "REPLAY_PATH", file)
    assert research_replay.read_evidence() is None
    file.write_text('{"private": "not evidence"}', encoding="utf-8")
    assert research_replay.read_evidence() is None
    file.write_bytes(b" " * (research_replay.MAX_REPLAY_BYTES + 1))
    assert research_replay.read_evidence() is None
