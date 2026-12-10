import unittest

import pandas as pd

from app.experiments.pachegaon_forecast import (
    build_horizon_pairs,
    core_eligibility,
    split_chronological,
)
from app.experiments.pachegaon_phase2h import (
    recent_median_horizon_change,
    robust_past_trend_change,
)


class PachegaonPhase2HTests(unittest.TestCase):
    def test_exact_horizon_pairing_is_preserved(self):
        frame = pd.DataFrame({
            "timestamp": pd.to_datetime([
                "2021-01-01 00:00",
                "2021-01-01 01:00",
                "2021-01-01 06:00",
                "2021-01-01 07:00",
                "2021-01-02 00:00",
            ]),
            "numeric_reading": [471.0, 471.1, 471.6, 471.7, 472.0],
            "source_row": [1, 2, 3, 4, 5],
            "quality_flag": ["FINITE_UNVERIFIED"] * 5,
            "raw_reading": ["471.0", "471.1", "471.6", "471.7", "472.0"],
        })
        for horizon, expected in (
            (60, 1),
            (360, 1),
            (1440, 1),
        ):
            pairs = build_horizon_pairs(
                frame,
                core_eligibility(frame),
                horizon,
            )
            if not pairs.empty:
                differences = (
                    pairs["target_timestamp"]
                    - pairs["origin_timestamp"]
                )
                self.assertTrue(
                    (differences
                     == pd.Timedelta(minutes=horizon)).all()
                )

    def test_median_candidate_uses_only_past_horizon_changes(self):
        frame = pd.DataFrame({
            "timestamp": pd.to_datetime([
                "2021-01-01 00:00",
                "2021-01-01 01:00",
                "2021-01-01 02:00",
                "2021-01-01 03:00",
            ]),
            "numeric_reading": [100.0, 101.0, 103.0, 999.0],
            "source_row": [1, 2, 3, 4],
            "quality_flag": ["FINITE_UNVERIFIED"] * 4,
            "raw_reading": ["100", "101", "103", "999"],
        })
        predictor = recent_median_horizon_change(
            frame,
            6,
            60,
        )

        prediction_before_future_spike = predictor(
            pd.Timestamp("2021-01-01 02:00")
        )
        prediction_after_spike = predictor(
            pd.Timestamp("2021-01-01 03:00")
        )

        self.assertEqual(
            prediction_before_future_spike,
            1.5,
        )
        self.assertEqual(
            prediction_after_spike,
            2.0,
        )

    def test_robust_trend_candidate_is_past_only(self):
        frame = pd.DataFrame({
            "timestamp": pd.to_datetime([
                "2021-01-01 00:00",
                "2021-01-01 01:00",
                "2021-01-01 02:00",
                "2021-01-01 03:00",
            ]),
            "numeric_reading": [100.0, 101.0, 102.0, 999.0],
            "source_row": [1, 2, 3, 4],
            "quality_flag": ["FINITE_UNVERIFIED"] * 4,
            "raw_reading": ["100", "101", "102", "999"],
        })
        predictor = robust_past_trend_change(
            frame,
            24,
            60,
        )

        before = predictor(
            pd.Timestamp("2021-01-01 02:00")
        )
        after = predictor(
            pd.Timestamp("2021-01-01 03:00")
        )

        self.assertEqual(before, 1.0)
        self.assertGreater(after, before)

    def test_phase2h_split_has_no_target_overlap(self):
        for horizon in (60, 360, 1440):
            origins = pd.date_range(
                "2021-01-01",
                periods=100,
                freq="h",
            )
            pairs = pd.DataFrame({
                "origin_timestamp": origins,
                "target_timestamp": (
                    origins
                    + pd.Timedelta(minutes=horizon)
                ),
            })
            split = split_chronological(pairs)

            train_targets = set(split.train["target_timestamp"])
            validation_targets = set(
                split.validation["target_timestamp"]
            )
            test_targets = set(split.test["target_timestamp"])

            self.assertTrue(
                train_targets.isdisjoint(validation_targets)
            )
            self.assertTrue(
                validation_targets.isdisjoint(test_targets)
            )
            self.assertTrue(
                train_targets.isdisjoint(test_targets)
            )
            for partition in (
                split.train,
                split.validation,
                split.test,
            ):
                if not partition.empty:
                    differences = (
                        partition["target_timestamp"]
                        - partition["origin_timestamp"]
                    )
                    self.assertTrue(
                        (
                            differences
                            == pd.Timedelta(minutes=horizon)
                        ).all()
                    )


if __name__ == "__main__":
    unittest.main()
