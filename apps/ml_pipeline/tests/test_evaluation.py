from django.test import SimpleTestCase

from apps.ml_pipeline.services.evaluation import compute_metrics


class ComputeMetricsTests(SimpleTestCase):
    def test_perfect_predictions_score_zero_error_and_r2_one(self):
        y_true = [1.0, 2.0, 3.0, 4.0]
        metrics = compute_metrics(y_true, y_true)
        self.assertAlmostEqual(metrics["mae"], 0.0)
        self.assertAlmostEqual(metrics["mse"], 0.0)
        self.assertAlmostEqual(metrics["rmse"], 0.0)
        self.assertAlmostEqual(metrics["r2"], 1.0)

    def test_rmse_is_sqrt_of_mse(self):
        y_true = [1.0, 2.0, 3.0]
        y_pred = [1.0, 2.0, 5.0]
        metrics = compute_metrics(y_true, y_pred)
        self.assertAlmostEqual(metrics["rmse"] ** 2, metrics["mse"])

    def test_all_four_keys_present(self):
        metrics = compute_metrics([1.0, 2.0], [1.5, 1.5])
        self.assertEqual(set(metrics.keys()), {"mae", "mse", "rmse", "r2"})
