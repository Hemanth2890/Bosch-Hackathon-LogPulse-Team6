from datetime import datetime, timezone
from collections import Counter
from typing import Any


def valid_timestamp(value: Any) -> bool:
    """Check whether a timestamp can be parsed."""

    if value is None or str(value).strip() == "":
        return False

    try:
        if isinstance(value, datetime):
            return True

        datetime.fromisoformat(
            str(value).strip().replace("Z", "+00:00")
        )
        return True

    except (ValueError, TypeError):
        return False


def assess_record_confidence(record: dict) -> dict:
    """
    Assess the data quality of one log record.

    This score measures record reliability,
    NOT the probability of an operational anomaly.
    """

    score = 100
    reasons = []

    timestamp = record.get("timestamp")
    message = record.get("message") or record.get("raw_log")
    component = (
        record.get("component")
        or record.get("source")
        or record.get("host")
    )

    # 1. Timestamp validation
    if not valid_timestamp(timestamp):
        score -= 30
        reasons.append("missing_or_invalid_timestamp")

    # 2. Log message validation
    if message is None or not str(message).strip():
        score -= 30
        reasons.append("missing_log_message")

    # 3. Component/source validation
    if component is None or not str(component).strip():
        score -= 15
        reasons.append("missing_component_information")

    # 4. Parsing validation, if provided by the parser
    if record.get("parse_success") is False:
        score -= 25
        reasons.append("parsing_failed")

    # 5. Dataset identification
    if not record.get("dataset"):
        score -= 10
        reasons.append("missing_dataset_identifier")

    score = max(0, score)

    if score >= 80:
        status = "ACCEPTED"
    elif score >= 50:
        status = "REVIEW"
    else:
        status = "REJECTED"

    result = record.copy()

    result["data_confidence_score"] = score
    result["data_quality_status"] = status
    result["data_quality_reasons"] = reasons

    return result


def assess_records(records: list[dict]) -> list[dict]:
    """
    Assess a batch of records and identify duplicates.

    Duplicate records are flagged, not silently deleted.
    """

    assessed = [
        assess_record_confidence(record)
        for record in records
    ]

    fingerprints = []

    for record in assessed:
        timestamp = str(record.get("timestamp", "")).strip()
        component = str(
            record.get("component")
            or record.get("source")
            or ""
        ).strip().lower()

        message = str(
            record.get("message")
            or record.get("raw_log")
            or ""
        ).strip()

        fingerprint = (timestamp, component, message)
        fingerprints.append(fingerprint)

    counts = Counter(fingerprints)

    for record, fingerprint in zip(assessed, fingerprints):

        if fingerprint != ("", "", "") and counts[fingerprint] > 1:
            record["duplicate_record"] = True
            record["data_quality_reasons"].append(
                "duplicate_record"
            )

            record["data_confidence_score"] = max(
                0,
                record["data_confidence_score"] - 20
            )

            if record["data_confidence_score"] < 50:
                record["data_quality_status"] = "REJECTED"
            elif record["data_confidence_score"] < 80:
                record["data_quality_status"] = "REVIEW"

        else:
            record["duplicate_record"] = False

    return assessed


def separate_records(records: list[dict]) -> dict:
    """
    Separate records by data-quality status.
    Original records are preserved in the returned groups.
    """

    accepted = []
    review = []
    rejected = []

    for record in records:
        status = record["data_quality_status"]

        if status == "ACCEPTED":
            accepted.append(record)
        elif status == "REVIEW":
            review.append(record)
        else:
            rejected.append(record)

    return {
        "accepted": accepted,
        "review": review,
        "rejected": rejected,
        "total_records": len(records)
    }