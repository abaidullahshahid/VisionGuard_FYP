"""Focused incident sorting/filtering/export checks; no camera or model execution."""

import sys
sys.dont_write_bytecode = True

from datetime import datetime, timezone
from testing.support.functional_test_support import CaseRunner, csv_rows, models
from routers.auth import create_token


SEED = [
    ("Bravo", "2026-10-01T12:00:00+00:00", "PPE_VIOLATION", "High", ["helmet"]),
    ("Alpha", "2026-10-02T12:00:00+00:00", "RESTRICTED_ZONE_VIOLATION", "Low", []),
    ("Charlie", "2026-10-02T13:00:00+00:00", "PPE_VIOLATION", "Critical", ["vest", "gloves"]),
    ("Alpha", "2026-10-03T12:00:00+00:00", "PPE_VIOLATION", "Medium", ["gloves"]),
    ("Bravo", "2026-10-03T14:00:00+00:00", "RESTRICTED_ZONE_VIOLATION", "Critical", []),
    ("Alpha", "2026-10-02T15:00:00+00:00", "PPE_VIOLATION", "Low", ["helmet"]),
]
SORT_ORDERS = {
    ("date", "asc"): [1, 2, 3, 6, 4, 5],
    ("date", "desc"): [5, 4, 6, 3, 2, 1],
    ("location", "asc"): [2, 4, 6, 1, 5, 3],
    ("location", "desc"): [3, 5, 1, 6, 4, 2],
    ("violation_type", "asc"): [1, 3, 4, 6, 2, 5],
    ("violation_type", "desc"): [5, 2, 6, 4, 3, 1],
    ("severity", "asc"): [2, 6, 4, 1, 3, 5],
    ("severity", "desc"): [5, 3, 1, 4, 6, 2],
}
FILTERS = [
    ("date range", {"date_from": "2026-10-02T00:00:00Z", "date_to": "2026-10-02T23:59:59.999999Z"}, [6, 3, 2]),
    ("department", {"department": "production"}, [4, 6, 3, 2]),
    ("location", {"location_id": 1}, [4, 6, 2]),
    ("violation type", {"incident_type": "PPE_VIOLATION"}, [4, 6, 3, 1]),
    ("combined filters", {"date_from": "2026-10-02T00:00:00Z", "date_to": "2026-10-02T23:59:59.999999Z", "department": "Production", "location_id": 1, "incident_type": "PPE_VIOLATION"}, [6]),
]


def seed(fixture):
    with fixture.Session() as db:
        for index, (location, timestamp, violation, severity, missing) in enumerate(SEED, 1):
            db.add(models.Incident(incident_uuid=f"00000000-0000-0000-0000-{index:012d}",
                                  location_id=fixture.location_ids[location], violation_type=violation,
                                  severity_level=severity, missing_items=missing, status="open",
                                  detected_at=datetime.fromisoformat(timestamp)))
        db.commit()


def listing(fixture, params):
    seed(fixture)
    response = fixture.get("/officer/incidents", params)
    return {"http": response.status_code, "ids": [row["id"] for row in response.json()]}


def exported(fixture, params, role="officer"):
    seed(fixture)
    response = fixture.get("/officer/incidents/export", params, role=role)
    rows = csv_rows(response)
    return {"http": response.status_code, "ids": [int(row["Database ID"]) for row in rows],
            "rows_match_source": all(
                (row["Location"], row["Department"], row["Violation type"], row["Severity"]) == (
                    SEED[int(row["Database ID"]) - 1][0],
                    "Logistics" if SEED[int(row["Database ID"]) - 1][0] == "Bravo" else "Production",
                    SEED[int(row["Database ID"]) - 1][2], SEED[int(row["Database ID"]) - 1][3],
                ) for row in rows
            )}


def export_denied(fixture, role):
    if role == "unknown":
        fixture.headers[role] = {"Authorization": "Bearer " + create_token(999, "auditor", "Auditor")}
    if role == "invalid":
        fixture.headers[role] = {"Authorization": "Bearer invalid-token"}
    response = fixture.get("/officer/incidents/export", role=role)
    return {"http": response.status_code, "csv_returned": response.headers.get("content-type", "").startswith("text/csv")}


def run_tests():
    runner = CaseRunner("test_new_feature_incident_reports.py")
    for index, ((field, direction), expected_ids) in enumerate(SORT_ORDERS.items(), 1):
        params = {"sort_by": field, "sort_order": direction}
        runner.run(f"INC-SORT-{index:02d}", f"Sort incidents by {field} {direction}", {"records": SEED, "query": params},
                   {"http": 200, "ids": expected_ids}, lambda f, p=params: listing(f, p))
    for index, (name, params, expected_ids) in enumerate(FILTERS, 1):
        runner.run(f"INC-FILTER-{index:02d}", f"Filter incident listing by {name}", params,
                   {"http": 200, "ids": expected_ids}, lambda f, p=params: listing(f, p))
    for index, ((field, direction), expected_ids) in enumerate(SORT_ORDERS.items(), 1):
        params = {"sort_by": field, "sort_order": direction, "department": "Production",
                  "date_from": "2026-10-02T00:00:00Z", "date_to": "2026-10-03T23:59:59.999999Z"}
        # Independent fixture oracle; never derive expected IDs from the list API.
        filtered_ids = [record_id for record_id in expected_ids if record_id in (2, 3, 4, 6)]
        runner.run(f"INC-CSV-SORT-{index:02d}", f"CSV respects department/date filters and {field} {direction}", params,
                   {"http": 200, "ids": filtered_ids, "rows_match_source": True}, lambda f, p=params: exported(f, p))
    for index, (name, params, expected_ids) in enumerate(FILTERS, 1):
        runner.run(f"INC-CSV-FILTER-{index:02d}", f"CSV applies {name}", params,
                   {"http": 200, "ids": expected_ids, "rows_match_source": True}, lambda f, p=params: exported(f, p))
    for index, (role, expected_status) in enumerate((("worker", 403), ("unknown", 403), ("invalid", 401)), 1):
        runner.run(f"INC-EXPORT-AUTH-{index:02d}", f"Deny CSV export to {role} credentials", {"role": role},
                   {"http": expected_status, "csv_returned": False}, lambda f, r=role: export_denied(f, r))
    runner.run("INC-EXPORT-AUTH-04", "Admin retains incident CSV export access", {"role": "admin", "query": {"location_id": 1}},
               {"http": 200, "ids": [4, 6, 2], "rows_match_source": True}, lambda f: exported(f, {"location_id": 1}, "admin"))
    return runner.finish()


if __name__ == "__main__":
    raise SystemExit(run_tests())
