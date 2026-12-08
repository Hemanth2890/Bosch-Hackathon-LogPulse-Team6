import unittest

from backend.preprocessing.confidence_filter import (
    assess_record_confidence,
    assess_records,
    separate_records,
)


class TestConfidenceFilter(unittest.TestCase):

    def test_valid_record_is_accepted(self):
        record = {
            "record_id": "BGL001",
            "dataset": "BGL",
            "timestamp": "2026-12-07T10:30:00Z",
            "component": "node001",
            "message": "System operation completed",
            "parse_success": True
        }

        result = assess_record_confidence(record)

        self.assertEqual(
            result["data_quality_status"], "ACCEPTED"
        )
        self.assertEqual(
            result["data_confidence_score"], 100
        )

    def test_missing_timestamp_is_flagged(self):
        record = {
            "dataset": "BGL",
            "component": "node001",
            "message": "System operation completed"
        }

        result = assess_record_confidence(record)

        self.assertIn(
            "missing_or_invalid_timestamp",
            result["data_quality_reasons"]
        )

    def test_missing_message_is_flagged(self):
        record = {
            "dataset": "BGL",
            "timestamp": "2026-12-07T10:30:00Z",
            "component": "node001"
        }

        result = assess_record_confidence(record)

        self.assertIn(
            "missing_log_message",
            result["data_quality_reasons"]
        )

    def test_failed_parsing_is_penalized(self):
        record = {
            "dataset": "BGL",
            "timestamp": "2026-12-07T10:30:00Z",
            "component": "node001",
            "message": "System operation completed",
            "parse_success": False
        }

        result = assess_record_confidence(record)

        self.assertEqual(
            result["data_confidence_score"], 75
        )
        self.assertEqual(
            result["data_quality_status"], "REVIEW"
        )

    def test_duplicates_are_identified(self):
        records = [
            {
                "dataset": "OpenStack",
                "timestamp": "2026-12-07T10:30:00Z",
                "component": "nova-api",
                "message": "Request failed"
            },
            {
                "dataset": "OpenStack",
                "timestamp": "2026-12-07T10:30:00Z",
                "component": "nova-api",
                "message": "Request failed"
            }
        ]

        results = assess_records(records)

        self.assertTrue(results[0]["duplicate_record"])
        self.assertTrue(results[1]["duplicate_record"])

    def test_records_are_separated(self):
        records = [
            {
                "dataset": "BGL",
                "timestamp": "2026-12-07T10:30:00Z",
                "component": "node001",
                "message": "Valid log"
            },
            {
                "dataset": "BGL",
                "message": ""
            }
        ]

        assessed = assess_records(records)
        groups = separate_records(assessed)

        self.assertEqual(groups["total_records"], 2)
        self.assertEqual(len(groups["accepted"]), 1)
        self.assertEqual(len(groups["rejected"]), 1)


if __name__ == "__main__":
    unittest.main()