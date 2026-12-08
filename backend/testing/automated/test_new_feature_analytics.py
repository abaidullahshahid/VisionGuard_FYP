"""Focused daily incident-based analytics and analytical CSV checks."""

import sys
sys.dont_write_bytecode = True

import datetime
from testing.support.functional_test_support import CaseRunner, csv_rows, models
from services import compliance_service


D1, D2, D3 = "2026-10-01", "2026-10-02", "2026-10-03"
METRICS = (
    "incidents", "ppe_incidents", "helmet", "vest", "gloves", "uncategorized_ppe",
    "restricted", "other_incidents", "compliance_records", "compliant", "pending",
    "non_compliant", "other_status", "officer_overrides",
)
CSV_LABELS = (
    "Recorded incidents", "PPE violation incidents", "Incidents missing helmet",
    "Incidents missing safety vest", "Incidents missing gloves",
    "PPE incidents without a supported missing-item category", "Restricted-area violation incidents",
    "Other incidents", "Incident-based compliance records", "Compliant records", "Pending records",
    "Non-compliant records", "Other status records", "Officer-set status records",
)


def expected_row(day, location_id, location, department, **counts):
    return {"date": day, "location_id": location_id, "location": location, "department": department,
            **{key: counts.get(key, 0) for key in METRICS}}


# Hand-counted oracle, separate from application aggregation functions.
EXPECTED = [
    expected_row(D1, 1, "Alpha", "Production", incidents=3, ppe_incidents=2, helmet=1, vest=1, gloves=1, restricted=1, compliance_records=1, pending=1),
    expected_row(D1, 2, "Bravo", "Logistics", incidents=1, ppe_incidents=1, helmet=1, gloves=1, compliance_records=1, non_compliant=1),
    expected_row(D2, 1, "Alpha", "Production", incidents=2, ppe_incidents=2, helmet=1, vest=1, gloves=1, uncategorized_ppe=1, compliance_records=1, compliant=1, officer_overrides=1),
    expected_row(D2, 2, "Bravo", "Logistics", incidents=1, restricted=1, compliance_records=1, pending=1),
    expected_row(D2, 3, "Charlie", "Production", incidents=1, other_incidents=1),
    expected_row(D3, 1, "Alpha", "Production", compliance_records=1, compliant=1),
]
FILTERS = [
    ("date", {"date_from": D2, "date_to": D2}, [2, 3, 4]),
    ("department", {"department": "production"}, [0, 2, 4, 5]),
    ("location", {"location_id": 1}, [0, 2, 5]),
    ("combined", {"date_from": D2, "date_to": D2, "department": "Production", "location_id": 1}, [2]),
]


def seed(fixture):
    incidents = [
        (D1, "Alpha", "PPE_VIOLATION", ["helmet"]),
        (D1, "Alpha", "PPE_VIOLATION", ["vest", "gloves"]),
        (D1, "Alpha", "RESTRICTED_ZONE_VIOLATION", []),
        (D1, "Bravo", "PPE_VIOLATION", ["helmet", "gloves"]),
        (D2, "Alpha", "PPE_VIOLATION", ["helmet", "vest", "gloves"]),
        (D2, "Alpha", "PPE_VIOLATION", []),
        (D2, "Bravo", "RESTRICTED_ZONE_VIOLATION", []),
        (D2, "Charlie", "MANUAL_OTHER", []),
    ]
    records = [(D1, "Alpha", "pending", "auto"), (D1, "Bravo", "non-compliant", "auto"),
               (D2, "Alpha", "compliant", "officer"), (D2, "Bravo", "pending", "auto"),
               (D3, "Alpha", "compliant", "auto")]
    with fixture.Session() as db:
        for day, place, violation, missing in incidents:
            # Noon in the service's local timezone keeps day boundaries explicit.
            timestamp = datetime.datetime.combine(datetime.date.fromisoformat(day), datetime.time(12), tzinfo=compliance_service.local_tz())
            db.add(models.Incident(location_id=fixture.location_ids[place], violation_type=violation,
                                   severity_level="High", missing_items=missing, status="open", detected_at=timestamp))
        for day, place, status, source in records:
            db.add(models.ComplianceRecord(location_id=fixture.location_ids[place], record_date=datetime.date.fromisoformat(day),
                                           status=status, status_source=source, auto_status="pending" if source == "officer" else status))
        db.commit()


def rows(fixture, params=None):
    seed(fixture)
    response = fixture.get("/officer/compliance-records/analytics", params)
    if response.status_code != 200:
        raise AssertionError(f"Expected analytics HTTP 200; actual {response.status_code}: {response.text}")
    return response.json()["rows"]


