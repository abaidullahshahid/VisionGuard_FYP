# VisionGuard testing

- `automated/`: existing backend checks, the three focused new-feature suites, and synthetic zone/incident checks. The retained engine, monitor, shutdown and configured-data audit scripts have separate prerequisites; they are not part of a blanket safe suite.
- `support/`: shared isolation fixtures, the realtime CLI/drawing helper, and `fixtures/` containing the moved sample images, videos and zone JSON.
- `manual/`: detector/PPE CLI runners and `manual_test_report.txt` (MT-01–MT-16, explicitly developer-confirmed).
- `reports/`: unchanged execution reports and catalogue, `final_test_summary.txt`, and the moved generated AI outputs in `ai_output/`.

Run commands from `backend`, using the existing Python environment. These are direct scripts, not pytest-discoverable suites. No pytest installation is required.

```powershell
python -B -m testing.automated.test_new_feature_editing
python -B -m testing.automated.test_new_feature_incident_reports
python -B -m testing.automated.test_new_feature_analytics
```

Run each legacy functional script in a fresh, guarded process. For example, change only the module name below to select another reviewed functional script:

```powershell
@'
import runpy
from testing.support.functional_test_support import Fixture
with Fixture():
    runpy.run_module("testing.automated.test_workflows", run_name="__main__")
'@ | python -B -
```

The same pattern applies to `test_rules_and_deletes`, `test_password_reset`, `test_compliance_alerts`, `test_ppe_rules`, `test_restricted_zones`, `test_incident_persistence`, `test_glove_visibility` and `test_event_guard`. It preserves their original test logic while providing temporary evidence roots and outer isolation. Do not run blanket discovery or import `main`: application imports can execute PostgreSQL schema changes and startup can launch a scheduler.

Isolation must be established **before application imports**: memory-only SQLite engines, `get_db` overrides, captured email, blocked real SMTP/external connections, disabled scheduler startup, and disposable evidence storage. `functional_test_support` supplies these guards. Its Windows asyncio socket-pair exception is for internal event-loop communication. Use `-B` to avoid writing bytecode. Keep configured-PostgreSQL checks (`--postgres`, release audit), real-model/engine checks, performance assertions and signal/shutdown checks outside this guarded functional command. They require deliberate separate preparation; historical blocked results remain blocked.

Manual runner examples (these intentionally access the supplied camera/model/source):

```powershell
python -B -m testing.manual.test_detector --source "testing/support/fixtures/images/test.jpg"
python -B -m testing.manual.test_ppe_analyzer --source 0
python -B -m testing.support.test_realtime_pipeline --source 0
```

Do not enable incident persistence against the project database during test preparation. Real-camera, model and SMTP behavior is distinct from the automated SQLite/stub/captured-email evidence. The 16 manual passes are developer confirmations, not assistant-run tests or accuracy/performance measurements.

## Relocation and historical evidence

Old `backend/test_*.py` paths now map to `automated/`; `functional_test_support.py` maps to `support/`. The former `ai_module/test_zone_analyzer.py` and `test_incident_manager.py` map to `automated/`; detector/PPE CLI scripts map to `manual/`; the realtime runner maps to `support/`. `ai_module/Tests/` maps to `support/fixtures/`; `ai_module/output/` maps to `reports/ai_output/`; `backend/test_reports/` maps to `reports/`.

Historical reports were moved byte-for-byte. Their original command paths and line numbers describe the original execution layout. Do not rewrite those reports to match the current layout. The catalogue is representative evidence, not another test run or an SRS update. Assertion counts and independent test-case counts remain separate in the final summary.

The application imports drawing helpers from `ai_module.test_realtime_pipeline`. Windows symbolic-link privileges were unavailable, so that old path is an **NTFS hard link** to `support/test_realtime_pipeline.py`: one physical source file, two import paths, no copied implementation. Keep both paths linked when relocating the workspace; tools that copy/check out files may lose the hard-link relationship. Its AI imports and output paths are independent of which path imports it. Application code and model/evidence locations were not changed. The engine test's existing `backend/test.jpg` calibration prerequisite remains absent; this was not caused by the move and was not replaced with a different fixture. Frontend tests retain their existing React test-runner structure.
