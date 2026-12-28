# Attention Verification System

## Run (Python 3.10 to 3.12)
    cd backend
    python -m venv venv
    venv\Scripts\activate          (Mac/Linux: source venv/bin/activate)
    pip install -r requirements.txt
    python app.py

**Main link: http://127.0.0.1:5000**

## Decision rule
| Signals failed (visual, interaction, verification) | Result |
|---|---|
| 0 | ATTENTIVE, highly engaged |
| 1 or 2 | ATTENTIVE, less engaged |
| All 3 | DISTRACTED |

A question is asked only when visual or interaction evidence is weak.

## REST API
- GET /api/topics
- POST /api/sessions
- POST /api/sessions/<id>/frame
- POST /api/sessions/<id>/answer
- POST /api/sessions/<id>/end
- GET, DELETE /api/history

## Limits
- Mouse and keyboard activity is detected only inside this web page.
- Thresholds are starting values; tune them in app.py.
- Local prototype: there is no login, so do not expose it publicly as is.
