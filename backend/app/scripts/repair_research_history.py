from __future__ import annotations

import argparse
import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from app.db.session import SessionLocal
from app.services.core_market_data_service import CoreMarketDataService


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="批量补齐研究日线；batches=0 时持续运行到没有待补股票")
    parser.add_argument("--batch-size", type=int, default=20, help="每批股票数，默认 20")
    parser.add_argument("--bars", type=int, default=3000, help="每只股票目标日线数，默认 3000")
    parser.add_argument("--batches", type=int, default=1, help="批次数；0 表示持续运行，默认 1")
    parser.add_argument("--interval", type=float, default=10, help="批次间隔秒数，默认 10")
    parser.add_argument("--log-file", type=Path, help="JSONL 日志路径；默认写入 backend/logs")
    parser.add_argument("--mode", choices=["backfill", "fields"], default="backfill", help="backfill 补历史；fields 修复字段缺口")
    parser.add_argument("--history-tolerance", type=int, default=3, help="允许的历史根数缺口，默认 3")
    return parser.parse_args()


def append_log(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")


def format_progress(progress: dict[str, Any]) -> str:
    return (
        f"总进度 {progress.get('completed_symbols', 0)} / {progress.get('total_symbols', 0)} 只 "
        f"({progress.get('percentage', 0):.2f}%)，剩余 {progress.get('pending_symbols', 0)} 只；"
        f"日线覆盖 {progress.get('covered_bars', 0)} / {progress.get('total_target_bars', 0)} "
        f"({progress.get('bars_percentage', 0):.2f}%)"
    )


def main() -> None:
    args = parse_args()
    batch_size = max(1, args.batch_size)
    bars = max(120, args.bars)
    interval = max(0, args.interval)
    history_tolerance = max(0, args.history_tolerance)
    log_file = args.log_file or Path("logs") / f"research_backfill_{datetime.now():%Y%m%d_%H%M%S}.jsonl"
    batch_number = 0
    totals = {
        "completed": 0,
        "failed": 0,
        "inserted": 0,
        "updated": 0,
        "improved": 0,
        "unchanged": 0,
        "skipped_incomplete_new": 0,
    }
    stalled_attempts: dict[str, int] = {}

    mode_label = "字段缺口修复" if args.mode == "fields" else "研究数据补齐"
    print(f"{mode_label}已启动：每批 {batch_size} 只，目标 {bars} 根，日志 {log_file}")
    if history_tolerance:
        print(f"历史缺口容忍 {history_tolerance} 根；不会伪造数据，只影响完成判定。")
    print("按 Ctrl+C 可安全停止。")
    with SessionLocal() as db:
        print(format_progress(CoreMarketDataService(db).backfill_progress(bars, history_tolerance=history_tolerance)))
    try:
        while args.batches == 0 or batch_number < max(1, args.batches):
            batch_number += 1
            started_at = datetime.now()

            try:
                with SessionLocal() as db:
                    service = CoreMarketDataService(db)
                    if args.mode == "fields":
                        result = service.repair_missing_fields(
                            limit=batch_size,
                            bars=bars,
                            history_tolerance=history_tolerance,
                        )
                    else:
                        excluded = {symbol for symbol, attempts in stalled_attempts.items() if attempts >= 2}
                        result = service.backfill(
                            limit=batch_size,
                            bars=bars,
                            exclude_symbols=excluded,
                            history_tolerance=history_tolerance,
                        )
            except Exception as exc:
                result = {
                    "requested": batch_size,
                    "completed": 0,
                    "failed": batch_size,
                    "inserted": 0,
                    "updated": 0,
                    "improved": 0,
                    "unchanged": 0,
                    "skipped_incomplete_new": 0,
                    "errors": [{"error": str(exc)[:500]}],
                }

            for key in totals:
                totals[key] += int(result.get(key) or 0)
            for item in result.get("symbols") or []:
                symbol = item.get("symbol")
                if not symbol:
                    continue
                before = int(item.get("deficit_before") or 0)
                after = int(item.get("deficit_after") or 0)
                if after >= before and int(item.get("inserted") or 0) == 0 and int(item.get("improved") or 0) == 0:
                    stalled_attempts[symbol] = stalled_attempts.get(symbol, 0) + 1
                else:
                    stalled_attempts.pop(symbol, None)
            record = {
                "batch": batch_number,
                "started_at": started_at.isoformat(timespec="seconds"),
                "finished_at": datetime.now().isoformat(timespec="seconds"),
                **result,
                "stalled_symbols": sorted(symbol for symbol, attempts in stalled_attempts.items() if attempts >= 2),
                "totals": dict(totals),
            }
            append_log(log_file, record)
            print(
                f"批次 {batch_number}：请求 {result.get('requested', 0)}，"
                f"成功 {result.get('completed', 0)}，失败 {result.get('failed', 0)}，"
                f"新增 {result.get('inserted', 0)}，更新 {result.get('updated', 0)}，"
                f"字段改善 {result.get('improved', 0)}，未改善 {result.get('unchanged', 0)}，"
                f"跳过不完整新行 {result.get('skipped_incomplete_new', 0)}"
            )
            if args.mode == "fields":
                print(
                    f"字段缺口日期 {result.get('missing_dates', 0)} 个，"
                    f"BaoStock 返回 {result.get('returned_missing_dates', 0)} 个，"
                    f"未返回 {result.get('unreturned_missing_dates', 0)} 个。"
                )
            stalled = sum(1 for attempts in stalled_attempts.values() if attempts >= 2)
            if stalled:
                print(f"已临时跳过连续无改善股票 {stalled} 只。")
            if result.get("progress"):
                print(format_progress(result["progress"]))

            if int(result.get("requested") or 0) == 0:
                print("没有待补股票，任务完成。")
                break
            if args.batches == 0 or batch_number < max(1, args.batches):
                time.sleep(interval)
    except KeyboardInterrupt:
        print("\n收到停止信号，当前已提交批次不会回滚。")
    finally:
        print(
            f"累计成功 {totals['completed']} 只，失败 {totals['failed']} 只，"
            f"新增 {totals['inserted']} 条，更新 {totals['updated']} 条，"
            f"字段改善 {totals['improved']} 条，"
            f"跳过不完整新行 {totals['skipped_incomplete_new']} 条。"
        )


if __name__ == "__main__":
    main()
