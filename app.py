#!/usr/bin/env python3
"""
Eisenhower Matrix Todo — Railway Ready
Database: SQLite (persisten di Railway via volume)
"""

import json, os, sqlite3, webbrowser
from datetime import date, datetime, timedelta
from pathlib import Path
from flask import Flask, request, jsonify, session, redirect

app = Flask(__name__, static_folder=None)
app.secret_key = os.environ.get("SECRET_KEY", "eisenhower-secret-2024")

DB_PATH = os.environ.get("DB_PATH", str(Path(__file__).parent / "data" / "tasks.db"))
URGENCY_DAYS = 3

AVATARS = ["🐮","🐯","🦁","🐸","🦊","🐧","🦄","🐻","🐼","🦋","🦅","🐬","🦖","🌸","⭐","🍀","🔥","💎","🎯","🚀"]

# ── DB Setup ──────────────────────────────────────────────────────────────────
def get_db():
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_db() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            avatar TEXT NOT NULL,
            created TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS tasks (
            id TEXT PRIMARY KEY,
            text TEXT NOT NULL,
            deadline TEXT,
            important INTEGER DEFAULT 1,
            done INTEGER DEFAULT 0,
            created TEXT NOT NULL,
            user_id TEXT,
            user_name TEXT,
            user_avatar TEXT,
            status TEXT DEFAULT 'todo'
        );
        -- add status column if upgrading existing DB
        
        """)

init_db()

# migrate: add status col if not exists
def migrate_db():
    with get_db() as db:
        cols = [r[1] for r in db.execute("PRAGMA table_info(tasks)").fetchall()]
        if "status" not in cols:
            db.execute("ALTER TABLE tasks ADD COLUMN status TEXT DEFAULT 'todo'")
migrate_db()


# ── Helpers ───────────────────────────────────────────────────────────────────
def days_left(dl):
    if not dl: return None
    try: return (datetime.strptime(dl, "%Y-%m-%d").date() - date.today()).days
    except: return None

def auto_quad(imp, deadline):
    days = days_left(deadline)
    if days is None: return "q1" if imp else "q4"
    urgent = days <= URGENCY_DAYS
    if urgent and imp:     return "q1"
    if not urgent and imp: return "q2"
    if urgent and not imp: return "q3"
    return "q4"

def enrich_task(row):
    t = dict(row)
    t["important"] = bool(t["important"])
    t["done"]      = bool(t["done"])
    days = days_left(t.get("deadline"))
    t["days_left"] = days
    t["quad"]      = auto_quad(t["important"], t.get("deadline"))
    imp = t["important"]
    if t.get("deadline") and days is not None and days <= URGENCY_DAYS:
        t["moved"] = (imp and t["quad"] == "q1") or (not imp and t["quad"] == "q3")
    else:
        t["moved"] = False
    if not t.get("status"): t["status"] = "todo"
    return t

# ── Auth routes ───────────────────────────────────────────────────────────────
@app.route("/api/login", methods=["POST"])
def login():
    data = request.json
    name   = (data.get("name") or "").strip()
    avatar = data.get("avatar", "🐮")
    if not name: return jsonify({"error": "Nama wajib diisi"}), 400
    with get_db() as db:
        row = db.execute("SELECT * FROM users WHERE name=?", (name,)).fetchone()
        if row:
            user = dict(row)
            if user["avatar"] != avatar:
                db.execute("UPDATE users SET avatar=? WHERE id=?", (avatar, user["id"]))
                user["avatar"] = avatar
        else:
            uid = datetime.now().strftime("%Y%m%d%H%M%S%f")
            db.execute("INSERT INTO users VALUES (?,?,?,?)",
                       (uid, name, avatar, date.today().isoformat()))
            user = {"id": uid, "name": name, "avatar": avatar}
    session["user"] = user
    return jsonify(user)

@app.route("/api/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"ok": True})

@app.route("/api/me")
def me():
    return jsonify(session.get("user"))

# ── Task routes ───────────────────────────────────────────────────────────────
@app.route("/api/tasks")
def get_tasks():
    with get_db() as db:
        rows = db.execute("SELECT * FROM tasks ORDER BY created ASC").fetchall()
    return jsonify([enrich_task(r) for r in rows])

@app.route("/api/tasks", methods=["POST"])
def add_task():
    data = request.json
    user = session.get("user", {})
    tid  = datetime.now().strftime("%Y%m%d%H%M%S%f")
    with get_db() as db:
        db.execute(
            "INSERT INTO tasks VALUES (?,?,?,?,?,?,?,?,?,?)",
            (tid, data["text"], data.get("deadline") or None,
             1 if data.get("important", True) else 0, 0,
             date.today().isoformat(),
             user.get("id"), user.get("name"), user.get("avatar"),
             data.get("status", "todo"))
        )
        row = db.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
    return jsonify(enrich_task(row))

@app.route("/api/tasks/<tid>", methods=["PATCH"])
def update_task(tid):
    data = request.json
    with get_db() as db:
        row = db.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
        if not row: return jsonify({"error": "not found"}), 404
        t = dict(row)
        if "text"      in data: t["text"]      = data["text"]
        if "deadline"  in data: t["deadline"]  = data["deadline"] or None
        if "important" in data: t["important"] = 1 if data["important"] else 0
        if "done"      in data: t["done"]      = 1 if data["done"] else 0
        if "status"    in data: t["status"]    = data["status"]
        db.execute(
            "UPDATE tasks SET text=?,deadline=?,important=?,done=?,status=? WHERE id=?",
            (t["text"], t["deadline"], t["important"], t["done"], t.get("status","todo"), tid)
        )
        row = db.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
    return jsonify(enrich_task(row))

@app.route("/api/tasks/<tid>", methods=["DELETE"])
def delete_task(tid):
    with get_db() as db:
        db.execute("DELETE FROM tasks WHERE id=?", (tid,))
    return jsonify({"ok": True})

@app.route("/api/avatars")
def get_avatars():
    return jsonify(AVATARS)

# ── Seed ──────────────────────────────────────────────────────────────────────
def seed():
    today = date.today()
    samples = [
        ("Submit laporan RDKK ke provinsi", (today+timedelta(1)).isoformat(), True),
        ("Rekap data petani kecamatan baru", (today+timedelta(10)).isoformat(), True),
        ("Konfirmasi jadwal pengiriman pupuk", (today+timedelta(2)).isoformat(), False),
        ("Update grup WhatsApp distributor", (today+timedelta(14)).isoformat(), False),
        ("Rencanakan target penyaluran semester", None, True),
        ("Scroll feed berita", None, False),
    ]
    with get_db() as db:
        count = db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
        if count == 0:
            for text, dl, imp in samples:
                tid = datetime.now().strftime("%Y%m%d%H%M%S%f") + text[:3]
                db.execute("INSERT INTO tasks VALUES (?,?,?,?,?,?,?,?,?,?)",
                           (tid, text, dl, 1 if imp else 0, 0,
                            today.isoformat(), None, "System", "🌱", "todo"))

seed()

# ── HTML ──────────────────────────────────────────────────────────────────────
HTML = r"""<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Eisenhower Todo</title>
<style>
:root{
  --bg:#f5f4f0;--surface:#fff;--border:#e2e0d8;
  --text:#1a1917;--muted:#888780;--accent:#7F77DD;
  --q1:#EEEDFE;--q1t:#26215C;--q2:#FCEBEB;--q2t:#501313;
  --q3:#FAEEDA;--q3t:#412402;--q4:#F1EFE8;--q4t:#2C2C2A;
  --red:#E24B4A;--amber:#EF9F27;--green:#639922;
  --radius:10px;--shadow:0 1px 3px rgba(0,0,0,.07);
}
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;background:var(--bg);color:var(--text);font-size:14px;min-height:100vh}

