import csv
import tempfile
import unittest
from pathlib import Path
from src.validate_reference import validate

TEMPLATE = Path(__file__).resolve().parents[1] / "data/human_reference/extraction_template.csv"

class ReferenceTests(unittest.TestCase):
    def test_blank_template(self):
        errors, pending, count = validate(TEMPLATE)
        self.assertEqual(errors, [])
        self.assertEqual((pending, count), (48, 48))

    def test_completion_required(self):
        errors, _, _ = validate(TEMPLATE, True)
        self.assertTrue(any("remain pending" in e for e in errors))

    def test_reported_requires_source(self):
        with TEMPLATE.open(newline="") as source:
            reader = csv.DictReader(source)
            rows = list(reader)
            columns = reader.fieldnames
        rows[0].update(status="reported", value="Example", reviewer_id="R1", review_flag="reviewed", evidence_note="Synthetic test.")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"example.csv"
            with path.open("w", newline="") as target:
                writer = csv.DictWriter(target, fieldnames=columns)
                writer.writeheader()
                writer.writerows(rows)
            errors, _, _ = validate(path)
            self.assertTrue(any("requires value and source locator" in e for e in errors))

if __name__ == "__main__":
    unittest.main()
