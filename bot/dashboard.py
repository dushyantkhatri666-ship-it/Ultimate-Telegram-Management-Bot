from __future__ import annotations
import hmac
from fastapi import FastAPI, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from bot.config import Settings
from bot.db import Database
from bot.services.backup import BackupService

def create_dashboard(settings: Settings, db: Database, backup: BackupService | None = None) -> FastAPI:
    app = FastAPI(title="Ultimate Telegram Manager", docs_url=None, redoc_url=None)
    serializer = URLSafeTimedSerializer(settings.dashboard_secret, salt="telegram-dashboard")

    def authenticated(request: Request) -> bool:
        token = request.cookies.get("dashboard_session", "")
        try:
            data = serializer.loads(token, max_age=8 * 60 * 60)
            return data.get("user") == settings.dashboard_username
        except (BadSignature, SignatureExpired):
            return False

    @app.get("/health")
    async def health():
        return {"status": "ok", "database": "connected" if db.conn else "disconnected"}

    @app.get("/login", response_class=HTMLResponse)
    async def login_page():
        return HTMLResponse(LOGIN_HTML.replace("{{ERROR}}", ""))

    @app.post("/login")
    async def login(username: str = Form(...), password: str = Form(...)):
        good_user = hmac.compare_digest(username, settings.dashboard_username)
        good_pass = hmac.compare_digest(password, settings.dashboard_password)
        if not (good_user and good_pass):
            return HTMLResponse(LOGIN_HTML.replace("{{ERROR}}", "Incorrect username or password."), status_code=401)
        response = RedirectResponse("/", status_code=303)
        response.set_cookie("dashboard_session", serializer.dumps({"user": username}), httponly=True,
                            secure=settings.dashboard_cookie_secure, samesite="strict")
        return response

    @app.post("/logout")
    async def logout():
        response = RedirectResponse("/login", status_code=303)
        response.delete_cookie("dashboard_session")
        return response

    @app.get("/")
    async def home(request: Request):
        if not authenticated(request):
            return RedirectResponse("/login")
        return HTMLResponse(DASHBOARD_HTML)

    @app.get("/api/overview")
    async def overview(request: Request):
        if not authenticated(request):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        chats = await db.fetchone("SELECT COUNT(*) n FROM chat_settings")
        warns = await db.fetchone("SELECT COUNT(*) n FROM warnings")
        reports = await db.fetchone("SELECT COUNT(*) n FROM reports WHERE status='open'")
        members = await db.fetchone("SELECT COUNT(*) n FROM member_activity")
        return {"groups": chats["n"], "warnings": warns["n"], "open_reports": reports["n"], "tracked_members": members["n"]}

    @app.get("/api/groups")
    async def groups(request: Request):
        if not authenticated(request):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        rows = await db.fetchall(
            "SELECT chat_id,language,links_enabled,antiflood_enabled,antiraid_enabled,captcha_enabled "
            "FROM chat_settings ORDER BY chat_id"
        )
        return {"groups": [dict(r) for r in rows]}

    @app.get("/api/logs")
    async def logs(request: Request):
        if not authenticated(request):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        rows = await db.fetchall("SELECT * FROM admin_logs ORDER BY id DESC LIMIT 100")
        return {"logs": [dict(r) for r in rows]}

    @app.get("/api/backups")
    async def backups(request: Request):
        if not authenticated(request):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        items = await backup.list_backups() if backup else []
        return {"backups": items}

    @app.post("/api/backups/create")
    async def create_backup(request: Request):
        if not authenticated(request):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        if not backup:
            return JSONResponse({"error": "backup service unavailable"}, status_code=503)
        path = await backup.create()
        return {"created": path.name}

    return app


LOGIN_HTML = """<!doctype html><html lang="en"><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>Sign in · Ultimate Manager</title><style>
*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;background:radial-gradient(circle at 15% 10%,#263b65,transparent 38%),#0a1020;color:#eef3ff;font:16px Inter,system-ui,sans-serif;padding:20px}.panel{width:min(420px,100%);padding:34px;border:1px solid #293858;border-radius:24px;background:#111c32;box-shadow:0 24px 80px #0008}.mark{font-size:34px}.muted{color:#9eacc6}.field{width:100%;padding:14px;margin:8px 0 16px;border:1px solid #354765;border-radius:12px;background:#0b1426;color:white}button{width:100%;padding:14px;border:0;border-radius:12px;background:linear-gradient(100deg,#6475f5,#9b5cf6);color:white;font-weight:800;font-size:15px}.error{color:#ff9aab;min-height:20px}</style></head><body><form class="panel" method="post" action="/login"><div class="mark">✦</div><h1>Welcome back</h1><p class="muted">Sign in to your Telegram command center.</p><div class="error">{{ERROR}}</div><label>Dashboard username</label><input class="field" name="username" autocomplete="username" required><label>Password</label><input class="field" name="password" type="password" autocomplete="current-password" required><button>Sign in securely →</button></form></body></html>"""

