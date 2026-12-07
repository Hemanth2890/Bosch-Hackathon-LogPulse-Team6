import unittest

from backend.enrichment.topology_enricher import enrich_record


class TestTopologyEnrichment(unittest.TestCase):

    def setUp(self):
        self.config = {
            "dataset": "OpenStack",
            "component_fields": [
                "component",
                "source"
            ],
            "defaults": {
                "service": "unknown",
                "component_role": "unknown",
                "layer": "infrastructure",
                "environment": "unknown",
                "dependencies": []
            },
            "components": {
                "nova-api": {
                    "service": "nova",
                    "component_role": "api",
                    "layer": "application",
                    "environment": "unknown",
                    "dependencies": ["nova-scheduler"]
                }
            }
        }

    def test_known_component_is_enriched(self):
        record = {
            "record_id": "OS001",
            "component": "nova-api",
            "message": "Request received"
        }

        result = enrich_record(record, self.config)

        self.assertEqual(
            result["topology_service"], "nova"
        )
        self.assertEqual(
            result["topology_component_role"], "api"
        )
        self.assertTrue(result["topology_match"])
        self.assertEqual(
            result["topology_dependencies"],
            ["nova-scheduler"]
        )

    def test_unknown_component_uses_defaults(self):
        record = {
            "record_id": "OS002",
            "component": "unknown-service"
        }

        result = enrich_record(record, self.config)

        self.assertEqual(
            result["topology_service"], "unknown"
        )
        self.assertFalse(result["topology_match"])

    def test_original_fields_are_preserved(self):
        record = {
            "record_id": "OS003",
            "component": "nova-api",
            "message": "Original message"
        }

        result = enrich_record(record, self.config)

        self.assertEqual(
            result["message"], "Original message"
        )
        self.assertEqual(
            result["record_id"], "OS003"
        )

    def test_missing_component_is_handled(self):
        record = {
            "record_id": "OS004",
            "message": "Some log message"
        }

        result = enrich_record(record, self.config)

        self.assertEqual(
            result["topology_component"], "unknown"
        )
        self.assertFalse(result["topology_match"])


if __name__ == "__main__":
    unittest.main()