def daily(fixture, keys):
    result = {}
    for row in rows(fixture):
        day = result.setdefault(row["date"], {key: 0 for key in keys})
        for key in keys:
            day[key] += row[key]
    return result


def filtered(fixture, params):
    return rows(fixture, params)


def exported(fixture, params):
    seed(fixture)
    response = fixture.get("/officer/compliance-records/analytics/export", params)
    data = csv_rows(response)
    converted = []
    for row in data:
        converted.append({"date": row["Date (server local)"], "location_id": int(row["Location ID"]),
                          "location": row["Location"], "department": row["Department"],
                          **{key: int(row[label]) for key, label in zip(METRICS, CSV_LABELS)}})
    return {"http": response.status_code, "utf8_bom": response.content.startswith(b"\xef\xbb\xbf"), "rows": converted}


def coverage(fixture):
    data = rows(fixture, {"date_from": D1, "date_to": "2026-10-04"})
    orphan_day = next(row for row in data if row["date"] == D2 and row["location"] == "Charlie")
    quiet_day = next(row for row in data if row["date"] == D3)
    return {"rows": len(data), "incident_without_compliance": [orphan_day["incidents"], orphan_day["compliance_records"]],
            "record_without_incidents": [quiet_day["incidents"], quiet_day["compliance_records"]],
            "fabricated_oct4_rows": sum(row["date"] == "2026-10-04" for row in data),
            "ppe_usage_fields": sorted({key for row in data for key in row if "usage" in key or "percentage" in key})}


def run_tests():
    runner = CaseRunner("test_new_feature_analytics.py")
    runner.run("ANA-01", "Daily helmet, safety-vest and glove trends count multi-item incidents correctly", {"fixture": "8 incidents across three locations; one PPE incident has no item category"},
               {D1: {"helmet": 2, "vest": 1, "gloves": 2, "ppe_incidents": 3}, D2: {"helmet": 1, "vest": 1, "gloves": 1, "ppe_incidents": 2}, D3: {"helmet": 0, "vest": 0, "gloves": 0, "ppe_incidents": 0}},
               lambda f: daily(f, ("helmet", "vest", "gloves", "ppe_incidents")))
    runner.run("ANA-02", "Daily restricted-area trends count stored entry incidents", {"fixture": "one restricted incident on each of Oct 1 and Oct 2"},
               {D1: {"restricted": 1}, D2: {"restricted": 1}, D3: {"restricted": 0}}, lambda f: daily(f, ("restricted",)))
    runner.run("ANA-03", "Incident-based status trends include the recorded officer override", {"fixture": "5 compliance records, one officer override"},
               {D1: {"compliance_records": 2, "compliant": 0, "pending": 1, "non_compliant": 1, "officer_overrides": 0},
                D2: {"compliance_records": 2, "compliant": 1, "pending": 1, "non_compliant": 0, "officer_overrides": 1},
                D3: {"compliance_records": 1, "compliant": 1, "pending": 0, "non_compliant": 0, "officer_overrides": 0}},
               lambda f: daily(f, ("compliance_records", "compliant", "pending", "non_compliant", "officer_overrides")))
    runner.run("ANA-04", "Incident frequency includes uncategorized PPE and other incident types", {"fixture": "4 incidents Oct 1; 4 Oct 2; none Oct 3"},
               {D1: {"incidents": 4, "uncategorized_ppe": 0, "other_incidents": 0}, D2: {"incidents": 4, "uncategorized_ppe": 1, "other_incidents": 1}, D3: {"incidents": 0, "uncategorized_ppe": 0, "other_incidents": 0}},
               lambda f: daily(f, ("incidents", "uncategorized_ppe", "other_incidents")))
    runner.run("ANA-05", "Analytics preserve record gaps without inventing PPE usage or empty days", {"date_from": D1, "date_to": "2026-10-04"},
               {"rows": 6, "incident_without_compliance": [1, 0], "record_without_incidents": [0, 1], "fabricated_oct4_rows": 0, "ppe_usage_fields": []}, coverage)
    for index, (name, params, indexes) in enumerate(FILTERS, 1):
        expected = [EXPECTED[item] for item in indexes]
        runner.run(f"ANA-FILTER-{index:02d}", f"Analytics {name} filters select exact dated location counts", params,
                   expected, lambda f, p=params: filtered(f, p))
        runner.run(f"ANA-CSV-{index:02d}", f"Analytical CSV applies {name} filters and preserves exact metric values", params,
                   {"http": 200, "utf8_bom": True, "rows": expected}, lambda f, p=params: exported(f, p))
    return runner.finish()


if __name__ == "__main__":
    raise SystemExit(run_tests())
