"""Focused location/PPE editing checks. Run: python -B test_new_feature_editing.py"""

import sys
sys.dont_write_bytecode = True

from testing.support.functional_test_support import CaseRunner, models
from services.instruction_service import publish_rule_instruction
from services.ppe_rule_service import PPERuleReloader


def seed(fixture):
    with fixture.Session() as db:
        location_id = fixture.location_ids["Alpha"]
        camera = models.Camera(name="Editing camera", location_id=location_id, stream_url="unused.mp4", type="FILE")
        assignment = models.WorkerLocation(worker_id=fixture.worker_id, location_id=location_id)
        rule = models.SafetyRule(location_id=location_id, ppe_type="Helmet", severity_level="High", is_restricted_area=False)
        db.add_all([camera, assignment, rule]); db.flush()
        instruction = publish_rule_instruction(db, rule, notify=False)
        incident = models.Incident(location_id=location_id, camera_id=camera.id, violation_type="PPE_VIOLATION", severity_level="High", missing_items=["helmet"], status="open")
        db.add_all([incident, models.Acknowledgement(instruction_id=instruction.id, worker_id=fixture.worker_id)])
        db.commit()
        return {"location": location_id, "camera": camera.id, "assignment": assignment.id, "rule": rule.id, "instruction": instruction.id, "incident": incident.id}


LOCATION_INPUT = {"name": " Alpha Updated ", "zone": " A2 ", "department": " Operations "}
RULE_INPUT = {"ppe_type": "Safety Vest", "severity_level": "Critical"}


def edit_location(fixture, ids):
    return fixture.client.patch(f"/admin/locations/{ids['location']}", json=LOCATION_INPUT, headers=fixture.headers["admin"])


def location_persistence(fixture):
    ids = seed(fixture)
    response = edit_location(fixture, ids)
    with fixture.Session() as db:
        loc = db.get(models.Location, ids["location"])
        listed = fixture.get("/admin/locations", role="admin").json()
        return {"http": response.status_code, "same_id": response.json().get("id") == ids["location"],
                "stored": [loc.name, loc.zone, loc.department],
                "listed": next([row["name"], row["zone"], row["department"]] for row in listed if row["id"] == ids["location"])}


def location_relationships(fixture):
    ids = seed(fixture)
    response = edit_location(fixture, ids)
    with fixture.Session() as db:
        assignment = db.get(models.WorkerLocation, ids["assignment"])
        incident = db.get(models.Incident, ids["incident"])
        return {"http": response.status_code,
                "camera_location_preserved": db.get(models.Camera, ids["camera"]).location_id == ids["location"],
                "worker_assignment_preserved": (assignment.worker_id, assignment.location_id) == (fixture.worker_id, ids["location"]),
                "incident_preserved": (incident.location_id, incident.camera_id, incident.status, incident.missing_items) == (ids["location"], ids["camera"], "open", ["helmet"]),
                "rule_location_preserved": db.get(models.SafetyRule, ids["rule"]).location_id == ids["location"],
                "counts": [db.query(model).count() for model in (models.Camera, models.WorkerLocation, models.Incident, models.SafetyRule)]}


def renamed_instruction(fixture):
    ids = seed(fixture)
    edit_location(fixture, ids)
    with fixture.Session() as db:
        instruction = db.get(models.SafetyInstruction, ids["instruction"])
        return {"title": instruction.title, "content_has_name": "Alpha Updated" in instruction.content,
                "same_rule": instruction.safety_rule_id == ids["rule"],
                "instructions": db.query(models.SafetyInstruction).count(), "acknowledgements": db.query(models.Acknowledgement).count()}


def rule_persistence(fixture):
    ids = seed(fixture)
    response = fixture.client.patch(f"/admin/safety-rules/{ids['rule']}", json=RULE_INPUT, headers=fixture.headers["admin"])
    with fixture.Session() as db:
        rule = db.get(models.SafetyRule, ids["rule"])
        return {"http": response.status_code, "same_id": response.json().get("id") == ids["rule"],
                "stored": [rule.ppe_type, rule.severity_level], "same_location": rule.location_id == ids["location"],
                "rules": db.query(models.SafetyRule).count(), "incidents": db.query(models.Incident).count()}


def refresh_rule(fixture):
    ids = seed(fixture)
    now = [0.0]
    reloader = PPERuleReloader(ids["camera"], interval_seconds=5.0, session_factory=fixture.Session, clock=lambda: now[0])
    before = sorted(reloader.load())
    response = fixture.client.patch(f"/admin/safety-rules/{ids['rule']}", json=RULE_INPUT, headers=fixture.headers["admin"])
    now[0] = 4.0
    early = reloader.poll()
    now[0] = 6.0
    refreshed = sorted(reloader.poll() or [])
    now[0] = 12.0
    return {"http": response.status_code, "before": before, "before_interval": early,
            "after_interval": refreshed, "unchanged": reloader.poll()}


def updated_instruction(fixture):
    ids = seed(fixture)
    fixture.client.patch(f"/admin/safety-rules/{ids['rule']}", json=RULE_INPUT, headers=fixture.headers["admin"])
    with fixture.Session() as db:
        instruction = db.get(models.SafetyInstruction, ids["instruction"])
        guidance = fixture.get("/worker/safety-instructions", role="worker").json()
        item = next(row for row in guidance if row["instruction_id"] == ids["instruction"])
        return {"title": instruction.title, "instructions": db.query(models.SafetyInstruction).count(),
                "same_rule": instruction.safety_rule_id == ids["rule"], "old_acknowledgements": db.query(models.Acknowledgement).count(),
                "equipment": item["equipment"], "acknowledged": item["acknowledged"]}


def run_tests():
    runner = CaseRunner("test_new_feature_editing.py")
    runner.run("LOC-01", "Location update persists through a fresh session and list API", LOCATION_INPUT,
               {"http": 200, "same_id": True, "stored": ["Alpha Updated", "A2", "Operations"], "listed": ["Alpha Updated", "A2", "Operations"]}, location_persistence)
    runner.run("LOC-02", "Editing preserves camera, worker assignment, incident and rule relationships", LOCATION_INPUT,
               {"http": 200, "camera_location_preserved": True, "worker_assignment_preserved": True, "incident_preserved": True, "rule_location_preserved": True, "counts": [1, 1, 1, 1]}, location_relationships)
    runner.run("LOC-03", "Rename updates linked instruction wording without replacing acknowledgements", LOCATION_INPUT,
               {"title": "Helmet Required at Alpha Updated", "content_has_name": True, "same_rule": True, "instructions": 1, "acknowledgements": 1}, renamed_instruction)
    runner.run("PPE-01", "PPE and severity update persists without replacing rule or incident", RULE_INPUT,
               {"http": 200, "same_id": True, "stored": ["Safety Vest", "Critical"], "same_location": True, "rules": 1, "incidents": 1}, rule_persistence)
    runner.run("PPE-02", "Existing reloader picks up an edited rule after its polling interval", {"patch": RULE_INPUT, "clock_seconds": [0, 4, 6, 12]},
               {"http": 200, "before": ["helmet"], "before_interval": None, "after_interval": ["vest"], "unchanged": None}, refresh_rule)
    runner.run("PPE-03", "Edited rule updates existing worker instruction and requires fresh acknowledgement", RULE_INPUT,
               {"title": "Safety Vest Required at Alpha", "instructions": 1, "same_rule": True, "old_acknowledgements": 0, "equipment": ["Safety Vest"], "acknowledged": False}, updated_instruction)
    return runner.finish()


if __name__ == "__main__":
    raise SystemExit(run_tests())
