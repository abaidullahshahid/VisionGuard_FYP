# VisionGuard — Smart Workplace Safety Management System

Final Year Project, Department of Software Engineering, FAST-NUCES Chiniot-Faisalabad.
Team: Abaidullah Shahid (22F-3732), Adnan Hussain (22F-3696), Maliha Munir (22F-3647).
Supervisor: Saqib Ameer.

VisionGuard watches workplace cameras with computer vision, detects missing PPE
(helmet, safety vest, gloves) and entry into restricted areas, records each
violation as an incident with a snapshot, and alerts safety officers in the app
and by email.

## Features

- **Admin:** users and roles, locations, cameras (webcam, RTSP/IP, mobile camera, video file),
  safety rules (one or more PPE items, or restricted areas), restricted zones drawn on camera views,
  email alert settings.
- **Safety officer:** live video feed with AI detection, incident register with evidence,
  corrective actions, safety instructions, daily compliance records with CSV export.
- **Worker:** assigned locations, safety instructions to acknowledge, assigned tasks.

## Project structure

| Folder | Contents |
|---|---|
| `frontend/` | React web app (Create React App) |
| `backend/` | FastAPI REST API, PostgreSQL models, services |
| `backend/ai_module/` | YOLO11 PPE detection, tracking, violation and restricted-zone engines |
| `backend/testing/` | Automated scripts, isolation support, manual confirmations and execution reports |

## Requirements

- Python 3.10 or newer
- Node.js 18 or newer
- PostgreSQL with a database named `visionguard`
- A webcam, phone camera app or RTSP camera (optional for testing: a video file)

## Setup (first time)

**Backend**

```
cd backend
python -m venv venv
venv\Scripts\pip install -r requirements.txt
copy .env.example .env
```

Edit `backend/.env`: database URL, a secret key, and a Gmail address with an
App Password for alert emails. Then create the demo accounts:

```
venv\Scripts\python seed.py
```

Optional, faster AI on Intel CPUs:

```
venv\Scripts\python export_openvino.py
```

**Frontend**

```
cd frontend
npm install
```

## Run

Use two terminals and keep both open.

```
cd backend
venv\Scripts\python -m uvicorn main:app --reload --port 8000
```

```
cd frontend
npm start
```

Open http://localhost:3000. The API documentation is at http://127.0.0.1:8000/docs.

## Tests

```powershell
cd backend
venv\Scripts\python -B -m testing.automated.test_new_feature_editing
venv\Scripts\python -B -m testing.automated.test_new_feature_incident_reports
venv\Scripts\python -B -m testing.automated.test_new_feature_analytics
```

Run each script in a fresh process. The focused suites establish an in-memory
database before application imports, capture email and isolate evidence storage.
For guarded legacy-script commands, manual runners and limitations, see
[backend/testing/README.md](backend/testing/README.md). Do not run blanket test
discovery or configured-database checks against project data.

Recorded results: **433 existing assertion checks passed**, **49 focused functional
cases passed**, **16 developer-confirmed manual cases passed**, **0 failed** and
**9 blocked automated checks**. Assertion checks and independent test cases are
different units. Original evidence and the final summary are in
[backend/testing/reports/](backend/testing/reports/); manual confirmations are in
[backend/testing/manual/manual_test_report.txt](backend/testing/manual/manual_test_report.txt).

```
cd frontend
npm test
```

## Not in the repository

`backend/.env` (private settings), database backups, incident evidence, Python
environments, `node_modules`, large sample videos, generated annotated media and
the generated OpenVINO model folder (rebuilt by `export_openvino.py`) stay local.
The runtime `best_ppe_yolo11n.pt` checkpoint and the additional fine-tuned checkpoint
are included under `backend/ai_module/models/`; the detector defaults to the former.
