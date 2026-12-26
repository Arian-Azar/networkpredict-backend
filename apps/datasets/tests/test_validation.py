from types import SimpleNamespace

from django.test import SimpleTestCase

from apps.datasets.services.validation import MAX_UPLOAD_SIZE_BYTES, validate_csv_upload


class ValidateCsvUploadTests(SimpleTestCase):
    def test_accepts_well_formed_csv(self):
        upload = SimpleNamespace(name="traffic.csv", size=1024, content_type="text/csv")
        self.assertEqual(validate_csv_upload(upload), [])

    def test_rejects_non_csv_extension(self):
        upload = SimpleNamespace(name="traffic.xlsx", size=1024, content_type="text/csv")
        errors = validate_csv_upload(upload)
        self.assertTrue(any("csv" in e.lower() for e in errors))

    def test_rejects_oversized_file(self):
        upload = SimpleNamespace(name="traffic.csv", size=MAX_UPLOAD_SIZE_BYTES + 1, content_type="text/csv")
        errors = validate_csv_upload(upload)
        self.assertTrue(any("exceeds" in e.lower() for e in errors))

    def test_rejects_unexpected_content_type(self):
        upload = SimpleNamespace(name="traffic.csv", size=1024, content_type="application/json")
        errors = validate_csv_upload(upload)
        self.assertTrue(any("content type" in e.lower() for e in errors))