DASHBOARD_HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Ultimate Telegram Manager</title><style>
:root{color-scheme:dark;--bg:#0a1020;--panel:#111c32;--line:#263754;--muted:#9baac4;--text:#eff4ff;--accent:#8792ff}*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 85% 0%,#26345b66,transparent 34%),var(--bg);color:var(--text);font:15px Inter,system-ui,sans-serif}button{cursor:pointer;border:1px solid var(--line);border-radius:11px;padding:11px 15px;background:#1a2944;color:var(--text);font-weight:700}button.primary{background:linear-gradient(110deg,#5d70ed,#965ce7);border:0}.shell{max-width:1160px;margin:auto;padding:28px 22px}.top{display:flex;justify-content:space-between;align-items:center;gap:16px;margin-bottom:28px}.brand{display:flex;align-items:center;gap:13px}.logo{width:46px;height:46px;display:grid;place-items:center;border-radius:15px;background:linear-gradient(135deg,#6178f4,#a15be8);font-size:23px}.sub,.muted{color:var(--muted)}h1{font-size:25px;margin:0}h2{font-size:17px;margin:0 0 16px}.status{display:inline-flex;align-items:center;gap:8px;color:#9ce6c1;background:#15372f;padding:8px 12px;border-radius:30px;font-size:13px}.dot{width:8px;height:8px;border-radius:50%;background:#56d69b}.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:24px 0}.card,.section{background:linear-gradient(145deg,#15223a,#101a2d);border:1px solid var(--line);border-radius:18px;padding:20px}.metric{font-size:30px;font-weight:800;margin-top:9px;letter-spacing:-1px}.label{font-size:13px;color:var(--muted)}.layout{display:grid;grid-template-columns:1.2fr .8fr;gap:16px}.toolbar{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:15px}.table{width:100%;border-collapse:collapse;font-size:13px}.table th,.table td{text-align:left;padding:12px 8px;border-bottom:1px solid #25344e}.table th{color:var(--muted);font-weight:600}.pill{display:inline-block;border-radius:30px;padding:4px 8px;background:#203653;color:#b9caff;font-size:11px}.empty{padding:24px;text-align:center;color:var(--muted)}pre{white-space:pre-wrap;overflow-wrap:anywhere;color:#c9d5ed;font:13px ui-monospace,monospace}.foot{margin-top:22px;color:var(--muted);font-size:12px}@media(max-width:760px){.grid{grid-template-columns:repeat(2,1fr)}.layout{grid-template-columns:1fr}.shell{padding:18px 14px}.top{align-items:flex-start}.metric{font-size:26px}}</style></head><body><main class="shell"><header class="top"><div class="brand"><div class="logo">✦</div><div><h1>Ultimate Telegram Manager</h1><div class="sub">Control center · Community operations</div></div></div><div style="display:flex;gap:10px;align-items:center"><span class="status"><i class="dot"></i> Dashboard online</span><form method="post" action="/logout"><button>Sign out</button></form></div></header>
<section><div class="sub">OVERVIEW</div><h2 style="font-size:22px;margin:7px 0 0">Your communities at a glance</h2><div class="grid"><article class="card"><div class="label">Connected groups</div><div class="metric" id="groups">—</div></article><article class="card"><div class="label">Tracked members</div><div class="metric" id="members">—</div></article><article class="card"><div class="label">Warnings recorded</div><div class="metric" id="warnings">—</div></article><article class="card"><div class="label">Open reports</div><div class="metric" id="reports">—</div></article></div></section>
<div class="layout"><section class="section"><div class="toolbar"><h2 style="flex:1">Connected communities</h2><button onclick="loadGroups()">↻ Refresh</button></div><div style="overflow:auto"><table class="table"><thead><tr><th>Chat ID</th><th>Language</th><th>Link filter</th><th>Anti-flood</th><th>Anti-raid</th></tr></thead><tbody id="groupRows"><tr><td colspan="5" class="empty">Loading groups…</td></tr></tbody></table></div></section>
<section class="section"><h2>Database & backups</h2><p class="muted">Create a point-in-time database backup and review existing backup files.</p><div class="toolbar"><button class="primary" onclick="createBackup()">＋ Create backup</button><button onclick="loadBackups()">View backups</button></div><pre id="backupList">Backup list not loaded.</pre><h2 style="margin-top:22px">Recent admin activity</h2><pre id="logs">Loading activity…</pre></section></div><p class="foot">Security note: keep your dashboard password private and use the Railway HTTPS domain. Dashboard controls are read-only except for creating backups; group moderation settings are managed through the Telegram bot commands.</p></main>
<script>
async function api(path,options){const r=await fetch(path,options||{});if(!r.ok)throw new Error("Request failed ("+r.status+")");return r.json()}
async function loadOverview(){const x=await api("/api/overview");for(const [id,key] of [["groups","groups"],["members","tracked_members"],["warnings","warnings"],["reports","open_reports"]])document.getElementById(id).textContent=x[key]}
async function loadGroups(){const x=await api("/api/groups");const body=document.getElementById("groupRows");body.innerHTML="";if(!x.groups.length){body.innerHTML='<tr><td colspan="5" class="empty">No groups connected yet. Add the bot to a group to get started.</td></tr>';return}for(const g of x.groups){const tr=document.createElement("tr");tr.innerHTML="<td>"+g.chat_id+"</td><td>"+g.language+"</td><td>"+(g.links_enabled?"ON":"OFF")+"</td><td>"+(g.antiflood_enabled?"ON":"OFF")+"</td><td>"+(g.antiraid_enabled?"ON":"OFF")+"</td>";body.appendChild(tr)}}
async function loadBackups(){const x=await api("/api/backups");document.getElementById("backupList").textContent=x.backups.length?x.backups.map(b=>b.name+" · "+b.size_bytes+" bytes").join("\\n"):"No backups yet."}
async function createBackup(){try{const x=await api("/api/backups/create",{method:"POST"});document.getElementById("backupList").textContent="Created: "+x.created;await loadBackups()}catch(e){alert(e.message)}}
async function loadLogs(){const x=await api("/api/logs");document.getElementById("logs").textContent=x.logs.length?x.logs.slice(0,8).map(v=>v.created_at+" · "+v.action+" · "+v.admin_id).join("\\n"):"No admin activity yet."}
Promise.all([loadOverview(),loadGroups(),loadLogs()]).catch(e=>{document.getElementById("groupRows").innerHTML='<tr><td colspan="5" class="empty">Could not load dashboard data: '+e.message+'</td></tr>'});
</script></body></html>"""
