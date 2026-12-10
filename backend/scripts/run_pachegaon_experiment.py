import json
import sys
from pathlib import Path

import joblib


ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from app.experiments.pachegaon_forecast import (  # noqa: E402
    PACHEGAON_INPUT,
    PACHEGAON_STATION,
    PACHEGAON_2026_INPUT,
    FEATURE_COLUMNS,
    add_leakage_safe_features,
    build_horizon_pairs,
    calculate_suspicious_transition_threshold,
    core_eligibility,
    duplicate_timestamp_groups,
    evaluate_pairs,
    load_pachegaon_observations,
    load_pachegaon_2026_observations,
    split_chronological,
)
from sklearn.ensemble import (  # noqa: E402
    HistGradientBoostingRegressor,
    RandomForestRegressor,
)


OUTPUT_DIR = ROOT / "experiments" / "pachegaon_godavari"


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    frame = load_pachegaon_observations(PACHEGAON_INPUT)

    duplicate_groups = duplicate_timestamp_groups(frame)
    core_mask = core_eligibility(frame)

    later_2026 = load_pachegaon_2026_observations(
        PACHEGAON_2026_INPUT
    )

    core_training_pairs = build_horizon_pairs(
        frame,
        core_mask,
        60,
    )
    core_training_features = add_leakage_safe_features(
        core_training_pairs,
        frame.loc[core_mask].copy(),
    )
    core_training_split = split_chronological(
        core_training_features
    )
    training_end = (
        core_training_split.train["origin_timestamp"].max()
        if not core_training_split.train.empty
        else None
    )
    transition = calculate_suspicious_transition_threshold(
        frame,
        core_mask,
        end_timestamp=training_end,
    )

    report = {
        "station": PACHEGAON_STATION,
        "input": str(PACHEGAON_INPUT.relative_to(ROOT)),
        "source_rows": int(len(frame)),
        "duplicate_timestamp_rows": int(
            len(duplicate_groups)
        ),
        "duplicate_timestamp_groups": [
            {
                "timestamp": timestamp.isoformat(),
                "rows": [
                    int(row)
                    for row in group["source_row"].tolist()
                ],
            }
            for timestamp, group in frame[
                frame.duplicated(
                    ["timestamp"],
                    keep=False,
                )
            ].groupby("timestamp")
        ],
        "suspicious_transitions": {
            **transition,
            "scope": "1-hour 2021-2025 training-period observations",
            "training_only": True,
        },
        "variants": {},
        "2026_evaluation": {
            "available": not later_2026.empty,
            "rows": int(len(later_2026)),
            "station_metadata_match": (
                "not_merged"
                if not later_2026.empty
                else "no_2026_data"
            ),
            "note": (
                "The 2026 dataset is kept separate and was not used "
                "for training or leakage-sensitive test partitions."
            ),
        },
    }

    variant_name = "core"
    report["variants"][variant_name] = {}
    eligible_count = int(core_mask.sum())
    eligible_frame = frame.loc[core_mask].copy()

    for horizon in (60, 360, 1440):
        pairs = build_horizon_pairs(
            frame,
            core_mask,
            horizon,
        )
        feature_pairs = add_leakage_safe_features(
            pairs,
            eligible_frame,
        )
        split = split_chronological(feature_pairs)

        metrics = evaluate_pairs(feature_pairs, split)
        horizon_name = (
            "1h" if horizon == 60
            else "6h" if horizon == 360
            else "24h"
        )
        report["variants"][variant_name][horizon_name] = {
            "eligible_source_rows": eligible_count,
            "pair_count": int(len(feature_pairs)),
            "split": {
                "train_bounds": split.train_bounds,
                "validation_bounds": split.validation_bounds,
                "test_bounds": split.test_bounds,
            },
            "metrics": metrics,
        }

        model_dir = (
            OUTPUT_DIR
            / "models"
            / "core"
        )
        model_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        train = feature_pairs.merge(
            split.train[
                ["origin_timestamp", "target_timestamp"]
            ],
            on=["origin_timestamp", "target_timestamp"],
            how="inner",
        )
        test = feature_pairs.merge(
            split.test[
                ["origin_timestamp", "target_timestamp"]
            ],
            on=["origin_timestamp", "target_timestamp"],
            how="inner",
        )
        X_train = train[FEATURE_COLUMNS].astype(float)
        y_train = train["target_change"].astype(float)

        rf = RandomForestRegressor(
            n_estimators=200,
            min_samples_leaf=5,
            random_state=42,
            n_jobs=-1,
        )
        rf.fit(X_train, y_train)
        joblib.dump(
            rf,
            model_dir / f"random_forest_{horizon}m.joblib",
        )

        hgb = HistGradientBoostingRegressor(
            learning_rate=0.05,
            max_iter=200,
            l2_regularization=1.0,
            random_state=42,
        )
        hgb.fit(X_train, y_train)
        joblib.dump(
            hgb,
            model_dir / f"hgb_{horizon}m.joblib",
        )

    report["conservative_experiment"] = {
        "status": "exploratory_not_independently_evaluated",
        "reason": (
            "The historical full-dataset anomaly filter was removed "
            "from primary holdout evaluation. Any future conservative "
            "variant must derive the threshold and eligibility decisions "
            "without validation/test observations."
        ),
        "training_threshold": transition,
    }

    (OUTPUT_DIR / "pachegaon_metrics.json").write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )

    lines = [
        "# Pachegaon Experimental Forecast Report",
        "",
        f"Station: `{PACHEGAON_STATION}`",
        f"Input: `{PACHEGAON_INPUT.relative_to(ROOT)}`",
        "",
        "## Eligibility",
        f"- Source rows: {report['source_rows']}",
        f"- Duplicate timestamp rows: {report['duplicate_timestamp_rows']}",
        f"- Suspicious transition threshold: "
        f"{transition['threshold_m']:.6f} m",
        f"- Suspicious transitions: "
        f"{transition['suspicious_transition_count']}",
        "",
        "## Metrics",
    ]
    for variant_name, horizon_results in report["variants"].items():
        lines.append("")
        lines.append(f"### {variant_name}")
        for horizon_name, result in horizon_results.items():
            lines.append(
                f"- {horizon_name}: pair_count="
                f"{result['pair_count']}, "
                f"train={result['metrics']['train_count']}, "
                f"validation={result['metrics']['validation_count']}, "
                f"test={result['metrics']['test_count']}"
            )
            for model_name, metrics in result["metrics"]["models"].items():
                lines.append(
                    f"  - {model_name}: MAE={metrics['mae_m']:.6f} m, "
                    f"RMSE={metrics['rmse_m']:.6f} m"
                    f", median_abs={metrics['median_absolute_error_m']:.6f} m"
                    f", P90_abs={metrics['p90_absolute_error_m']:.6f} m"
                    f", P95_abs={metrics['p95_absolute_error_m']:.6f} m"
                    f", max_abs={metrics['max_absolute_error_m']:.6f} m"
                )

    lines.extend(
        [
            "",
            "## Conservative/anomaly experiment",
            "- Status: exploratory and not independently evaluated.",
            "- The threshold was derived only from exact 1-hour observations "
            "in the core chronological training partition.",
            "- Conservative holdout metrics are not reported because "
            "excluding test-period transitions would create selection bias.",
            "",
            "## Limitations",
            "- Measurement convention remains unverified.",
            "- No authoritative flood thresholds were used.",
            "- The 2026 file is not merged into training.",
            "- This is an experimental benchmark, not an operational warning model.",
        ]
    )
    (OUTPUT_DIR / "pachegaon_report.md").write_text(
        "\n".join(lines),
        encoding="utf-8",
    )

    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
