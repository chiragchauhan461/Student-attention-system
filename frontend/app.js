const $ = id => document.getElementById(id);
const canvas = document.createElement("canvas");
let sid = null, stream = null, began = 0, lastInput = Date.now(), shown = 0;

["mousemove","mousedown","keydown","wheel","touchstart"].forEach(e =>
  addEventListener(e, () => lastInput = Date.now()));

async function api(url, options) {
  const r = await fetch(url, options);
  const data = r.status === 204 ? null : await r.json();
  if (!r.ok) throw new Error(data.error);
  return data;
}
const json = body => ({method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)});

function show(view) {
  document.querySelectorAll(".view").forEach(v => v.hidden = v.id !== view);
  $("error").textContent = "";
}

document.querySelectorAll("[data-view]").forEach(b => b.onclick = () => {
  if (sid) return $("error").textContent = "Close the session first.";
  show(b.dataset.view);
  if (b.dataset.view === "history") loadHistory();
});

api("/api/topics").then(list => list.forEach(t => $("topic").add(new Option(t))));

$("startForm").onsubmit = async e => {
  e.preventDefault();
  const button = e.submitter;
  button.disabled = true;
  try {
    stream = await navigator.mediaDevices.getUserMedia({video:{width:640, height:480}});
    ({id: sid} = await api("/api/sessions", json({name:$("name").value, role:$("role").value, topic:$("topic").value})));
    $("video").srcObject = stream;
    began = lastInput = Date.now();
    shown = 0;
    show("session");
    loop(sid);
  } catch (err) {
    stopCamera();
    $("error").textContent = err.name === "NotAllowedError" ? "Camera access was blocked. Allow it and try again." : err.message;
  }
  button.disabled = false;
};

async function loop(id) {
  if (sid !== id) return;
  const video = $("video");
  if (video.videoWidth) {
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d").drawImage(video, 0, 0);
    const blob = await new Promise(done => canvas.toBlob(done, "image/jpeg", .7));
    const body = new FormData();
    body.append("frame", blob);
    body.append("idle", (Date.now() - lastInput) / 1000);
    body.append("hidden", document.hidden ? 1 : 0);
    try {
      const d = await api(`/api/sessions/${id}/frame`, {method:"POST", body});
      if (sid === id) update(d);
    } catch (err) { $("error").textContent = err.message; }
  }
  setTimeout(() => loop(id), 1000);
}

function update(d) {
  $("error").textContent = "";
  $("status").textContent = d.calibrating ? "Look at the screen" : d.level === "distracted" ? "DISTRACTED" : "ATTENTIVE";
  $("status").className = d.level;
  $("level").textContent = {high:"Highly engaged", less:"Less engaged", distracted:"All signals failed"}[d.level];
  $("visual").textContent = d.note;
  $("interaction").textContent = d.interaction ? "Active" : "Inactive";
  $("verification").textContent = d.question ? "Waiting for answer" : d.verification === null ? "Not needed" : d.verification ? "Passed" : "Failed";
  const s = Math.floor((Date.now() - began) / 1000);
  $("timer").textContent = [s / 60, s % 60].map(n => String(Math.floor(n)).padStart(2, "0")).join(":");
  if (d.question && d.question.n !== shown) ask(d.question);
  if (!d.question && !$("feedback").textContent) $("quiz").close();
}

function ask(q) {
  shown = q.n;
  $("qText").textContent = q.text;
  $("feedback").textContent = "";
  $("options").replaceChildren(...q.options.map((text, choice) => {
    const b = document.createElement("button");
    b.textContent = text;
    b.onclick = async () => {
      $("options").replaceChildren();
      try {
        const r = await api(`/api/sessions/${sid}/answer`, json({choice}));
        $("feedback").textContent = `${r.correct ? "Correct." : "Answer: " + r.answer + "."} ${r.explanation}`;
      } catch (err) { $("feedback").textContent = err.message; }
      setTimeout(() => { $("quiz").close(); $("feedback").textContent = ""; }, 4000);
    };
    return b;
  }));
  $("quiz").showModal();
}
$("quiz").oncancel = e => e.preventDefault();

function stopCamera() {
  stream?.getTracks().forEach(t => t.stop());
  stream = null;
  $("video").srcObject = null;
}

$("close").onclick = async () => {
  const id = sid;
  sid = null;
  stopCamera();
  $("quiz").close();
  try {
    const r = await api(`/api/sessions/${id}/end`, {method:"POST"});
    const box = document.createElement("div");
    box.className = "panel narrow";
    [`${r.name}: ${r.result}`, `Highly engaged ${r.high}%`, `Less engaged ${r.less}%`,
     `Distracted ${r.distracted}%`, `Questions correct ${r.correct}/${r.asked}`].forEach((text, i) => {
      const el = document.createElement(i ? "div" : "strong");
      el.textContent = text;
      box.append(el);
    });
    $("summary").replaceChildren(box);
    show("summary");
  } catch (err) { show("home"); $("error").textContent = err.message; }
};

async function loadHistory() {
  const list = await api("/api/history");
  $("rows").replaceChildren(...list.map(r => {
    const tr = document.createElement("tr");
    [r.started, r.name, r.topic, `${Math.floor(r.duration/60)}m ${r.duration%60}s`,
     r.high + "%", r.less + "%", r.distracted + "%", `${r.correct}/${r.asked}`, r.result]
      .forEach(v => tr.insertCell().textContent = v);
    return tr;
  }));
}
$("clear").onclick = async () => {
  if (!confirm("Delete all history?")) return;
  await api("/api/history", {method:"DELETE"});
  loadHistory();
};
