from datetime import datetime, timedelta, timezone

from django.test import SimpleTestCase

from apps.datasets.services.synthetic_generator import GeneratorConfig, generate_synthetic_traffic


class SyntheticGeneratorTests(SimpleTestCase):
    """The generator touches no database, so these run as plain unit tests."""

    def setUp(self):
        self.start = datetime(2026, 1, 5, 0, 0, tzinfo=timezone.utc)  # a Monday
        self.end = self.start + timedelta(days=2)

    def test_same_seed_is_reproducible(self):
        run_a = generate_synthetic_traffic(self.start, self.end, interval_seconds=3600, seed=42)
        run_b = generate_synthetic_traffic(self.start, self.end, interval_seconds=3600, seed=42)
        self.assertEqual(run_a, run_b)

    def test_different_seed_changes_output(self):
        run_a = generate_synthetic_traffic(self.start, self.end, interval_seconds=3600, seed=1)
        run_b = generate_synthetic_traffic(self.start, self.end, interval_seconds=3600, seed=2)
        self.assertNotEqual(run_a, run_b)

    def test_produces_expected_number_of_intervals(self):
        rows = generate_synthetic_traffic(self.start, self.end, interval_seconds=3600, seed=1)
        self.assertEqual(len(rows), 48)  # 2 days of hourly intervals

    def test_business_hours_exceed_overnight_floor(self):
        config = GeneratorConfig(noise_std_fraction=0.0, spike_probability=0.0)
        rows = generate_synthetic_traffic(self.start, self.end, interval_seconds=3600, seed=1, config=config)
        by_hour = {row["timestamp"].hour: row["bytes_in"] + row["bytes_out"] for row in rows if row["timestamp"].day == 5}

        business_hour_volume = by_hour[13]  # midday on the Monday
        overnight_volume = by_hour[3]
        self.assertGreater(business_hour_volume, overnight_volume)

    def test_weekend_is_quieter_than_weekday(self):
        config = GeneratorConfig(noise_std_fraction=0.0, spike_probability=0.0)
        saturday_start = self.start + timedelta(days=5)  # Jan 5 is Monday, so +5 = Saturday
        rows_weekday = generate_synthetic_traffic(self.start, self.start + timedelta(days=1), 3600, seed=1, config=config)
        rows_weekend = generate_synthetic_traffic(saturday_start, saturday_start + timedelta(days=1), 3600, seed=1, config=config)

        weekday_peak = max(r["bytes_in"] + r["bytes_out"] for r in rows_weekday)
        weekend_peak = max(r["bytes_in"] + r["bytes_out"] for r in rows_weekend)
        self.assertGreater(weekday_peak, weekend_peak)

    def test_rejects_non_positive_interval(self):
        with self.assertRaises(ValueError):
            generate_synthetic_traffic(self.start, self.end, interval_seconds=0, seed=1)

    def test_rejects_end_before_start(self):
        with self.assertRaises(ValueError):
            generate_synthetic_traffic(self.end, self.start, interval_seconds=3600, seed=1)
