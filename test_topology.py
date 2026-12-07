from backend.enrichment import enrich_dataset

sample_records = [
    {
        "record_id": "OS001",
        "dataset": "OpenStack",
        "component": "nova-api",
        "severity": "ERROR",
        "message": "Request failed"
    },
    {
        "record_id": "OS002",
        "dataset": "OpenStack",
        "component": "unknown-service",
        "severity": "WARNING",
        "message": "Service warning"
    }
]

result = enrich_dataset(sample_records, "OpenStack")

for record in result:
    print("\nEnriched record:")
    for key, value in record.items():
        print(f"{key}: {value}")