import os, sqlite3, threading, time, uuid, random
from collections import deque
from pathlib import Path
import cv2, numpy as np, mediapipe as mp
from flask import Flask, request, jsonify

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "backend" / "attention.db"
app = Flask(__name__, static_folder=str(ROOT / "frontend"), static_url_path="")
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024
LIVE = {}  # active sessions, memory only

# topic: (question, options, correct index, explanation). Edit to match your lesson.
BANK = {
 "Python": [
  ("Which type is immutable?", ["List", "Tuple", "Dictionary"], 1, "A tuple cannot be changed after creation."),
  ("What does len([1, 2, 3]) return?", ["2", "3", "6"], 1, "len() counts the items."),
  ("Which keyword defines a function?", ["func", "def", "lambda only"], 1, "Named functions start with def.")],
 "DBMS": [
  ("Which key uniquely identifies a row?", ["Foreign key", "Primary key", "Index"], 1, "A primary key is unique and not null."),
  ("Which command reads data?", ["SELECT", "UPDATE", "DROP"], 0, "SELECT retrieves rows."),
  ("What does normalization reduce?", ["Redundancy", "Security", "Tables"], 0, "It reduces repeated data.")],
 "Computer Networks": [
  ("Which device routes between networks?", ["Switch", "Router", "Hub"], 1, "Routers forward packets between networks."),
  ("What does DNS do?", ["Encrypts data", "Maps names to IPs", "Assigns MACs"], 1, "DNS resolves domain names."),
  ("Which protocol is reliable?", ["UDP", "TCP", "IP"], 1, "TCP acknowledges and resends data.")],
}

def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con

with db() as c:
    c.execute("""CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, name TEXT, role TEXT,
      topic TEXT, started TEXT, duration INT, high INT, less INT, distracted INT,
      correct INT, asked INT, result TEXT)""")