/* ── Login Screen ── */
#login-screen{display:flex;align-items:center;justify-content:center;min-height:100vh;padding:20px}
.login-card{background:var(--surface);border:1px solid var(--border);border-radius:16px;padding:32px;width:360px;max-width:100%}
.login-card h1{font-size:18px;font-weight:700;margin-bottom:4px;display:flex;align-items:center;gap:8px}
.login-card p{font-size:12px;color:var(--muted);margin-bottom:24px}
.avatar-grid{display:grid;grid-template-columns:repeat(5,1fr);gap:8px;margin-bottom:20px}
.avatar-opt{font-size:22px;width:44px;height:44px;border-radius:10px;border:2px solid var(--border);background:var(--bg);cursor:pointer;display:flex;align-items:center;justify-content:center;transition:border-color .1s,background .1s}
.avatar-opt.selected{border-color:var(--accent);background:#EEEDFE}
.login-name{width:100%;padding:9px 12px;border:1px solid var(--border);border-radius:8px;font-size:14px;background:var(--bg);color:var(--text);outline:none;margin-bottom:14px}
.login-name:focus{border-color:var(--accent)}
.btn-login{width:100%;padding:10px;background:var(--accent);color:#fff;border:none;border-radius:8px;font-size:14px;font-weight:600;cursor:pointer}
.btn-login:hover{background:#6B63C9}

/* ── App ── */
#app{display:none}
header{background:var(--surface);border-bottom:1px solid var(--border);padding:12px 20px;display:flex;align-items:center;gap:10px;position:sticky;top:0;z-index:10}
header h1{font-size:15px;font-weight:600;flex:1}
.user-chip{display:flex;align-items:center;gap:6px;padding:4px 10px;background:var(--bg);border:1px solid var(--border);border-radius:99px;cursor:pointer;font-size:12px}
.user-chip:hover{background:var(--border)}
.sync-dot{width:7px;height:7px;border-radius:50%;background:#ccc}
.sync-txt{font-size:11px;color:var(--muted)}

.fab{position:fixed;bottom:24px;right:24px;z-index:50;background:var(--accent);color:#fff;border:none;border-radius:99px;padding:12px 20px;font-size:13px;font-weight:600;cursor:pointer;box-shadow:0 4px 16px rgba(127,119,221,.4);display:flex;align-items:center;gap:7px}
.fab:hover{background:#6B63C9}

.matrix{display:grid;grid-template-columns:1fr 1fr;gap:10px;padding:14px 18px;max-width:1100px;margin:0 auto}
.quadrant{background:var(--surface);border-radius:var(--radius);border:1px solid var(--border);overflow:hidden;display:flex;flex-direction:column}
.q-head{padding:11px 13px 9px;border-bottom:1px solid var(--border)}
.q-head-row{display:flex;align-items:center;gap:8px}
.q-num{width:24px;height:24px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:10px;font-weight:700;flex-shrink:0}
.q1 .q-num{background:var(--q1);color:var(--q1t)}.q2 .q-num{background:var(--q2);color:var(--q2t)}
.q3 .q-num{background:var(--q3);color:var(--q3t)}.q4 .q-num{background:var(--q4);color:var(--q4t)}
.q-label{font-size:12px;font-weight:600}.q-hint{font-size:11px;color:var(--muted);margin-top:1px;padding-left:32px}
.q-body{padding:7px;flex:1;display:flex;flex-direction:column;gap:5px;min-height:90px}
.q-empty{font-size:12px;color:var(--muted);text-align:center;padding:18px 0;font-style:italic}

.task-card{border:1px solid var(--border);border-radius:8px;padding:8px 9px;background:var(--bg);display:flex;gap:7px;align-items:flex-start;cursor:grab;border-left:3px solid #ccc;transition:box-shadow .12s}
.task-card:hover{box-shadow:var(--shadow)}
.task-card.done{opacity:.4}.task-card.done .task-name{text-decoration:line-through}
.task-card.dragging{opacity:.25}
.urgency-red{border-left-color:var(--red)!important}
.urgency-amber{border-left-color:var(--amber)!important}
.urgency-green{border-left-color:var(--green)!important}
input[type=checkbox]{width:14px;height:14px;accent-color:var(--accent);cursor:pointer;margin-top:2px;flex-shrink:0}
.task-body{flex:1;min-width:0}
.task-name{font-size:12px;line-height:1.35;word-break:break-word}
.task-meta{display:flex;align-items:center;gap:5px;margin-top:4px;flex-wrap:wrap}
.chip{font-size:10px;padding:1px 6px;border-radius:99px}
.dc-red{background:#FCEBEB;color:#A32D2D}.dc-amber{background:#FAEEDA;color:#854F0B}
.dc-green{background:#EAF3DE;color:#3B6D11}.dc-gray{background:#F1EFE8;color:#5F5E5A}
.chip-moved{background:#EEEDFE;color:#534AB7}
.chip-user{background:var(--surface);border:1px solid var(--border);color:var(--muted);display:flex;align-items:center;gap:3px}
.status-btn{font-size:10px;padding:2px 8px;border-radius:99px;border:none;cursor:pointer;font-weight:500;white-space:nowrap;transition:background .1s}
.st-todo{background:#F1EFE8;color:#5F5E5A}.st-todo:hover{background:#e3e1d8}
.st-wip{background:#FFF0C2;color:#7A4F00}.st-wip:hover{background:#ffe9a0}
.st-done{background:#DFF3D1;color:#2E6B13}.st-done:hover{background:#c8ecb4}
/* progress bar */
.q-progress{padding:0 10px 8px;display:flex;flex-direction:column;gap:3px}
.q-prog-bar{height:5px;border-radius:99px;background:var(--border);overflow:hidden}
.q-prog-fill{height:100%;border-radius:99px;background:var(--accent);transition:width .4s ease}
.q-prog-label{font-size:10px;color:var(--muted);display:flex;justify-content:space-between}
.task-actions{display:flex;gap:2px;flex-shrink:0}
.icon-btn{background:none;border:none;cursor:pointer;color:var(--muted);font-size:13px;padding:2px 3px;border-radius:4px}
.icon-btn:hover{color:var(--text);background:var(--border)}
.del-btn:hover{color:var(--red)!important}

.legend{display:flex;gap:12px;padding:7px 18px;font-size:11px;color:var(--muted);flex-wrap:wrap;border-top:1px solid var(--border);background:var(--surface)}
.leg{display:flex;align-items:center;gap:4px}
.leg-dot{width:8px;height:8px;border-radius:50%}
.drop-zone{border:2px dashed var(--accent)!important;background:#EEEDFE30}

/* ── Modal shared ── */
.modal-bg{display:none;position:fixed;inset:0;background:rgba(0,0,0,.3);z-index:100;align-items:center;justify-content:center}
.modal-bg.open{display:flex;animation:fi .15s ease}
@keyframes fi{from{opacity:0}to{opacity:1}}
.modal{background:var(--surface);border-radius:var(--radius);padding:22px;width:370px;max-width:92vw;border:1px solid var(--border);animation:si .18s ease}
@keyframes si{from{opacity:0;transform:translateY(-10px)}to{opacity:1;transform:translateY(0)}}
.modal-head{display:flex;align-items:center;justify-content:space-between;margin-bottom:16px}
.modal-head h2{font-size:15px;font-weight:600}
.form-row{margin-bottom:12px}
.form-row label{display:block;font-size:11px;color:var(--muted);margin-bottom:4px;font-weight:500}
.form-row input[type=text],.form-row input[type=date]{width:100%;padding:8px 11px;border:1px solid var(--border);border-radius:7px;font-size:13px;background:var(--bg);color:var(--text);outline:none}
.form-row input:focus{border-color:var(--accent);background:var(--surface)}
.toggle-imp{display:flex;align-items:center;justify-content:center;gap:6px;padding:7px;border:1px solid var(--border);border-radius:7px;background:var(--bg);cursor:pointer;font-size:12px;user-select:none}
.toggle-imp.on{background:#EEEDFE;border-color:#AFA9EC;color:var(--q1t)}
.quad-preview{font-size:12px;color:var(--muted);text-align:center;padding:7px;background:var(--bg);border-radius:7px;margin-top:-4px}
.modal-actions{display:flex;gap:8px;justify-content:flex-end;margin-top:16px}
.btn{padding:7px 14px;border-radius:7px;border:none;cursor:pointer;font-size:13px;font-weight:500}
.btn-primary{background:var(--accent);color:#fff}.btn-primary:hover{background:#6B63C9}
.btn-ghost{background:var(--bg);border:1px solid var(--border)}.btn-ghost:hover{background:var(--border)}

@media(max-width:600px){.matrix{grid-template-columns:1fr;padding:10px}}
</style>
</head>
<body>

<!-- LOGIN -->
<div id="login-screen">
  <div class="login-card">
    <h1>📋 Eisenhower Todo</h1>
    <p>Pilih avatar dan masukkan nama kamu</p>
    <div class="avatar-grid" id="avatar-grid"></div>
    <input type="text" class="login-name" id="login-name" placeholder="Nama kamu..." maxlength="30"/>
    <button class="btn-login" onclick="doLogin()">Masuk →</button>
  </div>
</div>

<!-- APP -->
<div id="app">
  <header>
    <svg width="20" height="20" viewBox="0 0 22 22" fill="none"><rect x="1" y="1" width="9" height="9" rx="2" fill="#CECBF6"/><rect x="12" y="1" width="9" height="9" rx="2" fill="#F7C1C1"/><rect x="1" y="12" width="9" height="9" rx="2" fill="#FAC775"/><rect x="12" y="12" width="9" height="9" rx="2" fill="#D3D1C7"/></svg>
    <h1>Eisenhower Todo Matrix</h1>
    <span class="sync-dot" id="sync-dot"></span>
    <span class="sync-txt" id="sync-txt">sync...</span>
    <div class="user-chip" id="user-chip" onclick="doLogout()">
      <span id="header-avatar"></span>
      <span id="header-name"></span>
      <span style="color:var(--muted);font-size:10px">keluar</span>
    </div>
  </header>

  <div class="matrix">
    <div class="quadrant q1" id="quad-q1" ondragover="qOver(event,'q1')" ondrop="qDrop(event,'q1')" ondragleave="qLeave(event)">
      <div class="q-head"><div class="q-head-row"><div class="q-num">I</div><div class="q-label">Urgent & Penting</div></div><div class="q-hint">Kerjakan sekarang</div>
        <div class="q-progress"><div class="q-prog-bar"><div class="q-prog-fill" id="prog-q1" style="width:0%"></div></div><div class="q-prog-label"><span id="prog-lbl-q1">0 / 0 selesai</span><span id="prog-pct-q1">0%</span></div></div>
      </div>
      <div class="q-body" id="body-q1"></div>
    </div>
    <div class="quadrant q2" id="quad-q2" ondragover="qOver(event,'q2')" ondrop="qDrop(event,'q2')" ondragleave="qLeave(event)">
      <div class="q-head"><div class="q-head-row"><div class="q-num">II</div><div class="q-label">Penting, Tak Mendesak</div></div><div class="q-hint">Jadwalkan</div>
        <div class="q-progress"><div class="q-prog-bar"><div class="q-prog-fill" id="prog-q2" style="width:0%"></div></div><div class="q-prog-label"><span id="prog-lbl-q2">0 / 0 selesai</span><span id="prog-pct-q2">0%</span></div></div>
      </div>
      <div class="q-body" id="body-q2"></div>
    </div>
    <div class="quadrant q3" id="quad-q3" ondragover="qOver(event,'q3')" ondrop="qDrop(event,'q3')" ondragleave="qLeave(event)">
      <div class="q-head"><div class="q-head-row"><div class="q-num">III</div><div class="q-label">Mendesak, Tak Penting</div></div><div class="q-hint">Delegasikan</div>
        <div class="q-progress"><div class="q-prog-bar"><div class="q-prog-fill" id="prog-q3" style="width:0%"></div></div><div class="q-prog-label"><span id="prog-lbl-q3">0 / 0 selesai</span><span id="prog-pct-q3">0%</span></div></div>
      </div>
      <div class="q-body" id="body-q3"></div>
    </div>
    <div class="quadrant q4" id="quad-q4" ondragover="qOver(event,'q4')" ondrop="qDrop(event,'q4')" ondragleave="qLeave(event)">
      <div class="q-head"><div class="q-head-row"><div class="q-num">IV</div><div class="q-label">Tidak Keduanya</div></div><div class="q-hint">Eliminasi</div>
        <div class="q-progress"><div class="q-prog-bar"><div class="q-prog-fill" id="prog-q4" style="width:0%"></div></div><div class="q-prog-label"><span id="prog-lbl-q4">0 / 0 selesai</span><span id="prog-pct-q4">0%</span></div></div>
      </div>
      <div class="q-body" id="body-q4"></div>
    </div>
  </div>

  <div class="legend">
    <div class="leg"><div class="leg-dot" style="background:var(--red)"></div>Lewat/Hari ini</div>
    <div class="leg"><div class="leg-dot" style="background:var(--amber)"></div>1–3 hari</div>
    <div class="leg"><div class="leg-dot" style="background:var(--green)"></div>4–7 hari</div>
    <div class="leg"><div class="leg-dot" style="background:#ccc"></div>>7 hari</div>
    <div class="leg" style="margin-left:auto"><span class="chip chip-moved">⇢ dipindah</span> = bergeser karena deadline</div>
  </div>
</div>

<button class="fab" id="fab" onclick="openAdd()" style="display:none">
  <svg width="14" height="14" viewBox="0 0 14 14" fill="none"><path d="M7 1v12M1 7h12" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>
  Tambah Tugas
</button>

<!-- Add Modal -->
<div class="modal-bg" id="add-modal">
  <div class="modal">
    <div class="modal-head"><h2>Tambah Tugas</h2><button class="icon-btn" onclick="closeAdd()" style="font-size:17px">✕</button></div>
    <div class="form-row"><label>Nama tugas *</label><input type="text" id="new-text" placeholder="Contoh: Laporan RDKK..."/></div>
    <div class="form-row"><label>Deadline</label><input type="date" id="new-dl"/></div>
    <div class="form-row"><label>Prioritas</label><div class="toggle-imp on" id="add-imp" onclick="toggleAddImp()"><span id="add-imp-ic">★</span> <span id="add-imp-lb">Penting</span></div></div>
    <div class="form-row"><label>Status Awal</label><div style="display:flex;gap:6px"><button type="button" class="status-btn st-todo" id="add-st-todo" onclick="setAddStatus('todo')" style="flex:1">⬜ Belum Mulai</button><button type="button" class="status-btn" id="add-st-wip" onclick="setAddStatus('wip')" style="flex:1">🔄 Dikerjakan</button></div></div>
    <div class="quad-preview" id="add-preview"></div>
    <div class="modal-actions"><button class="btn btn-ghost" onclick="closeAdd()">Batal</button><button class="btn btn-primary" onclick="submitAdd()">+ Tambah</button></div>
  </div>
</div>

<!-- Edit Modal -->
<div class="modal-bg" id="edit-modal">
  <div class="modal">
    <div class="modal-head"><h2>Edit Tugas</h2><button class="icon-btn" onclick="closeEdit()" style="font-size:17px">✕</button></div>
    <div class="form-row"><label>Nama tugas</label><input type="text" id="edit-text"/></div>
    <div class="form-row"><label>Deadline</label><input type="date" id="edit-dl"/></div>
    <div class="form-row"><label>Prioritas</label><div class="toggle-imp" id="edit-imp" onclick="toggleEditImp()"><span id="edit-imp-ic">☆</span> <span id="edit-imp-lb">Tidak Penting</span></div></div>
    <div class="form-row"><label>Status</label><div style="display:flex;gap:6px"><button type="button" class="status-btn st-todo" id="es-todo" onclick="setEditStatus('todo')" style="flex:1">⬜ Belum Mulai</button><button type="button" class="status-btn" id="es-wip" onclick="setEditStatus('wip')" style="flex:1">🔄 Dikerjakan</button><button type="button" class="status-btn" id="es-done" onclick="setEditStatus('done')" style="flex:1">✅ Selesai</button></div></div>
    <div class="modal-actions"><button class="btn btn-ghost" onclick="closeEdit()">Batal</button><button class="btn btn-primary" onclick="submitEdit()">Simpan</button></div>
  </div>
</div>

<script>
const AVATARS_LIST = [];
let tasks=[], user=null, addImp=true, editImp=false, editId=null, dragId=null, addStatus='todo', editStatus='todo';
const today=new Date(); today.setHours(0,0,0,0);

// ── Avatar grid ──────────────────────────────────────────────────────────────
let selAvatar = '🐮';
async function buildAvatarGrid(){
  const res = await fetch('/api/avatars'); const avs = await res.json();
  avs.forEach(a=>{AVATARS_LIST.push(a)});
  const g = document.getElementById('avatar-grid');
  avs.forEach(a=>{
    const d=document.createElement('div');
    d.className='avatar-opt'+(a===selAvatar?' selected':'');
    d.textContent=a; d.onclick=()=>{selAvatar=a;document.querySelectorAll('.avatar-opt').forEach(x=>x.classList.remove('selected'));d.classList.add('selected');};
    g.appendChild(d);
  });
}
buildAvatarGrid();

// ── Login ────────────────────────────────────────────────────────────────────
async function doLogin(){
  const name=document.getElementById('login-name').value.trim();
  if(!name){document.getElementById('login-name').focus();return;}
  const r=await fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name,avatar:selAvatar})});
  user=await r.json();
  showApp();
}
document.getElementById('login-name').addEventListener('keydown',e=>{if(e.key==='Enter')doLogin();});

async function doLogout(){
  await fetch('/api/logout',{method:'POST'});
  user=null; document.getElementById('app').style.display='none';
  document.getElementById('fab').style.display='none';
  document.getElementById('login-screen').style.display='flex';
}

function showApp(){
  document.getElementById('login-screen').style.display='none';
  document.getElementById('app').style.display='block';
  document.getElementById('fab').style.display='flex';
  document.getElementById('header-avatar').textContent=user.avatar;
  document.getElementById('header-name').textContent=user.name;
  fetchTasks();
}

// ── Init: check session ───────────────────────────────────────────────────────
(async()=>{
  const r=await fetch('/api/me'); const me=await r.json();
  if(me){user=me;showApp();}
})();

// ── Tasks ─────────────────────────────────────────────────────────────────────
function daysLeft(dl){if(!dl)return null;const d=new Date(dl);d.setHours(0,0,0,0);return Math.round((d-today)/86400000);}
function urgCls(d){if(d===null)return'';if(d<=0)return'urgency-red';if(d<=3)return'urgency-amber';if(d<=7)return'urgency-green';return'';}
function chipCls(d){if(d===null)return'dc-gray';if(d<=0)return'dc-red';if(d<=3)return'dc-amber';if(d<=7)return'dc-green';return'dc-gray';}
function dlLabel(d,dl){if(d===null||!dl)return'';if(d<0)return`Lewat ${Math.abs(d)} hari`;if(d===0)return'Hari ini!';if(d===1)return'Besok';return`${d} hari lagi`;}
function esc(s){return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')}

async function fetchTasks(){
  try{
    const r=await fetch('/api/tasks'); tasks=await r.json(); render();
    const now=new Date().toLocaleTimeString('id-ID',{hour:'2-digit',minute:'2-digit',second:'2-digit'});
    document.getElementById('sync-dot').style.background='#639922';
    document.getElementById('sync-txt').textContent='sync '+now;
  }catch{
    document.getElementById('sync-dot').style.background='var(--red)';
    document.getElementById('sync-txt').textContent='offline';
  }
}

function render(){
  ['q1','q2','q3','q4'].forEach(q=>{
    const el=document.getElementById('body-'+q);
    const stOrder={todo:0,wip:1,done:2};
    const list=tasks.filter(t=>t.quad===q).sort((a,b)=>{
      const so=(stOrder[a.status??'todo']??0)-(stOrder[b.status??'todo']??0);
      if(so!==0)return so;
      return (a.days_left??9999)-(b.days_left??9999);
    });
    if(!list.length){el.innerHTML='<div class="q-empty">Tidak ada tugas</div>';return;}
    el.innerHTML=list.map(t=>{
      const d=t.days_left,uc=urgCls(d),cc=chipCls(d),lb=dlLabel(d,t.deadline);
      const uname=t.user_name||'System', uav=t.user_avatar||'🌱';
      const st=t.status||'todo';
      const stCls={todo:'st-todo',wip:'st-wip',done:'st-done'}[st];
      const stLbl={todo:'⬜ Belum Mulai',wip:'🔄 Dikerjakan',done:'✅ Selesai'}[st];
      return`<div class="task-card ${uc} ${st==='done'?'done':''}" draggable="true" id="c-${t.id}"
        ondragstart="ds(event,'${t.id}')" ondragend="de(event)">
        <div class="task-body">
          <div class="task-name">${esc(t.text)}</div>
          <div class="task-meta">
            <button class="status-btn ${stCls}" onclick="cycleStatus('${t.id}','${st}')">${stLbl}</button>
            ${t.deadline?`<span class="chip ${cc}">📅 ${t.deadline}${lb?' · '+lb:''}</span>`:''}
            ${t.moved?'<span class="chip chip-moved">⇢ dipindah</span>':''}
            <span class="chip chip-user" title="${esc(uname)}">${uav} ${esc(uname)}</span>
          </div>
        </div>
        <div class="task-actions">
          <button class="icon-btn" onclick="openEdit('${t.id}')">✎</button>
          <button class="icon-btn del-btn" onclick="delTask('${t.id}')">✕</button>
        </div>
      </div>`;
    }).join('');
  });
}

function updateProgress(){
  ['q1','q2','q3','q4'].forEach(q=>{
    const list=tasks.filter(t=>t.quad===q);
    const total=list.length;
    const done=list.filter(t=>t.status==='done').length;
    const wip=list.filter(t=>t.status==='wip').length;
    const pct=total===0?0:Math.round((done/total)*100);
    const fill=document.getElementById('prog-'+q);
    const lbl=document.getElementById('prog-lbl-'+q);
    const pctEl=document.getElementById('prog-pct-'+q);
    if(fill){fill.style.width=pct+'%';fill.style.background=pct===100?'#639922':pct>0?'var(--accent)':'var(--border)';}
    if(lbl){
      const parts=[];
      if(done)parts.push(`✅ ${done} selesai`);
      if(wip)parts.push(`🔄 ${wip} dikerjakan`);
      if(total-done-wip>0)parts.push(`⬜ ${total-done-wip} belum`);
      lbl.textContent=parts.join(' · ')||'kosong';
    }
    if(pctEl)pctEl.textContent=pct+'%';
  });
  });
}

async function cycleStatus(id,cur){
  const next={todo:'wip',wip:'done',done:'todo'}[cur]||'todo';
  const done=next==='done';
  await fetch('/api/tasks/'+id,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({status:next,done})});
  fetchTasks();
}
async function delTask(id){await fetch('/api/tasks/'+id,{method:'DELETE'});fetchTasks();}

// ── Add Modal ─────────────────────────────────────────────────────────────────
function calcPreview(){
  const dl=document.getElementById('new-dl').value||null;
  const labels={q1:'⚡ Kuadran I — Urgent & Penting',q2:'📅 Kuadran II — Penting, Tak Mendesak',q3:'🔔 Kuadran III — Mendesak, Tak Penting',q4:'💤 Kuadran IV — Tidak Keduanya'};
  let days=null;if(dl){const d=new Date(dl);d.setHours(0,0,0,0);days=Math.round((d-today)/86400000);}
  const u=days!==null&&days<=3;
  const q=u&&addImp?'q1':(!u&&addImp?'q2':(u&&!addImp?'q3':'q4'));
  document.getElementById('add-preview').textContent='→ '+labels[q];
}
function openAdd(){document.getElementById('add-modal').classList.add('open');setTimeout(()=>document.getElementById('new-text').focus(),60);calcPreview();}
function closeAdd(){document.getElementById('add-modal').classList.remove('open');}
function toggleAddImp(){
  addImp=!addImp;
  const el=document.getElementById('add-imp');el.classList.toggle('on',addImp);
  document.getElementById('add-imp-ic').textContent=addImp?'★':'☆';
  document.getElementById('add-imp-lb').textContent=addImp?'Penting':'Tidak Penting';
  calcPreview();
}
document.getElementById('new-dl').addEventListener('change',calcPreview);
async function submitAdd(){
  const text=document.getElementById('new-text').value.trim();if(!text)return;
  const deadline=document.getElementById('new-dl').value||null;
  await fetch('/api/tasks',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text,deadline,important:addImp})});
  document.getElementById('new-text').value='';closeAdd();fetchTasks();
}
document.getElementById('new-text').addEventListener('keydown',e=>{if(e.key==='Enter')submitAdd();});

// ── Edit Modal ────────────────────────────────────────────────────────────────
function setEditStatus(s){
  editStatus=s;
  ['todo','wip','done'].forEach(x=>{
    const b=document.getElementById('es-'+x);
    if(b){const cls={todo:'st-todo',wip:'st-wip',done:'st-done'}[x];b.className='status-btn '+(x===s?cls:'');b.style.outline=x===s?'2px solid var(--accent)':'none';}
  });
}
function openEdit(id){
  const t=tasks.find(t=>t.id===id);if(!t)return;
  editId=id;editImp=t.important;editStatus=t.status||'todo';
  document.getElementById('edit-text').value=t.text;
  document.getElementById('edit-dl').value=t.deadline||'';
  const el=document.getElementById('edit-imp');el.classList.toggle('on',editImp);
  document.getElementById('edit-imp-ic').textContent=editImp?'★':'☆';
  document.getElementById('edit-imp-lb').textContent=editImp?'Penting':'Tidak Penting';
  setEditStatus(editStatus);
  document.getElementById('edit-modal').classList.add('open');
}
function closeEdit(){document.getElementById('edit-modal').classList.remove('open');editId=null;}
function toggleEditImp(){
  editImp=!editImp;
  const el=document.getElementById('edit-imp');el.classList.toggle('on',editImp);
  document.getElementById('edit-imp-ic').textContent=editImp?'★':'☆';
  document.getElementById('edit-imp-lb').textContent=editImp?'Penting':'Tidak Penting';
}
async function submitEdit(){
  const text=document.getElementById('edit-text').value.trim();if(!text)return;
  const deadline=document.getElementById('edit-dl').value||null;
  await fetch('/api/tasks/'+editId,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({text,deadline,important:editImp,status:editStatus,done:editStatus==='done'})});
  closeEdit();fetchTasks();
}

// ── Drag & drop ───────────────────────────────────────────────────────────────
function ds(e,id){dragId=id;e.dataTransfer.effectAllowed='move';setTimeout(()=>{const el=document.getElementById('c-'+id);if(el)el.classList.add('dragging');},0);}
function de(){if(dragId){const el=document.getElementById('c-'+dragId);if(el)el.classList.remove('dragging');}dragId=null;document.querySelectorAll('.quadrant').forEach(q=>q.classList.remove('drop-zone'));}
function qOver(e,q){e.preventDefault();document.getElementById('quad-'+q).classList.add('drop-zone');}
function qLeave(e){e.currentTarget.classList.remove('drop-zone');}
async function qDrop(e,q){
  e.preventDefault();e.currentTarget.classList.remove('drop-zone');if(!dragId)return;
  await fetch('/api/tasks/'+dragId,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({important:q==='q1'||q==='q2'})});
  fetchTasks();
}

// ── Close on backdrop / Escape ────────────────────────────────────────────────
document.getElementById('add-modal').addEventListener('click',e=>{if(e.target===e.currentTarget)closeAdd();});
document.getElementById('edit-modal').addEventListener('click',e=>{if(e.target===e.currentTarget)closeEdit();});
document.addEventListener('keydown',e=>{if(e.key==='Escape'){closeAdd();closeEdit();}});

// ── Set default deadline ──────────────────────────────────────────────────────
const def=new Date(today);def.setDate(def.getDate()+5);
document.getElementById('new-dl').value=def.toISOString().split('T')[0];

setInterval(()=>{if(user)fetchTasks();},3000);
</script>
</body>
</html>"""

@app.route("/")
def index():
    return HTML

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    print(f"\n  Eisenhower Todo — buka: http://localhost:{port}\n")
    try: webbrowser.open(f"http://localhost:{port}")
    except: pass
    app.run(host="0.0.0.0", port=port, debug=False)
