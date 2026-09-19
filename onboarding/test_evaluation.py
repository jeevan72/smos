from .evaluation import EvaluationResult, append_result, load_results, summarize


def test_results_round_trip_and_summarize(tmp_path) -> None:
    path = tmp_path / "results.jsonl"
    append_result(path, EvaluationResult("p01", "onboarding", True, 120, 4, help_requests=1))
    append_result(path, EvaluationResult("p02", "assistant", False, 90, 3, provider="none"))
    results = load_results(path)
    assert len(results) == 2
    assert summarize(results) == {
        "sessions": 2,
        "completion_rate": 0.5,
        "median_seconds": 105.0,
        "mean_confidence": 3.5,
        "total_help_requests": 1,
    }


def test_invalid_result_is_rejected() -> None:
    try:
        EvaluationResult("p 01", "onboarding", True, 1, 3)
    except ValueError as error:
        assert "Participant ID" in str(error)
    else:
        raise AssertionError("Invalid participant ID was accepted")
