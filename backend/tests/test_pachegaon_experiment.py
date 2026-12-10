import math
import unittest

import pandas as pd

from app.experiments.pachegaon_forecast import (
    add_leakage_safe_features,
    build_horizon_pairs,
    calculate_suspicious_transition_threshold,
    conservative_eligibility,
    core_eligibility,
    duplicate_timestamp_groups,
    split_chronological,
)


class PachegaonExperimentTests(unittest.TestCase):
    def test_exact_horizon_pairing(self):
        frame = pd.DataFrame({
            "timestamp": [
                pd.Timestamp("2021-01-01 00:00"),
                pd.Timestamp("2021-01-01 01:00"),
                pd.Timestamp("2021-01-01 06:00"),
                pd.Timestamp("2021-01-01 07:00"),
            ],
            "numeric_reading": [471.1, 471.2, 471.3, 471.4],
            "source_row": [1, 2, 3, 4],
            "quality_flag": ["FINITE_UNVERIFIED"] * 4,
            "raw_reading": ["471.1", "471.2", "471.3", "471.4"],
        })

        eligible = core_eligibility(frame)
        pairs = build_horizon_pairs(
            frame,
            eligible,
            60,
        )

        self.assertEqual(len(pairs), 2)
        self.assertAlmostEqual(
            pairs.iloc[0]["target_change"],
            0.1,
            places=12,
        )

    def test_duplicate_timestamps_are_not_silently_removed(self):
        frame = pd.DataFrame({
            "timestamp": [
                pd.Timestamp("2021-01-01 00:00"),
                pd.Timestamp("2021-01-01 00:00"),
                pd.Timestamp("2021-01-01 01:00"),
            ],
            "numeric_reading": [471.1, 471.2, 471.3],
            "source_row": [1, 2, 3],
            "quality_flag": ["FINITE_UNVERIFIED"] * 3,
            "raw_reading": ["471.1", "471.2", "471.3"],
        })

        duplicate_groups = duplicate_timestamp_groups(frame)
        core_mask = core_eligibility(frame)

        self.assertEqual(len(duplicate_groups), 2)
        self.assertFalse(core_mask.iloc[0])
        self.assertFalse(core_mask.iloc[1])
        self.assertTrue(core_mask.iloc[2])

    def test_missing_and_nonfinite_values_are_ineligible(self):
        frame = pd.DataFrame({
            "timestamp": pd.to_datetime([
                "2021-01-01 00:00",
                "2021-01-01 01:00",
                "2021-01-01 02:00",
            ]),
            "numeric_reading": [471.1, float("nan"), float("inf")],
            "source_row": [1, 2, 3],
            "quality_flag": [
                "FINITE_UNVERIFIED",
                "MISSING_NONFINITE",
                "FINITE_UNVERIFIED",
            ],
            "raw_reading": ["471.1", "NaN", "inf"],
        })

        eligible = core_eligibility(frame)
        self.assertFalse(eligible.iloc[1])
        self.assertFalse(eligible.iloc[2])

    def test_conservative_excludes_suspicious_transition(self):
        frame = pd.DataFrame({
            "timestamp": pd.to_datetime([
                "2021-01-01 00:00",
                "2021-01-01 01:00",
                "2021-01-01 02:00",
            ]),
            "numeric_reading": [471.1, 1431.1, 471.1],
            "source_row": [1, 2, 3],
            "quality_flag": ["FINITE_UNVERIFIED"] * 3,
            "raw_reading": ["471.1", "1431.1", "471.1"],
        })

        core = core_eligibility(frame)
        transition = calculate_suspicious_transition_threshold(
            frame,
            core,
        )
        threshold = transition["threshold_m"]
        conservative = conservative_eligibility(
            frame,
            core,
            threshold,
        )

        self.assertLessEqual(
            conservative.sum(),
            core.sum(),
        )

    def test_chronological_split_has_no_target_overlap(self):
        for horizon_minutes in (60, 360, 1440):
            origins = pd.date_range(
                "2021-01-01",
                periods=100,
                freq="h",
            )
            pairs = pd.DataFrame({
                "origin_timestamp": origins,
                "target_timestamp": origins
                + pd.Timedelta(minutes=horizon_minutes),
            })

            split = split_chronological(pairs)
            train_windows = set(
                split.train[
                    ["origin_timestamp", "target_timestamp"]
                ].itertuples(index=False, name=None)
            )
            validation_windows = set(
                split.validation[
                    ["origin_timestamp", "target_timestamp"]
                ].itertuples(index=False, name=None)
            )
            test_windows = set(
                split.test[
                    ["origin_timestamp", "target_timestamp"]
                ].itertuples(index=False, name=None)
            )

            self.assertTrue(
                train_windows.isdisjoint(validation_windows)
            )
            self.assertTrue(
                train_windows.isdisjoint(test_windows)
            )
            self.assertTrue(
                validation_windows.isdisjoint(test_windows)
            )
            if not split.train.empty:
                train_target_max = split.train[
                    "target_timestamp"
                ].max()
                for timestamp in split.validation[
                    "target_timestamp"
                ]:
                    self.assertGreater(
                        timestamp,
                        train_target_max,
                    )
            if not split.validation.empty:
                validation_target_max = split.validation[
                    "target_timestamp"
                ].max()
                for timestamp in split.test[
                    "target_timestamp"
                ]:
                    self.assertGreater(
                        timestamp,
                        validation_target_max,
                    )

    def test_six_and_twenty_four_hour_pairing_is_exact(self):
        frame = pd.DataFrame({
            "timestamp": pd.to_datetime([
                "2021-01-01 00:00",
                "2021-01-01 01:00",
                "2021-01-01 06:00",
                "2021-01-02 00:00",
            ]),
            "numeric_reading": [471.0, 471.1, 471.6, 472.0],
            "source_row": [1, 2, 3, 4],
            "quality_flag": ["FINITE_UNVERIFIED"] * 4,
            "raw_reading": ["471.0", "471.1", "471.6", "472.0"],
        })

        eligible = core_eligibility(frame)
        pairs_6 = build_horizon_pairs(
            frame,
            eligible,
            360,
        )
        pairs_24 = build_horizon_pairs(
            frame,
            eligible,
            1440,
        )

        self.assertEqual(len(pairs_6), 1)
        self.assertEqual(len(pairs_24), 1)
        self.assertEqual(
            pairs_24.iloc[0]["target_change"],
            1.0,
        )

    def test_feature_causality_uses_only_past_observations(self):
        frame = pd.DataFrame({
            "timestamp": pd.to_datetime([
                "2021-01-01 00:00",
                "2021-01-01 01:00",
                "2021-01-01 02:00",
                "2021-01-01 03:00",
                "2021-01-01 04:00",
                "2021-01-01 05:00",
                "2021-01-01 06:00",
            ]),
            "numeric_reading": [470.0, 471.0, 472.0, 473.0, 474.0, 475.0, 476.0],
            "source_row": [1, 2, 3, 4, 5, 6, 7],
            "quality_flag": ["FINITE_UNVERIFIED"] * 7,
            "raw_reading": ["470.0", "471.0", "472.0", "473.0", "474.0", "475.0", "476.0"],
        })
        pairs = pd.DataFrame({
            "origin_timestamp": [pd.Timestamp("2021-01-01 06:00")],
            "target_timestamp": [pd.Timestamp("2021-01-01 07:00")],
            "current_level": [476.0],
            "target_level": [490.0],
            "target_change": [14.0],
        })

        prepared = add_leakage_safe_features(
            pairs,
            frame,
        ).iloc[0]

        self.assertEqual(prepared["lag_1_level"], 475.0)
        self.assertEqual(prepared["previous_change"], 1.0)
        self.assertEqual(prepared["rolling_mean_6"], 472.5)
        self.assertNotEqual(
            prepared["rolling_mean_6"],
            476.0,
        )

    def test_training_only_threshold_does_not_use_later_observations(self):
        frame = pd.DataFrame({
            "timestamp": pd.to_datetime([
                "2021-01-01 00:00",
                "2021-01-01 01:00",
                "2021-01-02 00:00",
                "2021-01-02 01:00",
            ]),
            "numeric_reading": [471.0, 471.1, 471.2, 1000.0],
            "source_row": [1, 2, 3, 4],
            "quality_flag": ["FINITE_UNVERIFIED"] * 4,
            "raw_reading": ["471.0", "471.1", "471.2", "1000.0"],
        })
        core = core_eligibility(frame)

        training_only = calculate_suspicious_transition_threshold(
            frame,
            core,
            end_timestamp=pd.Timestamp("2021-01-01 23:59"),
        )
        full_data = calculate_suspicious_transition_threshold(
            frame,
            core,
        )

        self.assertLess(
            training_only["exact_one_hour_changes"],
            full_data["exact_one_hour_changes"],
        )


if __name__ == "__main__":
    unittest.main()
