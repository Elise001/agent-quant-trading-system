from datetime import date
from types import SimpleNamespace

import pytest

from app.services.daily_plan_trace import DailyPlanTraceRecorder


def _run() -> SimpleNamespace:
    return SimpleNamespace(
        run_id="trace-test-run",
        trade_date=date(2099, 1, 1),
        summary_json={},
    )


def test_daily_plan_trace_records_success_skip_and_stable_fingerprint():
    run = _run()
    trace = DailyPlanTraceRecorder(run)

    with trace.stage("SCAN", "策略扫描", source="TEST", input_payload={"symbols": ["600000"]}) as stage:
        trace.annotate(stage, output_payload={"formal": ["600000"]}, counts={"formal": 1}, cache_status="MISS")
    trace.skip("REVIEW", "结果复盘", reason="ALREADY_COMPLETED")
    trace.finish("COMPLETED")

    payload = run.summary_json["workflow_trace"]
    assert payload["status"] == "COMPLETED"
    assert payload["duration_ms"] >= 0
    assert [row["status"] for row in payload["stages"]] == ["SUCCESS", "SKIPPED_RESUME"]
    assert len(payload["stages"][0]["input_fingerprint"]) == 64
    assert len(payload["stages"][0]["output_fingerprint"]) == 64
    assert payload["stages"][0]["counts"] == {"formal": 1}
    assert len(payload["semantic_artifact_fingerprint"]) == 64
    assert DailyPlanTraceRecorder.fingerprint({"b": 2, "a": 1}) == DailyPlanTraceRecorder.fingerprint({"a": 1, "b": 2})


def test_daily_plan_trace_records_sanitized_failure():
    run = _run()
    trace = DailyPlanTraceRecorder(run)

    with pytest.raises(ValueError, match="boom"):
        with trace.stage("SCAN", "策略扫描", source="TEST"):
            raise ValueError("boom")
    trace.fail(ValueError("boom"))

    payload = run.summary_json["workflow_trace"]
    assert payload["status"] == "FAILED"
    assert payload["stages"][0]["error"]["type"] == "ValueError"
    assert payload["workflow_error"]["code"] == "DAILY_PLAN_FAILED"


def test_semantic_fingerprint_uses_latest_stage_and_ignores_attempt_number():
    first = _run()
    trace = DailyPlanTraceRecorder(first)
    with trace.stage("SCAN", "策略扫描", source="TEST") as stage:
        trace.annotate(stage, output_payload={"selected": ["600000"]})
    trace.finish("COMPLETED")
    expected = first.summary_json["workflow_trace"]["semantic_artifact_fingerprint"]

    second = _run()
    second.summary_json = {"workflow_trace": first.summary_json["workflow_trace"]}
    replay = DailyPlanTraceRecorder(second)
    with replay.stage("SCAN", "策略扫描", source="TEST") as stage:
        replay.annotate(stage, output_payload={"selected": ["600000"]})
    replay.finish("COMPLETED")

    assert second.summary_json["workflow_trace"]["semantic_artifact_fingerprint"] == expected
