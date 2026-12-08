import unittest

from backend.enrichment.topology_loader import load_topology_config
from backend.enrichment.topology_enricher import (
    enrich_record,
    enrich_dataset,
)


class TestTopologyDatasets(unittest.TestCase):

    def test_bgl_config_loads(self):
        config = load_topology_config(
            "data/metadata/topology/bgl_topology.yaml"
        )

        self.assertEqual(config["dataset"].lower(), "bgl")

    def test_openstack_config_loads(self):
        config = load_topology_config(
            "data/metadata/topology/openstack_topology.yaml"
        )

        self.assertEqual(config["dataset"].lower(), "openstack")

    def test_bgl_known_component(self):
        config = load_topology_config(
            "data/metadata/topology/bgl_topology.yaml"
        )

        self.assertTrue(config["components"])

        component = next(iter(config["components"]))

        record = {
            "dataset": "BGL",
            "component": component,
            "message": "Test BGL record"
        }

        result = enrich_record(record, config)

        self.assertTrue(result["topology_match"])
        self.assertEqual(
            result["topology_component"], component
        )

    def test_openstack_known_component(self):
        config = load_topology_config(
            "data/metadata/topology/openstack_topology.yaml"
        )

        self.assertTrue(config["components"])

        component = next(iter(config["components"]))

        record = {
            "dataset": "OpenStack",
            "component": component,
            "message": "Test OpenStack record"
        }

        result = enrich_record(record, config)

        self.assertTrue(result["topology_match"])

    def test_unknown_component(self):
        config = load_topology_config(
            "data/metadata/topology/openstack_topology.yaml"
        )

        result = enrich_record(
            {"component": "unknown-test-component"},
            config
        )

        self.assertFalse(result["topology_match"])
        self.assertEqual(
            result["topology_service"], "unknown"
        )

    def test_missing_component(self):
        config = load_topology_config(
            "data/metadata/topology/bgl_topology.yaml"
        )

        result = enrich_record(
            {"message": "Component is missing"},
            config
        )

        self.assertFalse(result["topology_match"])
        self.assertEqual(
            result["topology_component"], "unknown"
        )

    def test_case_insensitive_matching(self):
        config = load_topology_config(
            "data/metadata/topology/openstack_topology.yaml"
        )

        if not config["components"]:
            self.skipTest("No OpenStack component mappings configured")

        component = next(iter(config["components"]))

        result = enrich_record(
            {"component": component.upper()},
            config
        )

        self.assertTrue(result["topology_match"])

    def test_dependencies_are_valid_lists(self):
        for path in [
            "data/metadata/topology/bgl_topology.yaml",
            "data/metadata/topology/openstack_topology.yaml"
        ]:
            config = load_topology_config(path)

            for component, details in config["components"].items():
                self.assertIsInstance(
                    details.get("dependencies", []), list,
                    f"Invalid dependencies for {component}"
                )

    def test_original_fields_are_preserved(self):
        config = load_topology_config(
            "data/metadata/topology/openstack_topology.yaml"
        )

        record = {
            "record_id": "OS001",
            "component": "nova-api",
            "timestamp": "2026-12-07T10:30:00Z",
            "message": "Request failed",
            "anomaly_label": 1
        }

        result = enrich_record(record, config)

        self.assertEqual(result["record_id"], "OS001")
        self.assertEqual(result["message"], "Request failed")
        self.assertEqual(result["anomaly_label"], 1)

    def test_both_datasets_enrich_independently(self):
        bgl = [{
            "record_id": "BGL001",
            "component": "unknown-bgl-component"
        }]

        openstack = [{
            "record_id": "OS001",
            "component": "nova-api"
        }]

        bgl_result = enrich_dataset(bgl, "BGL")
        os_result = enrich_dataset(openstack, "OpenStack")

        self.assertEqual(
            bgl_result[0]["topology_dataset"].lower(), "bgl"
        )

        self.assertEqual(
            os_result[0]["topology_dataset"].lower(), "openstack"
        )


if __name__ == "__main__":
    unittest.main()