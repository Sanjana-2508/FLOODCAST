import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from app.services.synthetic_rainfall_scenarios import (  # noqa: E402
    SCENARIO_PROFILES,
    write_synthetic_rainfall_scenario,
)


def main() -> None:
    results = []
    for scenario_id in SCENARIO_PROFILES:
        result = write_synthetic_rainfall_scenario(
            scenario_id=scenario_id,
            root=ROOT,
        )
        results.append(result)

    report_lines = [
        "# FloodCast Phase 4B Synthetic Indian Rainfall Scenarios",
        "",
        "## Status",
        "",
        "These datasets are illustrative synthetic rainfall scenarios.",
        "They are not calibrated Indian basin observations.",
        "They must not be treated as CWC/KWD observations or flood events.",
        "",
        "## Profiles",
        "",
        "- Normal Monsoon: 0.00-8.00 mm/hour, illustrative",
        "- Heavy Rainfall: 3.00-30.00 mm/hour, illustrative",
        "- Extreme Rainfall: 15.00-70.00 mm/hour, illustrative",
        "",
        "The triangular distribution mode differs by scenario:",
        "2 mm, 12 mm and 38 mm/hour respectively.",
        "",
        "## Outputs",
        "",
    ]
    for result in results:
        report_lines.append(
            f"- `{result['filename']}`: "
            f"{result['record_count']} hourly records "
            f"(seed {SCENARIO_PROFILES[result['scenario_id']]['seed']})"
        )

    report_lines.extend([
        "",
        "## Limitations",
        "",
        "- No Pachegaon or other real station is represented.",
        "- No Pachegaon water levels are generated.",
        "- No official flood thresholds or event labels are generated.",
        "- No flood probability or operational warning is produced.",
        "- Missing observations are not represented or filled.",
        "- The values are not calibrated historical rainfall measurements.",
        "",
        "## Reproducibility",
        "",
        "The fixed seed for each profile produces the same rainfall sequence.",
        "The generation timestamp and scenario assumptions are stored explicitly.",
    ])

    report_path = (
        ROOT
        / "data"
        / "synthetic"
        / "phase4b_scenario_report.md"
    )
    report_path.write_text(
        "\n".join(report_lines),
        encoding="utf-8",
    )

    print(
        "\n".join(
            f"{item['filename']} {item['record_count']}"
            for item in results
        )
    )


if __name__ == "__main__":
    main()
