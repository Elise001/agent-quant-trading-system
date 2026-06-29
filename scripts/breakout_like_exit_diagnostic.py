from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any


def rounded(value: Any, digits: int = 4) -> float | None:
    try:
        return round(float(value), digits) if value is not None else None
    except (TypeError, ValueError):
        return None


def as_float(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    records = []
    if not path.exists():
        return records
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                records.append(json.loads(line))
    return records


def sample_key(sample: dict[str, Any]) -> tuple[str | None, str | None]:
    return sample.get("symbol"), str(sample.get("signal_date"))


def bucket(value: Any, edges: list[float], labels: list[str]) -> str:
    numeric = as_float(value)
    if numeric is None:
        return "UNKNOWN"
    for edge, label in zip(edges, labels):
        if numeric < edge:
            return label
    return labels[-1]


def metrics(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"sample_count": 0}
    return {
        "sample_count": len(values),
        "win_rate": rounded(sum(value > 0 for value in values) / len(values) * 100),
        "average_return": rounded(sum(values) / len(values)),
        "worst_return": rounded(min(values)),
        "best_return": rounded(max(values)),
    }


def collect_candidate(records: list[dict[str, Any]], candidate: str) -> tuple[dict[tuple[str | None, str | None], dict[str, Any]], list[dict[str, Any]]]:
    samples: dict[tuple[str | None, str | None], dict[str, Any]] = {}
    summaries = []
    for record in records:
        for experiment in record.get("experiments") or []:
            if experiment.get("name") != candidate:
                continue
            if experiment.get("shadow_exit_summary"):
                summaries.append(
                    {
                        "selected_symbol_count": len(record.get("selected_symbols") or []),
                        "evaluated_anchor_dates": [str(value) for value in record.get("evaluated_anchor_dates") or []],
                        "sample_count": experiment.get("sample_count"),
                        "managed_win_rate": experiment.get("managed_win_rate"),
                        "managed_average_return": experiment.get("managed_average_return"),
                        "shadow_exit_summary": experiment.get("shadow_exit_summary"),
                    }
                )
            for sample in experiment.get("samples") or []:
                samples[sample_key(sample)] = sample
    return samples, summaries


def context_slices(samples: list[dict[str, Any]]) -> dict[str, Any]:
    fields = {
        "signal_date": lambda sample: str(sample.get("signal_date")),
        "sector_group": lambda sample: (sample.get("strategy_context") or {}).get("sector_group") or sample.get("sector_group") or "UNKNOWN",
        "lowvol_bucket": lambda sample: bucket((sample.get("strategy_context") or {}).get("lowvol_rank"), [0.15, 0.35, 0.65], ["lt_0_15", "0_15_0_35", "0_35_0_65", "gte_0_65"]),
        "price_position_bucket": lambda sample: bucket((sample.get("strategy_context") or {}).get("price_position_60"), [0.70, 0.85, 0.93], ["lt_0_70", "0_70_0_85", "0_85_0_93", "gte_0_93"]),
        "volume_ratio_bucket": lambda sample: bucket((sample.get("strategy_context") or {}).get("volume_ratio_5_60"), [1.15, 1.5, 2.2], ["lt_1_15", "1_15_1_5", "1_5_2_2", "gte_2_2"]),
    }
    output = {}
    for field, getter in fields.items():
        grouped: defaultdict[str, list[float]] = defaultdict(list)
        for sample in samples:
            value = as_float(sample.get("managed_return"))
            if value is not None:
                grouped[str(getter(sample))].append(value)
        output[field] = {key: metrics(values) for key, values in sorted(grouped.items())}
    return output


def build_diagnostic(*, probe_log: Path, output: Path, candidate: str) -> dict[str, Any]:
    records = load_jsonl(probe_log)
    sample_map, shadow_summaries = collect_candidate(records, candidate)
    samples = list(sample_map.values())
    managed_values = [value for sample in samples if (value := as_float(sample.get("managed_return"))) is not None]
    return_20d_values = [value for sample in samples if (value := as_float(sample.get("return_20d"))) is not None]
    losers = [
        sample
        for sample in samples
        if (as_float(sample.get("managed_return")) or 0) <= 0
        or (as_float(sample.get("return_20d")) or 0) <= 0
    ]
    best_shadow_by_average = []
    for item in shadow_summaries:
        for key, summary in (item.get("shadow_exit_summary") or {}).items():
            best_shadow_by_average.append(
                {
                    "variant": key,
                    "sample_count": summary.get("sample_count"),
                    "managed_win_rate": rounded(summary.get("managed_win_rate")),
                    "managed_average_return": rounded(summary.get("managed_average_return")),
                    "average_holding_days": rounded(summary.get("average_holding_days")),
                    "exit_reasons": summary.get("exit_reasons"),
                    "source_sample_count": item.get("sample_count"),
                    "source_managed_average_return": rounded(item.get("managed_average_return")),
                }
            )
    best_shadow_by_average = sorted(
        best_shadow_by_average,
        key=lambda row: (-(row.get("managed_average_return") or -999), -(row.get("managed_win_rate") or -999)),
    )
    artifact = {
        "artifact": "BREAKOUT_LIKE_EXIT_DIAGNOSTIC_20260629",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "provenance": "RESEARCH_ONLY_PROBE_LOG_DIAGNOSTIC; no orders, no positions, no DB writes.",
        "candidate": candidate,
        "sample_metrics": {
            "managed": metrics(managed_values),
            "return_20d": metrics(return_20d_values),
            "unique_symbols": len({sample.get("symbol") for sample in samples}),
            "signal_dates": dict(Counter(str(sample.get("signal_date")) for sample in samples)),
        },
        "context_slices": context_slices(samples),
        "loser_samples": [
            {
                "symbol": sample.get("symbol"),
                "signal_date": str(sample.get("signal_date")),
                "managed_return": rounded(sample.get("managed_return")),
                "return_20d": rounded(sample.get("return_20d")),
                "holding_days": sample.get("holding_days"),
                "exit_reason": sample.get("exit_reason"),
                "strategy_context": sample.get("strategy_context"),
            }
            for sample in sorted(losers, key=lambda row: (as_float(row.get("managed_return")) or 999))[:10]
        ],
        "shadow_exit_best_by_average": best_shadow_by_average[:12],
        "decision": {
            "status": "EXIT_AND_CONTEXT_REWORK_REQUIRED",
            "reason": (
                "Strict breakout-like candidate remains sample-thin and cross-window losses appear before "
                "the 20+ sample gate. Positive 20d returns on some managed losers suggest exit treatment "
                "may matter, but the evidence is too thin to change combo status."
            ),
            "next_action": "TEST_EXIT_VARIANTS_OR_CONTEXT_FILTERS_BEFORE_MORE_BLIND_EXPANSION",
        },
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    return artifact


def main() -> None:
    parser = argparse.ArgumentParser(description="Diagnose breakout-like candidate exits and context slices.")
    parser.add_argument("--probe-log", type=Path, default=Path("logs/breakout_like_candidate_probe_20260629.jsonl"))
    parser.add_argument("--output", type=Path, default=Path("logs/breakout_like_exit_diagnostic_20260629.json"))
    parser.add_argument("--candidate", default="EXPANSION_HOTVOL_BREAKOUT_RESEARCH")
    args = parser.parse_args()
    artifact = build_diagnostic(probe_log=args.probe_log, output=args.output, candidate=args.candidate)
    print(
        json.dumps(
            {
                "artifact": artifact["artifact"],
                "output": str(args.output),
                "sample_metrics": artifact["sample_metrics"],
                "loser_samples": artifact["loser_samples"],
                "shadow_exit_best_by_average": artifact["shadow_exit_best_by_average"][:5],
                "decision": artifact["decision"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
