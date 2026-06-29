from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Any
from collections import Counter


def rounded(value: Any, digits: int = 4) -> float | None:
    try:
        return round(float(value), digits) if value is not None else None
    except (TypeError, ValueError):
        return None


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    if not path.exists():
        return rows
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def experiment_row(record: dict[str, Any], experiment: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": experiment.get("name"),
        "status": record.get("status"),
        "selected_symbol_count": len(record.get("selected_symbols") or []),
        "next_symbol_after": record.get("next_symbol_after"),
        "evaluated_anchor_dates": [str(value) for value in record.get("evaluated_anchor_dates") or []],
        "sample_count": experiment.get("sample_count"),
        "managed_win_rate": rounded(experiment.get("managed_win_rate")),
        "managed_average_return": rounded(experiment.get("managed_average_return")),
        "win_rate_20d": rounded(experiment.get("win_rate_20d")),
        "average_return_20d": rounded(experiment.get("average_return_20d")),
        "selected_sample_count": experiment.get("selected_sample_count"),
        "selected_managed_win_rate": rounded(experiment.get("selected_managed_win_rate")),
        "selected_managed_average_return": rounded(experiment.get("selected_managed_average_return")),
        "research_gate": experiment.get("research_gate"),
        "research_blockers": experiment.get("research_blockers") or [],
        "top_blockers": experiment.get("top_blockers") or {},
        "top_risk_context": experiment.get("top_risk_context") or {},
    }


def sample_key(sample: dict[str, Any]) -> tuple[str | None, str | None]:
    return sample.get("symbol"), str(sample.get("signal_date"))


def sample_return(sample: dict[str, Any], key: str) -> float | None:
    value = sample.get(key)
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def aggregate_samples(items: list[dict[str, Any]]) -> dict[str, Any]:
    samples: dict[tuple[str | None, str | None], dict[str, Any]] = {}
    for item in items:
        for sample in item.get("samples") or []:
            samples[sample_key(sample)] = sample

    rows = list(samples.values())
    managed_returns = [value for sample in rows if (value := sample_return(sample, "managed_return")) is not None]
    returns_20d = [value for sample in rows if (value := sample_return(sample, "return_20d")) is not None]
    signal_dates = Counter(str(sample.get("signal_date")) for sample in rows)
    symbols = {sample.get("symbol") for sample in rows}
    sector_groups = Counter(
        ((sample.get("strategy_context") or {}).get("sector_group") or sample.get("sector_group") or "UNKNOWN")
        for sample in rows
    )
    return {
        "unique_sample_count": len(rows),
        "unique_symbol_count": len(symbols),
        "signal_dates": len(signal_dates),
        "by_signal_date": dict(sorted(signal_dates.items())),
        "by_sector_group": dict(sector_groups.most_common()),
        "managed_win_rate": rounded(sum(value > 0 for value in managed_returns) / len(managed_returns) * 100)
        if managed_returns
        else None,
        "managed_average_return": rounded(sum(managed_returns) / len(managed_returns)) if managed_returns else None,
        "managed_worst_return": rounded(min(managed_returns)) if managed_returns else None,
        "win_rate_20d": rounded(sum(value > 0 for value in returns_20d) / len(returns_20d) * 100)
        if returns_20d
        else None,
        "average_return_20d": rounded(sum(returns_20d) / len(returns_20d)) if returns_20d else None,
        "worst_return_20d": rounded(min(returns_20d)) if returns_20d else None,
    }


def build_summary(*, probe_log: Path, output: Path) -> dict[str, Any]:
    records = load_jsonl(probe_log)
    experiments = []
    raw_by_name: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        for experiment in record.get("experiments") or []:
            name = str(experiment.get("name") or "")
            if name.startswith("EXPANSION_HOTVOL_BREAKOUT"):
                experiments.append(experiment_row(record, experiment))
                raw_by_name.setdefault(name, []).append(experiment)

    by_name: dict[str, list[dict[str, Any]]] = {}
    for item in experiments:
        by_name.setdefault(item["name"], []).append(item)

    best_by_name = {}
    for name, items in by_name.items():
        best_by_name[name] = sorted(
            items,
            key=lambda item: (
                -(item.get("sample_count") or 0),
                -(item.get("managed_average_return") or -999),
                -(item.get("managed_win_rate") or -999),
            ),
        )[0]

    cumulative_by_name = {name: aggregate_samples(items) for name, items in raw_by_name.items()}
    research_cumulative = cumulative_by_name.get("EXPANSION_HOTVOL_BREAKOUT_RESEARCH") or {}
    if (research_cumulative.get("unique_sample_count") or 0) >= 20:
        next_action = "RERUN_THIRD_SLEEVE_COMBO_FRONTIER_WITH_BREAKOUT_LIKE_RESEARCH"
    elif (research_cumulative.get("managed_average_return") or -999) <= 0:
        next_action = "REWORK_EXIT_OR_CONTEXT_FILTERS_BEFORE_MORE_EXPANSION"
    else:
        next_action = "CONTINUE_CURSOR_AND_OFFSET_BATCHES_FOR_STRICT_RESEARCH_CANDIDATE"
    decision = {
        "status": "RESEARCH_ONLY_CANDIDATE_CREATED"
        if (research_cumulative.get("unique_sample_count") or 0) < 20
        else "RESEARCH_ONLY_SAMPLE_GATE_REACHED",
        "primary_candidate": "EXPANSION_HOTVOL_BREAKOUT_RESEARCH",
        "reason": (
            "Strict research candidate has thin but positive probes; relaxed candidate improves recall but "
            "damages managed win/return. Continue expanding strict candidate first, then tune exit/volume "
            "only if sample growth stalls."
        ),
        "next_action": next_action,
    }
    artifact = {
        "artifact": "BREAKOUT_LIKE_CANDIDATE_PROBE_SUMMARY_20260629",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "provenance": "STRATEGY_EXPERIMENT_LOG_SUMMARY; research-only candidate probe; no orders, positions, or DB sample writes.",
        "probe_log": str(probe_log),
        "records": len(records),
        "experiments": experiments,
        "best_by_name": best_by_name,
        "cumulative_by_name": cumulative_by_name,
        "decision": decision,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    return artifact


def main() -> None:
    parser = argparse.ArgumentParser(description="Summarize breakout-like research candidate probe logs.")
    parser.add_argument("--probe-log", type=Path, default=Path("logs/breakout_like_candidate_probe_20260629.jsonl"))
    parser.add_argument("--output", type=Path, default=Path("logs/breakout_like_candidate_probe_summary_20260629.json"))
    args = parser.parse_args()
    artifact = build_summary(probe_log=args.probe_log, output=args.output)
    print(
        json.dumps(
            {
                "artifact": artifact["artifact"],
                "output": str(args.output),
                "records": artifact["records"],
                "best_by_name": artifact["best_by_name"],
                "cumulative_by_name": artifact["cumulative_by_name"],
                "decision": artifact["decision"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
