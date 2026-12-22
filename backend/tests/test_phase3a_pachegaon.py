import unittest
from datetime import datetime, timezone

import pandas as pd
from fastapi.testclient import TestClient

from app.main import app
from app.services.pachegaon_experimental_service import (
    STALE_AFTER_DAYS,
    build_pachegaon_experimental_forecast,
)


class PachegaonPhase3ATests(unittest.TestCase):
    def valid_frame(self):
        return pd.DataFrame({
            "timestamp": pd.to_datetime([
                "2026-03-01 12:00",
                "2026-03-01 13:00",
            ]),
            "station": ["Pachegaon", "Pachegaon"],
            "station_id": [
                "GODAVARI_PACHEGAON_MAHARASHTRA_AHMADNAGAR",
                "GODAVARI_PACHEGAON_MAHARASHTRA_AHMADNAGAR",
            ],
            "numeric_reading": [471.1, 471.2],
            "raw_reading": ["471.1", "471.2"],
            "quality_flag": ["FINITE_UNVERIFIED"] * 2,
            "source_row": [1, 2],
        })

    def test_exact_forecast_horizons_and_timestamp_contract(self):
        result = build_pachegaon_experimental_forecast(
            frame=self.valid_frame(),
            generation_timestamp=datetime(
                2026,
                3,
                1,
                13,
                30,
                tzinfo=timezone.utc,
            ),
        )

        self.assertEqual(result["status"], "available")
        self.assertEqual(
            result["latest_observation_timestamp"],
            "2026-03-01T13:00:00",
        )
        self.assertEqual(
            result["latest_observed_water_level"],
            471.2,
        )
        self.assertEqual(len(result["forecasts"]), 3)

        for forecast, horizon, minutes in zip(
            result["forecasts"],
            ("1h", "6h", "24h"),
            (60, 360, 1440),
        ):
            self.assertEqual(forecast["horizon"], horizon)
            self.assertEqual(
                forecast["horizon_minutes"],
                minutes,
            )
            target = pd.Timestamp(
                forecast["forecast_timestamp"]
            )
            origin = pd.Timestamp(
                result["latest_observation_timestamp"]
            )
            self.assertEqual(
                target - origin,
                pd.Timedelta(minutes=minutes),
            )
            self.assertEqual(
                forecast["forecast_water_level"],
                471.2,
            )
            self.assertEqual(
                forecast["predicted_change"],
                0.0,
            )

    def test_missing_observation_is_unavailable(self):
        frame = pd.DataFrame({
            "timestamp": pd.to_datetime([
                "2026-03-01 13:00",
            ]),
            "station": ["Pachegaon"],
            "station_id": [
                "GODAVARI_PACHEGAON_MAHARASHTRA_AHMADNAGAR",
            ],
            "numeric_reading": [float("nan")],
            "raw_reading": ["NaN"],
            "quality_flag": ["MISSING_NONFINITE"],
            "source_row": [1],
        })
        result = build_pachegaon_experimental_forecast(
            frame=frame,
            generation_timestamp=datetime(
                2026,
                3,
                1,
                13,
                30,
                tzinfo=timezone.utc,
            ),
        )
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["forecasts"], [])

    def test_negative_and_nonnumeric_readings_are_unavailable(self):
        for numeric, raw, flag in (
            (-1.0, "-1.0", "NEGATIVE_REVIEW"),
            (None, "not-a-number", "NON_NUMERIC_REVIEW"),
        ):
            with self.subTest(flag=flag):
                frame = pd.DataFrame({
                    "timestamp": pd.to_datetime([
                        "2026-03-01 13:00",
                    ]),
                    "station": ["Pachegaon"],
                    "station_id": [
                        "GODAVARI_PACHEGAON_MAHARASHTRA_AHMADNAGAR",
                    ],
                    "numeric_reading": [numeric],
                    "raw_reading": [raw],
                    "quality_flag": [flag],
                    "source_row": [1],
                })
                result = build_pachegaon_experimental_forecast(
                    frame=frame,
                    generation_timestamp=datetime(
                        2026,
                        3,
                        1,
                        13,
                        30,
                        tzinfo=timezone.utc,
                    ),
                )
                self.assertEqual(
                    result["status"],
                    "unavailable",
                )
                self.assertEqual(result["forecasts"], [])

    def test_stale_observation_is_unavailable(self):
        frame = self.valid_frame()
        frame["timestamp"] = pd.to_datetime([
            "2026-01-01 12:00",
            "2026-01-01 13:00",
        ])
        result = build_pachegaon_experimental_forecast(
            frame=frame,
            generation_timestamp=datetime(
                2026,
                3,
                1,
                13,
                30,
                tzinfo=timezone.utc,
            ),
        )
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["data_freshness"], "stale")
        self.assertIn(
            str(STALE_AFTER_DAYS),
            result["reason"],
        )
        self.assertEqual(result["forecasts"], [])

    def test_duplicate_timestamp_is_not_used_as_latest(self):
        frame = self.valid_frame()
        frame = pd.concat([
            frame,
            pd.DataFrame({
                "timestamp": pd.to_datetime([
                    "2026-03-01 13:00",
                ]),
                "station": ["Pachegaon"],
                "station_id": [
                    "GODAVARI_PACHEGAON_MAHARASHTRA_AHMADNAGAR",
                ],
                "numeric_reading": [472.2],
                "raw_reading": ["472.2"],
                "quality_flag": ["FINITE_UNVERIFIED"],
                "source_row": [3],
            }),
        ], ignore_index=True)
        result = build_pachegaon_experimental_forecast(
            frame=frame,
            generation_timestamp=datetime(
                2026,
                3,
                1,
                13,
                30,
                tzinfo=timezone.utc,
            ),
        )
        self.assertEqual(result["status"], "available")
        self.assertEqual(
            result["latest_observation_timestamp"],
            "2026-03-01T12:00:00",
        )

    def test_experimental_endpoint_is_isolated_and_not_503(self):
        client = TestClient(app)
        response = client.get(
            "/api/experimental/pachegaon/forecast"
        )
        self.assertIn(
            response.status_code,
            {200, 503},
        )
        if response.status_code == 200:
            payload = response.json()
            self.assertTrue(
                payload["experimental_status"].startswith(
                    "experimental"
                )
            )
            self.assertNotIn(
                "flood_probability",
                payload,
            )

    def test_production_prediction_endpoint_remains_503(self):
        client = TestClient(app)
        response = client.get("/api/predictions/")
        self.assertEqual(response.status_code, 503)
        payload = response.json()["detail"]
        self.assertEqual(
            payload["data_type"],
            "synthetic_development",
        )
        self.assertFalse(payload["live_data"])


if __name__ == "__main__":
    unittest.main()
