import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from app.services.synthetic_rainfall_analysis import (  # noqa: E402
    analyze_all_synthetic_scenarios,
)


OUTPUT_DIR = (
    ROOT
    / "data"
    / "synthetic"
    / "phase4c"
)


def main() -> None:
    analysis = analyze_all_synthetic_scenarios(ROOT)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    metrics_path = OUTPUT_DIR / "phase4c_metrics.json"
    metrics_path.write_text(
        json.dumps(analysis, indent=2),
        encoding="utf-8",
    )

    lines = [
        "# FloodCast Phase 4C Experimental Synthetic Rainfall Analysis",
        "",
        "## Status",
        "",
        "Experimental and synthetic only.",
        "The metrics are not calibrated to actual Indian basin behavior.",
        "",
        "## Illustrative intensity bands",
        "",
        "- `over_1_mm`: rainfall exceeding 1.0 mm/hour",
        "- `over_5_mm`: rainfall exceeding 5.0 mm/hour",
        "- `over_15_mm`: rainfall exceeding 15.0 mm/hour",
        "- `over_30_mm`: rainfall exceeding 30.0 mm/hour",
        "",
        "These bands are illustrative scenario labels.",
        "They are not IMD, CWC or flood-danger thresholds.",
        "",
        "## Scenario comparison",
        "",
    ]

    for scenario_id in (
        "normal_monsoon",
        "heavy_rainfall",
        "extreme_rainfall",
    ):
        scenario = analysis["scenarios"][scenario_id]
        lines.append(f"### {scenario_id}")
        if scenario["status"] != "available":
            lines.append("- Status: unavailable")
            for issue in scenario["issues"]:
                lines.append(f"- Issue: {issue}")
            lines.append("")
            continue

        metrics = scenario["metrics"]
        lines.extend([
            f"- Record count: {metrics['record_count']}",
            (
                "- Total cumulative rainfall: "
                f"{metrics['total_cumulative_rainfall_mm']:.2f} mm"
            ),
            (
                "- Mean hourly rainfall: "
                f"{metrics['mean_hourly_rainfall_mm']:.2f} mm/hour"
            ),
            (
                "- Maximum hourly rainfall: "
                f"{metrics['maximum_hourly_rainfall_mm']:.2f} mm/hour"
            ),
            (
                "- Maximum 3-hour rolling accumulation: "
                f"{metrics['maximum_rolling_3_hour_mm']:.2f} mm"
            ),
            (
                "- Maximum 6-hour rolling accumulation: "
                f"{metrics['maximum_rolling_6_hour_mm']:.2f} mm"
            ),
            (
                "- Zero-rainfall hours: "
                f"{metrics['zero_rainfall_hours']}"
            ),
        ])
        for band, count in (
            metrics["illustrative_intensity_band_counts"].items()
        ):
            lines.append(
                f"- Hours {band.replace('_', ' ')}: {count}"
            )
        lines.append("")

    lines.extend([
        "## Limitations",
        "",
        "- These are fixed synthetic scenario outputs.",
        "- No Pachegaon readings were used for calibration.",
        "- No river water levels or discharge values were generated.",
        "- No flood probabilities, event labels or operational alerts are produced.",
        "- Missing rainfall is reported as unavailable; it is never converted to zero.",
    ])

    report_path = OUTPUT_DIR / "phase4c_report.md"
    report_path.write_text(
        "\n".join(lines),
        encoding="utf-8",
    )

    print(json.dumps(analysis, indent=2))


if __name__ == "__main__":
    main()
