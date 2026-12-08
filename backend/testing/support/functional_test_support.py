"""Isolated fixtures and result recording for the focused new-feature scripts."""

import csv
import importlib.abc
import io
import json
import os
from pathlib import Path
import shutil
import smtplib
import sys
import traceback
from uuid import uuid4


class IsolationBlocked(RuntimeError):
    pass


if "database" in sys.modules or "main" in sys.modules:
    raise IsolationBlocked("Run this script in a fresh process before importing the application")

sys.dont_write_bytecode = True
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["SMTP_USERNAME"] = ""
os.environ["SMTP_PASSWORD"] = ""
os.environ["VISIONGUARD_SECRET_KEY"] = "isolated-new-feature-tests-only"


class _ImportGuard(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname in ("main", "backend.main"):
            raise IsolationBlocked("Application entry point and startup migrations are disabled")


sys.meta_path.insert(0, _ImportGuard())


def _no_smtp(*args, **kwargs):
    raise IsolationBlocked("Real SMTP delivery is disabled")


smtplib.SMTP = smtplib.SMTP_SSL = _no_smtp

import sqlalchemy
from sqlalchemy.engine import make_url
from sqlalchemy.pool import StaticPool

_create_engine = sqlalchemy.create_engine


def _memory_engine(url, *args, **kwargs):
    parsed = make_url(url)
    if parsed.get_backend_name() != "sqlite" or parsed.database not in (None, "", ":memory:"):
        raise IsolationBlocked("Only in-memory SQLite databases are permitted")
    return _create_engine(url, *args, **kwargs)


sqlalchemy.create_engine = _memory_engine

_temporary_roots = set()
_report_root = Path(__file__).resolve().parents[1] / "reports"


def _allowed_path(value):
    if isinstance(value, int):
        return True
    path = Path(os.fsdecode(value)).resolve()
    return any(path == root or root in path.parents for root in _temporary_roots)


def _audit(event, args):
    if event == "socket.connect":
        caller = sys._getframe(1)
        if not (caller.f_code.co_name == "_fallback_socketpair" and caller.f_globals.get("__name__") == "socket"):
            raise IsolationBlocked("External network connections are disabled")
    if event == "open" and len(args) >= 3:
        mode, flags = args[1:3]
        writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
            isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)
        )
        if writing and not _allowed_path(args[0]):
            raise IsolationBlocked("File writes outside temporary evidence storage are disabled")
    if event in ("os.mkdir", "os.remove", "os.rmdir") and not _allowed_path(args[0]):
        raise IsolationBlocked("Filesystem changes outside temporary storage are disabled")
    if event in ("os.rename", "os.link") and not all(_allowed_path(value) for value in args[:2]):
        raise IsolationBlocked("Filesystem moves outside temporary storage are disabled")


sys.addaudithook(_audit)

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker
from database import get_db
import models
from routers import admin, auth, officer, worker
from services import alert_email_service, compliance_service, email_service, incident_service
from ai_module import incident_manager

compliance_service.ComplianceScheduler.start = lambda *args, **kwargs: None
alert_email_service.run_inline = True


class Fixture:
    """Fresh database, role headers, captured mail and temporary evidence per case."""

    def __enter__(self):
        self.temporary = _report_root / (".new-features-temp-" + uuid4().hex)
        _temporary_roots.add(self.temporary)
        self.temporary.mkdir()  # Inherited workspace ACLs, including on Windows.
        self.old_roots = (incident_service.BACKEND_ROOT, incident_service.EVIDENCE_ROOT, incident_manager.EVIDENCE_ROOT)
        incident_service.BACKEND_ROOT = self.temporary
        incident_service.EVIDENCE_ROOT = self.temporary / "ai_module" / "evidence"
        incident_manager.EVIDENCE_ROOT = incident_service.EVIDENCE_ROOT
        incident_service.EVIDENCE_ROOT.mkdir(parents=True)
        self.outbox = []
        email_service.transport = self.outbox.append
        self.engine = _memory_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        models.Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        with self.Session() as db:
            for role in ("admin", "officer", "worker"):
                db.add(models.User(name=role.title(), email=f"{role}@test.local", password="not-used-for-token-fixtures", role=role, status="active", department="Production"))
            db.add_all([
                models.Location(name="Alpha", zone="A", department="Production"),
                models.Location(name="Bravo", zone="B", department="Logistics"),
                models.Location(name="Charlie", zone="C", department="Production"),
            ])
            db.commit()
            self.headers = {
                user.role: {"Authorization": "Bearer " + auth.create_token(user.id, user.role, user.name)}
                for user in db.query(models.User).all()
            }
            self.worker_id = db.query(models.User).filter_by(role="worker").one().id
            self.location_ids = {loc.name: loc.id for loc in db.query(models.Location).all()}
        app = FastAPI()
        for module in (auth, admin, officer, worker):
            app.include_router(module.router)

        def override_db():
            with self.Session() as db:
                yield db

        app.dependency_overrides[get_db] = override_db
        self.client = TestClient(app)
        return self

    def __exit__(self, *args):
        self.client.close()
        models.Base.metadata.drop_all(self.engine)
        self.engine.dispose()
        incident_service.BACKEND_ROOT, incident_service.EVIDENCE_ROOT, incident_manager.EVIDENCE_ROOT = self.old_roots
        shutil.rmtree(self.temporary)
        _temporary_roots.discard(self.temporary)

    def get(self, path, params=None, role="officer"):
        return self.client.get(path, params=params, headers=self.headers.get(role, {}))


def csv_rows(response):
    if response.status_code != 200:
        raise AssertionError(f"Expected CSV HTTP 200; actual {response.status_code}: {response.text}")
    if not response.headers.get("content-type", "").startswith("text/csv"):
        raise AssertionError(f"Expected CSV content type; actual {response.headers}")
    return list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))


class CaseRunner:
    def __init__(self, script):
        self.script = script
        self.results = []

    def run(self, test_id, name, inputs, expected, exercise):
        actual = None
        try:
            with Fixture() as fixture:
                actual = exercise(fixture)
                assert actual == expected, f"Expected {expected!r}; actual {actual!r}"
            status, error = "Pass", ""
        except IsolationBlocked as exc:
            status, error = "Blocked", str(exc)
        except Exception:
            status, error = "Fail", traceback.format_exc()
        result = {"id": test_id, "name": name, "inputs": inputs, "expected": expected, "actual": actual, "status": status, "error": error}
        self.results.append(result)
        print(json.dumps(result, default=str), flush=True)

    def finish(self):
        counts = {status: sum(row["status"] == status for row in self.results) for status in ("Pass", "Fail", "Blocked")}
        print("VG_NEW_RESULT=" + json.dumps({"script": self.script, "cases": self.results, "counts": counts}, default=str), flush=True)
        return 1 if counts["Fail"] else 2 if counts["Blocked"] else 0
