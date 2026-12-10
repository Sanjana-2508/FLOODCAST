import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from app.experiments.pachegaon_forecast import (  # noqa: E402
    PACHEGAON_INPUT,
    PACHEGAON_STATION,
    load_pachegaon_observations,
)
from app.experiments.pachegaon_phase2h import (  # noqa: E402
    build_phase2h_evaluation,
)


OUTPUT_DIR = (
    ROOT
    / "experiments"
    / "pachegaon_godavari"
    / "phase_2h"
)
BASELINE_METRICS = (
    ROOT
    / "experiments"
    / "pachegaon_godavari"
    / "pachegaon_metrics.json"
)


def main() -> None:
    frame = load_pachegaon_observations(PACHEGAON_INPUT)
    horizons = {}

    for horizon_minutes in (60, 360, 1440):
        horizons[
            "1h" if horizon_minutes == 60
            else "6h" if horizon_minutes == 360
            else "24h"
        ] = build_phase2h_evaluation(
            frame,
            horizon_minutes,
        )

    with BASELINE_METRICS.open(
        "r",
        encoding="utf-8",
    ) as baseline_file:
        baseline = json.load(baseline_file)

    report = {
        "station": PACHEGAON_STATION,
        "input": str(PACHEGAON_INPUT.relative_to(ROOT)),
        "phase": "2H",
        "fixed_comparison_baseline": str(
            BASELINE_METRICS.relative_to(ROOT)
        ),
        "policy": (
            "Past-observation-only candidates; hyperparameters "
            "selected by validation MAE; test set used only for "
            "the selected candidate's final evaluation."
        ),
        "horizons": horizons,
        "fixed_baseline_metrics": (
            baseline["variants"]["core"]
        ),
    }

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    metrics_path = OUTPUT_DIR / "phase2h_metrics.json"
    metrics_path.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )

    lines = [
        "# Pachegaon Phase 2H Experimental Time-Series Baselines",
        "",
        f"Station: `{PACHEGAON_STATION}`",
        f"Input: `{PACHEGAON_INPUT.relative_to(ROOT)}`",
        "",
        "## Method",
        "- Persistence remains the fixed Phase 2G baseline.",
        "- Candidates use only eligible Pachegaon observations "
        "with timestamps at or before the forecast origin.",
        "- Candidate windows are selected only by validation MAE.",
        "- The test partition is not used for candidate selection.",
        "- Suspicious transitions remain in the core test set.",
        "",
        "## Phase 2H results",
    ]

    for horizon_name, result in horizons.items():
        selected = result["hyperparameter_selection"]
        test = result["test_metrics"]
        lines.extend([
            "",
            f"### {horizon_name}",
            (
                f"- Selected: `{selected['selected_candidate']}` "
                f"(validation MAE {selected['validation_mae_m']:.6f} m)"
            ),
            (
                f"- Test: MAE={test['mae_m']:.6f} m, "
                f"RMSE={test['rmse_m']:.6f} m, "
                f"median={test['median_absolute_error_m']:.6f} m, "
                f"P90={test['p90_absolute_error_m']:.6f} m, "
                f"P95={test['p95_absolute_error_m']:.6f} m"
            ),
        ])
        fixed = baseline["variants"]["core"][horizon_name]["metrics"]["models"]
        lines.append("- Fixed Phase 2G test metrics:")
        for name, metrics in fixed.items():
            lines.append(
                f"  - {name}: MAE={metrics['mae_m']:.6f} m, "
                f"RMSE={metrics['rmse_m']:.6f} m"
            )

    lines.extend([
        "",
        "## Limitations",
        "- This is an experimental baseline comparison.",
        "- It does not establish flood-risk warning accuracy.",
        "- Measurement convention and authoritative thresholds remain "
        "unverified.",
        "- Abrupt source readings remain in the complete core test set.",
    ])

    (OUTPUT_DIR / "phase2h_report.md").write_text(
        "\n".join(lines),
        encoding="utf-8",
    )

    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
