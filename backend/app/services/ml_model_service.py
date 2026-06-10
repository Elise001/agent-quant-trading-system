from __future__ import annotations

import json
import pickle
from datetime import date
from importlib import import_module
from importlib.util import find_spec
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import BACKEND_ROOT
from app.core.time import beijing_now
from app.db.models import MlModelVersionRecord, MlSampleRecord
from app.schemas.common import new_run_id
from app.schemas.market_packet import MarketPacket

CLASSIFICATION_TARGETS = ("hit_1d", "hit_3d", "hit_5d")
REGRESSION_TARGETS = ("return_1d", "return_3d", "return_5d")
ALL_TARGETS = (*CLASSIFICATION_TARGETS, *REGRESSION_TARGETS)
MIN_TRAINING_SAMPLES = 6
MIN_PUBLISHABLE_SAMPLES = 100
MIN_FEATURE_COVERAGE = 0.8
MIN_CLASSIFICATION_ACCURACY = 0.5
MIN_T5_LABEL_COVERAGE = 0.8


class MlModelTrainingService:
    def __init__(self, db: Session, *, artifact_root: Path | None = None):
        self.db = db
        self.artifact_root = artifact_root or BACKEND_ROOT / "artifacts" / "ml"

    def train(self, samples: list[MlSampleRecord]) -> dict[str, Any]:
        engine = self._select_engine()
        if engine is None:
            return {
                "name": "model_training",
                "status": "ML_DEPENDENCIES_MISSING",
                "sample_count": len(samples),
                "available_engines": [],
                "target_names": list(ALL_TARGETS),
                "message": "LightGBM/XGBoost 均不可用，未训练生产模型。请安装 backend/requirements-ml.txt。",
            }
        dataset = self._dataset(samples)
        if len(dataset["rows"]) < MIN_TRAINING_SAMPLES:
            return {
                "name": "model_training",
                "status": "INSUFFICIENT_SAMPLES",
                "sample_count": len(dataset["rows"]),
                "available_engines": [engine],
                "target_names": list(ALL_TARGETS),
                "message": f"可训练样本少于 {MIN_TRAINING_SAMPLES} 条，未训练模型。",
            }
        feature_coverage = (dataset.get("feature_coverage") or {}).get("ratio") or 0.0
        if feature_coverage < MIN_FEATURE_COVERAGE:
            return {
                "name": "model_training",
                "status": "INSUFFICIENT_FEATURE_COVERAGE",
                "sample_count": len(dataset["rows"]),
                "available_engines": [engine],
                "target_names": list(ALL_TARGETS),
                "feature_coverage": dataset.get("feature_coverage"),
                "message": f"特征覆盖率低于 {MIN_FEATURE_COVERAGE:.0%}，未训练模型。",
            }
        missing_targets = [target for target in ALL_TARGETS if target not in dataset["targets"]]
        if missing_targets:
            return {
                "name": "model_training",
                "status": "INSUFFICIENT_LABELS",
                "sample_count": len(dataset["rows"]),
                "available_engines": [engine],
                "target_names": list(ALL_TARGETS),
                "missing_targets": missing_targets,
                "message": "样本缺少多周期分类或回归标签，未训练模型。",
            }
        for target in CLASSIFICATION_TARGETS:
            values = [row[target] for row in dataset["targets"][target]]
            if len(set(values)) < 2:
                return {
                    "name": "model_training",
                    "status": "INSUFFICIENT_LABEL_VARIANCE",
                    "sample_count": len(dataset["rows"]),
                    "available_engines": [engine],
                    "target_names": list(ALL_TARGETS),
                    "message": f"{target} 只有单一类别，无法训练分类模型。",
                }

        model_id = f"ml-{beijing_now().strftime('%Y%m%d%H%M%S')}-{new_run_id()[:8]}"
        artifact_dir = self.artifact_root / model_id
        artifact_dir.mkdir(parents=True, exist_ok=True)
        feature_names = dataset["feature_names"]
        x = np.asarray([[row["features"].get(name, 0.0) for name in feature_names] for row in dataset["rows"]])
        split_index = max(1, int(len(x) * 0.8))
        if split_index >= len(x):
            split_index = len(x) - 1
        train_index = np.arange(0, split_index)
        validation_index = np.arange(split_index, len(x))
        walk_forward_folds = self._walk_forward_indices(len(x))
        submodels = []
        metrics: dict[str, Any] = {
            "engine": engine,
            "targets": {},
            "validation": "time_split_80_20",
            "validation_method": "walk_forward_plus_holdout",
            "sample_quality": {
                "sample_count": len(dataset["rows"]),
                "feature_count": len(feature_names),
                "feature_coverage": dataset["feature_coverage"],
                "label_coverage": dataset["label_coverage"],
            },
        }
        validation_outputs: dict[str, np.ndarray] = {}
        for target in ALL_TARGETS:
            y = np.asarray([row[target] for row in dataset["targets"][target]])
            model = self._build_model(engine, target_type="classification" if target in CLASSIFICATION_TARGETS else "regression")
            model.fit(x[train_index], y[train_index])
            target_type = "classification" if target in CLASSIFICATION_TARGETS else "regression"
            artifact_path = artifact_dir / f"{target}.pkl"
            with artifact_path.open("wb") as f:
                pickle.dump(model, f)
            target_metrics = self._target_metrics(model, x[validation_index], y[validation_index], target_type)
            validation_outputs[target] = self._validation_prediction(model, x[validation_index], target_type)
            metrics["targets"][target] = target_metrics
            submodels.append(
                {
                    "target": target,
                    "type": target_type,
                    "engine": engine,
                    "artifact_path": str(artifact_path),
                    "metrics": target_metrics,
                }
            )
        metrics["offline_backtest"] = self._offline_backtest(
            validation_outputs=validation_outputs,
            y_return_5d=np.asarray([row["return_5d"] for row in dataset["targets"]["return_5d"]])[validation_index],
        )
        metrics["walk_forward"] = self._walk_forward_validation(
            engine=engine,
            x=x,
            dataset=dataset,
            folds=walk_forward_folds,
        )
        metrics["quality_gate"] = self._quality_gate(metrics)
        gate_passed = bool(metrics["quality_gate"]["passed"])

        metadata = {
            "model_id": model_id,
            "engine": engine,
            "feature_names": feature_names,
            "target_names": list(ALL_TARGETS),
            "submodels": submodels,
            "metrics": metrics,
        }
        with (artifact_dir / "metadata.json").open("w", encoding="utf-8") as f:
            json.dump(metadata, f, ensure_ascii=False, indent=2, default=str)
        record = MlModelVersionRecord(
            model_id=model_id,
            engine=engine,
            status="BACKTESTED" if gate_passed else "EXPERIMENT",
            review_status="PENDING_REVIEW",
            publish_status="DRAFT" if gate_passed else "EXPERIMENT",
            artifact_dir=str(artifact_dir),
            sample_count=len(dataset["rows"]),
            feature_names_json=feature_names,
            target_names_json=list(ALL_TARGETS),
            submodels_json=submodels,
            metrics_json=metrics,
            training_window_json=dataset["training_window"],
        )
        self.db.add(record)
        self.db.flush()
        return {
            "name": "model_training",
            "status": "SUCCESS",
            "sample_count": len(dataset["rows"]),
            "available_engines": [engine],
            "model_family": engine,
            "model_id": model_id,
            "artifact_dir": str(artifact_dir),
            "target_names": list(ALL_TARGETS),
            "submodels": submodels,
            "metrics": metrics,
            "publish_eligible": gate_passed,
            "message": "已训练 3 个分类模型和 3 个回归模型，等待人工审核发布。" if gate_passed else "模型已训练但未通过保守上线门槛，仅保留为实验结果。",
        }

    def _select_engine(self) -> str | None:
        if find_spec("lightgbm") is not None:
            return "LightGBM"
        if find_spec("xgboost") is not None:
            return "XGBoost"
        return None

    def _build_model(self, engine: str, *, target_type: str) -> Any:
        if engine == "LightGBM":
            lightgbm = import_module("lightgbm")
            klass = lightgbm.LGBMClassifier if target_type == "classification" else lightgbm.LGBMRegressor
            return klass(n_estimators=40, learning_rate=0.05, random_state=42, verbose=-1)
        xgboost = import_module("xgboost")
        if target_type == "classification":
            return xgboost.XGBClassifier(
                n_estimators=40,
                learning_rate=0.05,
                random_state=42,
                eval_metric="logloss",
            )
        return xgboost.XGBRegressor(n_estimators=40, learning_rate=0.05, random_state=42)

    def _dataset(self, samples: list[MlSampleRecord]) -> dict[str, Any]:
        rows = []
        feature_names: set[str] = set()
        target_rows: dict[str, list[dict[str, float]]] = {target: [] for target in ALL_TARGETS}
        dates = []
        for sample in sorted(samples, key=lambda item: item.trade_date):
            targets = self._targets(sample)
            if any(targets.get(target) is None for target in ALL_TARGETS):
                continue
            features = self._flatten_features(sample.feature_snapshot_json or {})
            if not features:
                continue
            feature_names.update(features)
            rows.append({"sample": sample, "features": features})
            dates.append(sample.trade_date)
            for target in ALL_TARGETS:
                target_rows[target].append({target: float(targets[target])})
        names = sorted(feature_names)
        return {
            "rows": rows,
            "feature_names": names,
            "targets": {target: values for target, values in target_rows.items() if len(values) == len(rows)},
            "feature_coverage": self._feature_coverage(rows, names),
            "label_coverage": self._label_coverage(samples, rows),
            "training_window": {
                "start": min(dates).isoformat() if dates else None,
                "end": max(dates).isoformat() if dates else None,
            },
        }

    def _feature_coverage(self, rows: list[dict[str, Any]], feature_names: list[str]) -> dict[str, Any]:
        total = len(rows) * max(len(feature_names), 1)
        covered = sum(1 for row in rows for name in feature_names if name in row["features"])
        return {
            "covered": covered,
            "total": total,
            "ratio": covered / max(total, 1),
        }

    def _label_coverage(self, samples: list[MlSampleRecord], rows: list[dict[str, Any]]) -> dict[str, Any]:
        mature_t5 = sum(1 for sample in samples if self._targets(sample).get("return_5d") is not None)
        return {
            "t5_labeled": mature_t5,
            "total_samples": len(samples),
            "training_rows": len(rows),
            "t5_ratio": mature_t5 / max(len(samples), 1),
        }

    def _targets(self, sample: MlSampleRecord) -> dict[str, float | None]:
        payload = sample.sample_json or {}
        returns = payload.get("returns") if isinstance(payload.get("returns"), dict) else payload
        result: dict[str, float | None] = {}
        for horizon in ("1d", "3d", "5d"):
            return_key = f"return_{horizon}"
            value = self._number(returns.get(return_key))
            result[return_key] = value
            result[f"hit_{horizon}"] = None if value is None else float(value > 0)
        return result

    def _flatten_features(self, payload: dict[str, Any], *, prefix: str = "") -> dict[str, float]:
        features: dict[str, float] = {}
        for key, value in payload.items():
            name = f"{prefix}.{key}" if prefix else str(key)
            if isinstance(value, dict):
                features.update(self._flatten_features(value, prefix=name))
            elif isinstance(value, bool):
                features[name] = 1.0 if value else 0.0
            elif isinstance(value, (int, float)) and not isinstance(value, bool):
                features[name] = float(value)
            elif isinstance(value, str):
                encoded = self._encode_known_string(name, value)
                if encoded is not None:
                    features[name] = encoded
        return features

    def _encode_known_string(self, name: str, value: str) -> float | None:
        maps = {
            "decision": {"REJECT": 0, "SELL": 1, "REDUCE": 2, "HOLD": 3, "CONDITIONAL_BUY": 4, "BUY": 5},
            "risk_level": {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "BLOCK": 3},
        }
        mapping = maps.get(name.split(".")[-1])
        if mapping is None:
            return None
        return float(mapping.get(value, 0))

    def _target_metrics(self, model: Any, x_validation: np.ndarray, y_validation: np.ndarray, target_type: str) -> dict[str, Any]:
        if len(y_validation) == 0:
            return {"validation_count": 0}
        if target_type == "classification":
            predictions = model.predict(x_validation)
            probabilities = self._predict_probability(model, x_validation)
            return {
                "validation_count": int(len(y_validation)),
                "accuracy": float(np.mean(predictions == y_validation)),
                "avg_probability": float(np.mean(probabilities)),
                "positive_rate": float(np.mean(y_validation)),
            }
        predictions = np.asarray(model.predict(x_validation), dtype=float)
        return {
            "validation_count": int(len(y_validation)),
            "mae": float(np.mean(np.abs(predictions - y_validation))),
            "mean_prediction": float(np.mean(predictions)),
            "mean_actual": float(np.mean(y_validation)),
        }

    def _validation_prediction(self, model: Any, x_validation: np.ndarray, target_type: str) -> np.ndarray:
        if len(x_validation) == 0:
            return np.asarray([])
        if target_type == "classification":
            return self._predict_probability(model, x_validation)
        return np.asarray(model.predict(x_validation), dtype=float).reshape(-1)

    def _offline_backtest(self, *, validation_outputs: dict[str, np.ndarray], y_return_5d: np.ndarray) -> dict[str, Any]:
        if len(y_return_5d) == 0:
            return {"status": "NO_VALIDATION_ROWS", "validation_count": 0}
        score = np.asarray(validation_outputs.get("hit_5d", []), dtype=float)
        pred_return = np.asarray(validation_outputs.get("return_5d", []), dtype=float)
        if len(score) != len(y_return_5d):
            return {"status": "MISSING_VALIDATION_PREDICTION", "validation_count": int(len(y_return_5d))}
        combined = score + pred_return
        threshold = float(np.median(combined))
        selected = y_return_5d[combined >= threshold]
        baseline = float(np.mean(y_return_5d))
        selected_return = float(np.mean(selected)) if len(selected) else 0.0
        win_rate = float(np.mean(selected > 0)) if len(selected) else 0.0
        max_drawdown = float(np.min(selected)) if len(selected) else 0.0
        return {
            "status": "SUCCESS",
            "validation_count": int(len(y_return_5d)),
            "selected_count": int(len(selected)),
            "coverage": float(len(selected) / max(len(y_return_5d), 1)),
            "baseline_avg_return": baseline,
            "selected_avg_return": selected_return,
            "excess_return": selected_return - baseline,
            "win_rate": win_rate,
            "max_drawdown": max_drawdown,
        }

    def _walk_forward_indices(self, row_count: int) -> list[tuple[np.ndarray, np.ndarray]]:
        if row_count < MIN_TRAINING_SAMPLES + 2:
            return []
        validation_size = max(1, row_count // 5)
        folds: list[tuple[np.ndarray, np.ndarray]] = []
        start = max(MIN_TRAINING_SAMPLES, validation_size)
        while start < row_count:
            end = min(row_count, start + validation_size)
            folds.append((np.arange(0, start), np.arange(start, end)))
            start = end
        return folds

    def _walk_forward_validation(
        self,
        *,
        engine: str,
        x: np.ndarray,
        dataset: dict[str, Any],
        folds: list[tuple[np.ndarray, np.ndarray]],
    ) -> dict[str, Any]:
        if not folds:
            return {"status": "INSUFFICIENT_ROWS", "fold_count": 0}
        hit_rows = dataset["targets"]["hit_5d"]
        return_rows = dataset["targets"]["return_5d"]
        accuracies = []
        selected_returns = []
        baseline_returns = []
        drawdowns = []
        coverage = []
        for train_index, validation_index in folds:
            if len(validation_index) == 0:
                continue
            y_hit = np.asarray([row["hit_5d"] for row in hit_rows])
            y_return = np.asarray([row["return_5d"] for row in return_rows])
            clf = self._build_model(engine, target_type="classification")
            reg = self._build_model(engine, target_type="regression")
            clf.fit(x[train_index], y_hit[train_index])
            reg.fit(x[train_index], y_return[train_index])
            prob = self._predict_probability(clf, x[validation_index])
            pred_return = np.asarray(reg.predict(x[validation_index]), dtype=float).reshape(-1)
            actual_return = y_return[validation_index]
            actual_hit = y_hit[validation_index]
            length = min(len(prob), len(pred_return), len(actual_return), len(actual_hit))
            if length == 0:
                continue
            prob = prob[:length]
            pred_return = pred_return[:length]
            actual_return = actual_return[:length]
            actual_hit = actual_hit[:length]
            selected = actual_return[(prob + pred_return) >= np.median(prob + pred_return)]
            accuracies.append(float(np.mean((prob >= 0.5) == actual_hit)))
            baseline_returns.append(float(np.mean(actual_return)))
            selected_returns.append(float(np.mean(selected)) if len(selected) else 0.0)
            drawdowns.append(float(np.min(selected)) if len(selected) else 0.0)
            coverage.append(float(len(selected) / max(length, 1)))
        if not accuracies:
            return {"status": "NO_VALIDATION_ROWS", "fold_count": 0}
        return {
            "status": "SUCCESS",
            "fold_count": len(accuracies),
            "avg_accuracy": float(np.mean(accuracies)),
            "avg_selected_return": float(np.mean(selected_returns)),
            "avg_baseline_return": float(np.mean(baseline_returns)),
            "avg_excess_return": float(np.mean(selected_returns) - np.mean(baseline_returns)),
            "max_drawdown": float(min(drawdowns)),
            "avg_coverage": float(np.mean(coverage)),
        }

    def _quality_gate(self, metrics: dict[str, Any]) -> dict[str, Any]:
        checks = []
        sample_quality = metrics.get("sample_quality") or {}
        coverage = sample_quality.get("feature_coverage") or {}
        checks.append(
            {
                "name": "minimum_samples",
                "passed": int(sample_quality.get("sample_count") or 0) >= MIN_PUBLISHABLE_SAMPLES,
                "actual": sample_quality.get("sample_count"),
                "required": MIN_PUBLISHABLE_SAMPLES,
            }
        )
        label_coverage = sample_quality.get("label_coverage") or {}
        checks.append(
            {
                "name": "t5_label_coverage",
                "passed": float(label_coverage.get("t5_ratio") or 0.0) >= MIN_T5_LABEL_COVERAGE,
                "actual": label_coverage.get("t5_ratio"),
                "required": MIN_T5_LABEL_COVERAGE,
            }
        )
        checks.append(
            {
                "name": "feature_coverage",
                "passed": float(coverage.get("ratio") or 0.0) >= MIN_FEATURE_COVERAGE,
                "actual": coverage.get("ratio"),
                "required": MIN_FEATURE_COVERAGE,
            }
        )
        for target in CLASSIFICATION_TARGETS:
            target_metrics = (metrics.get("targets") or {}).get(target) or {}
            checks.append(
                {
                    "name": f"{target}_accuracy",
                    "passed": float(target_metrics.get("accuracy") or 0.0) >= MIN_CLASSIFICATION_ACCURACY,
                    "actual": target_metrics.get("accuracy"),
                    "required": MIN_CLASSIFICATION_ACCURACY,
                }
            )
        backtest = metrics.get("offline_backtest") or {}
        checks.append(
            {
                "name": "offline_backtest_non_negative",
                "passed": backtest.get("status") == "SUCCESS" and float(backtest.get("selected_avg_return") or 0.0) >= 0.0,
                "actual": backtest.get("selected_avg_return"),
                "required": 0.0,
            }
        )
        checks.append(
            {
                "name": "offline_backtest_beats_baseline",
                "passed": backtest.get("status") == "SUCCESS" and float(backtest.get("excess_return") or 0.0) >= 0.0,
                "actual": backtest.get("excess_return"),
                "required": 0.0,
            }
        )
        walk_forward = metrics.get("walk_forward") or {}
        checks.append(
            {
                "name": "walk_forward_beats_baseline",
                "passed": walk_forward.get("status") == "SUCCESS"
                and float(walk_forward.get("avg_excess_return") or 0.0) >= 0.0,
                "actual": walk_forward.get("avg_excess_return"),
                "required": 0.0,
            }
        )
        return {
            "passed": all(item["passed"] for item in checks),
            "checks": checks,
            "policy": "conservative_v1",
        }

    def _predict_probability(self, model: Any, x: np.ndarray) -> np.ndarray:
        if hasattr(model, "predict_proba"):
            proba = model.predict_proba(x)
            if getattr(proba, "ndim", 1) == 2 and proba.shape[1] > 1:
                return np.asarray(proba[:, 1], dtype=float)
            return np.asarray(proba, dtype=float).reshape(-1)
        raw = np.asarray(model.predict(x), dtype=float).reshape(-1)
        return np.clip(raw, 0.0, 1.0)

    def _number(self, value: Any) -> float | None:
        if value in (None, ""):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None


class MlSignalService:
    def __init__(self, db: Session):
        self.db = db

    def predict(self, packet: MarketPacket) -> dict[str, Any] | None:
        try:
            model = self.db.scalar(
                select(MlModelVersionRecord)
                .where(MlModelVersionRecord.publish_status == "PUBLISHED")
                .order_by(MlModelVersionRecord.published_at.desc().nullslast(), MlModelVersionRecord.created_at.desc())
                .limit(1)
            )
        except SQLAlchemyError:
            return None
        if model is None:
            return None
        try:
            return self._predict_with_model(model, packet)
        except Exception as exc:
            return {
                "status": "ML_SIGNAL_UNAVAILABLE",
                "model_id": model.model_id,
                "error_message": str(exc),
            }

    def _predict_with_model(self, model: MlModelVersionRecord, packet: MarketPacket) -> dict[str, Any]:
        features = MlModelTrainingService(self.db)._flatten_features(self._packet_features(packet))
        feature_names = list(model.feature_names_json or [])
        covered = [name for name in feature_names if name in features]
        x = np.asarray([[features.get(name, 0.0) for name in feature_names]])
        output: dict[str, Any] = {
            "status": "SUCCESS",
            "model_id": model.model_id,
            "engine": model.engine,
            "feature_coverage": {
                "covered": len(covered),
                "total": len(feature_names),
                "ratio": len(covered) / max(len(feature_names), 1),
            },
        }
        explainability = []
        for submodel in model.submodels_json or []:
            target = submodel.get("target")
            artifact_path = submodel.get("artifact_path")
            if not target or not artifact_path:
                continue
            with Path(artifact_path).open("rb") as f:
                estimator = pickle.load(f)
            if target.startswith("hit_"):
                probability = MlModelTrainingService(self.db)._predict_probability(estimator, x)[0]
                output[f"hit_prob_{target.split('_')[1]}"] = float(np.clip(probability, 0.0, 1.0))
            elif target.startswith("return_"):
                prediction = np.asarray(estimator.predict(x), dtype=float).reshape(-1)[0]
                output[f"pred_return_{target.split('_')[1]}"] = float(prediction)
            explainability.append({"target": target, "engine": submodel.get("engine"), "metrics": submodel.get("metrics")})
        output["explainability"] = explainability
        for key in ("1d", "3d", "5d"):
            output.setdefault(f"hit_prob_{key}", None)
            output.setdefault(f"pred_return_{key}", None)
        return output

    def _packet_features(self, packet: MarketPacket) -> dict[str, Any]:
        return {
            "price": packet.price.model_dump(),
            "technical": packet.technical.model_dump(),
            "capital_flow": packet.capital_flow.model_dump(),
            "market_context": packet.market_context.model_dump(),
            "metadata": packet.metadata.model_dump(exclude={"raw_snapshot_ref"}),
        }