def features(img, mesh):
    """Return (eyes_open, yaw, pitch, gaze) or None if no face."""
    res = mesh.process(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    if not res.multi_face_landmarks:
        return None
    h, w = img.shape[:2]
    p = np.array([(l.x * w, l.y * h) for l in res.multi_face_landmarks[0].landmark])
    d = lambda a, b: np.linalg.norm(p[a] - p[b])
    ear = lambda a, b, c, e, f, g: (d(b, g) + d(c, f)) / (2 * d(a, e) + 1e-6)
    eyes = (ear(33,160,158,133,153,144) + ear(362,385,387,263,373,380)) / 2
    yaw = (p[1][0] - p[234][0]) / (p[454][0] - p[234][0] + 1e-6)
    pitch = (p[1][1] - p[10][1]) / (p[152][1] - p[10][1] + 1e-6)
    gaze = ((p[468][0]-p[33][0]) / (p[133][0]-p[33][0]+1e-6) +
            (p[473][0]-p[362][0]) / (p[263][0]-p[362][0]+1e-6)) / 2
    return eyes > 0.18, yaw, pitch, gaze

@app.get("/")
def home():
    return app.send_static_file("index.html")

@app.get("/api/topics")
def topics():
    return jsonify(list(BANK))

@app.post("/api/sessions")
def start():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()[:60]
    if not name or data.get("topic") not in BANK:
        return jsonify(error="Enter a name and choose a topic."), 400
    sid = uuid.uuid4().hex
    LIVE[sid] = dict(
        name=name, role=str(data.get("role", "Student"))[:20], topic=data["topic"],
        start=time.time(), started=time.strftime("%d %b %Y, %H:%M"),
        mesh=mp.solutions.face_mesh.FaceMesh(max_num_faces=1, refine_landmarks=True),
        lock=threading.Lock(), base=[], window=deque(maxlen=10),
        count={"high": 0, "less": 0, "distracted": 0},
        pending=None, asked_at=0, ver=None, ver_at=0, asked=0, correct=0,
        questions=random.sample(BANK[data["topic"]], len(BANK[data["topic"]])))
    return jsonify(id=sid), 201

@app.post("/api/sessions/<sid>/frame")
def frame(sid):
    s = LIVE.get(sid)
    file = request.files.get("frame")
    if not s or not file:
        return jsonify(error="Session not found."), 404
    # Decoded in memory only; never written to disk.
    img = cv2.imdecode(np.frombuffer(file.read(), np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return jsonify(error="Invalid image."), 400
    idle = request.form.get("idle", 0, type=float)
    hidden = request.form.get("hidden") == "1"
    with s["lock"]:
        now, f, ok, note = time.time(), features(img, s["mesh"]), False, "Face not visible"
        if f:
            eyes, *pose = f
            if len(s["base"]) < 5 and eyes:
                s["base"].append(pose)  # calibration
            base = np.median(s["base"], axis=0) if s["base"] else pose
            diff = np.abs(np.array(pose) - base)
            if not eyes: note = "Eyes closed"
            elif diff[0] > .10 or diff[1] > .09: note = "Head turned away"
            elif diff[2] > .12: note = "Looking away"
            else: ok, note = True, "Facing the screen"
        s["window"].append(ok)
        visual = len(s["window"]) < 5 or sum(s["window"]) / len(s["window"]) >= .6
        active = idle < 30 and not hidden

        if s["pending"] and now - s["asked_at"] > 30:
            s.update(pending=None, ver=False, ver_at=now)
        if s["ver"] is not None and now - s["ver_at"] > 60:
            s["ver"] = None
        if (not s["pending"] and len(s["window"]) >= 5 and not (visual and active)
                and now - s["asked_at"] > 60):
            s["pending"] = s["questions"][s["asked"] % len(s["questions"])]
            s["asked_at"], s["ver"] = now, None
            s["asked"] += 1

        fails = [visual, active, s["ver"]].count(False)
        key = "high" if fails == 0 else "distracted" if fails == 3 else "less"
        s["count"][key] += 1
        q = s["pending"]
        return jsonify(level=key, visual=visual, interaction=active, verification=s["ver"],
                       note=note, calibrating=len(s["base"]) < 5,
                       question={"n": s["asked"], "text": q[0], "options": q[1]} if q else None)

@app.post("/api/sessions/<sid>/answer")
def answer(sid):
    s = LIVE.get(sid)
    if not s:
        return jsonify(error="Session not found."), 404
    with s["lock"]:
        q = s["pending"]
        if not q:
            return jsonify(error="Time is up."), 409
        ok = (request.get_json(silent=True) or {}).get("choice") == q[2]
        s.update(pending=None, ver=ok, ver_at=time.time())
        s["correct"] += ok
        return jsonify(correct=ok, answer=q[1][q[2]], explanation=q[3])

@app.post("/api/sessions/<sid>/end")
def end(sid):
    s = LIVE.pop(sid, None)
    if not s:
        return jsonify(error="Session not found."), 404
    with s["lock"]:
        s["mesh"].close()
    total = sum(s["count"].values())
    pct = {k: round(v * 100 / total) if total else 0 for k, v in s["count"].items()}
    result = ("No data" if not total else "DISTRACTED" if pct["distracted"] > 40
              else "Highly engaged" if pct["high"] >= 70 else "Less engaged")
    row = dict(id=sid, name=s["name"], role=s["role"], topic=s["topic"], started=s["started"],
               duration=int(time.time() - s["start"]), **pct,
               correct=s["correct"], asked=s["asked"], result=result)
    with db() as c:
        c.execute("""INSERT INTO sessions VALUES(:id,:name,:role,:topic,:started,:duration,
                     :high,:less,:distracted,:correct,:asked,:result)""", row)
    return jsonify(row)

@app.route("/api/history", methods=["GET", "DELETE"])
def history():
    # On a public server, history needs the ADMIN_PASSWORD (username: admin).
    password = os.environ.get("ADMIN_PASSWORD", "")
    auth = request.authorization
    if os.environ.get("PUBLIC") and not (password and auth and auth.username == "admin"
                                         and auth.password == password):
        return jsonify(error="Admin login required."), 401, {"WWW-Authenticate": 'Basic realm="History"'}
    with db() as c:
        if request.method == "DELETE":
            c.execute("DELETE FROM sessions")
            return "", 204
        return jsonify([dict(r) for r in c.execute("SELECT * FROM sessions ORDER BY rowid DESC")])

if __name__ == "__main__":
    import webbrowser
    threading.Timer(1, webbrowser.open, ["http://127.0.0.1:5000"]).start()
    app.run(host="127.0.0.1", port=5000, threaded=True)
