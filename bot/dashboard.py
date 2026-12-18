from __future__ import annotations
import hmac, secrets
from fastapi import FastAPI, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from bot.config import Settings
from bot.db import Database
from bot.services.backup import BackupService

def create_dashboard(settings: Settings, db: Database, backup: BackupService | None = None) -> FastAPI:
    app=FastAPI(title="Ultimate Telegram Bot Dashboard", docs_url=None, redoc_url=None)
    serializer=URLSafeTimedSerializer(settings.dashboard_secret,salt="telegram-dashboard")
    def authenticated(request: Request) -> bool:
        token=request.cookies.get("dashboard_session","")
        try:
            data=serializer.loads(token,max_age=8*60*60)
            return data.get("user")==settings.dashboard_username
        except (BadSignature,SignatureExpired):
            return False
    @app.get("/health")
    async def health():
        return {"status":"ok","database":"connected" if db.conn else "disconnected"}
    @app.get("/login",response_class=HTMLResponse)
    async def login_page():
        return """<html><body><h2>Telegram Bot Dashboard</h2><form method='post'><input name='username' placeholder='Username'><input name='password' type='password' placeholder='Password'><button>Login</button></form></body></html>"""
    @app.post("/login")
    async def login(username: str=Form(...),password: str=Form(...)):
        good_user=hmac.compare_digest(username,settings.dashboard_username)
        good_pass=hmac.compare_digest(password,settings.dashboard_password)
        if not (good_user and good_pass):
            return HTMLResponse("Invalid credentials",status_code=401)
        response=RedirectResponse("/",status_code=303)
        response.set_cookie("dashboard_session",serializer.dumps({"user":username}),httponly=True,secure=settings.dashboard_cookie_secure,samesite="strict")
        return response
    @app.post("/logout")
    async def logout():
        response=RedirectResponse("/login",status_code=303); response.delete_cookie("dashboard_session"); return response
    @app.get("/")
    async def home(request: Request):
        if not authenticated(request): return RedirectResponse("/login")
        return HTMLResponse("""<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>Ultimate Telegram Bot</title><style>body{font:16px system-ui;background:#101827;color:#eef2ff;margin:0;padding:24px}main{max-width:900px;margin:auto}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:14px}.card{background:#1d2a3d;padding:18px;border-radius:14px}.muted{color:#a9b8cc}button{padding:10px 14px;border:0;border-radius:8px;cursor:pointer}pre{white-space:pre-wrap}</style></head><body><main><h1>Ultimate Telegram Bot</h1><p class="muted">Management dashboard · AI disabled</p><div class="grid"><section class="card"><div class="muted">Groups</div><h2 id="groups">—</h2></section><section class="card"><div class="muted">Warnings</div><h2 id="warnings">—</h2></section><section class="card"><div class="muted">Open reports</div><h2 id="reports">—</h2></section></div><h2>Connected groups</h2><section class="card"><pre id="group-list">Loading…</pre></section><p><button onclick="fetch('/api/backups/create',{method:'POST'}).then(r=>r.json()).then(x=>alert(JSON.stringify(x)))">Create database backup</button> <button onclick="location.href='/api/backups'">View backups</button></p><form method="post" action="/logout"><button>Log out</button></form></main><script>Promise.all([fetch('/api/overview'),fetch('/api/groups')]).then(async ([a,b])=>{let x=await a.json(),y=await b.json();document.getElementById('groups').textContent=x.groups;document.getElementById('warnings').textContent=x.warnings;document.getElementById('reports').textContent=x.open_reports;document.getElementById('group-list').textContent=JSON.stringify(y.groups,null,2)}).catch(e=>document.getElementById('group-list').textContent=String(e));</script></body></html>""")
    @app.get("/api/overview")
    async def overview(request: Request):
        if not authenticated(request): return JSONResponse({"error":"unauthorized"},status_code=401)
        chats=await db.fetchone("SELECT COUNT(*) n FROM chat_settings")
        warns=await db.fetchone("SELECT COUNT(*) n FROM warnings")
        reports=await db.fetchone("SELECT COUNT(*) n FROM reports WHERE status='open'")
        return {"groups":chats["n"],"warnings":warns["n"],"open_reports":reports["n"]}
    @app.get("/api/groups")
    async def groups(request: Request):
        if not authenticated(request): return JSONResponse({"error":"unauthorized"},status_code=401)
        rows=await db.fetchall("SELECT chat_id,language,links_enabled,antiflood_enabled FROM chat_settings ORDER BY chat_id")
        return {"groups":[dict(r) for r in rows]}
    @app.get("/api/logs")
    async def logs(request: Request):
        if not authenticated(request): return JSONResponse({"error":"unauthorized"},status_code=401)
        rows=await db.fetchall("SELECT * FROM admin_logs ORDER BY id DESC LIMIT 100")
        return {"logs":[dict(r) for r in rows]}
    @app.get("/api/backups")
    async def backups(request: Request):
        if not authenticated(request): return JSONResponse({"error":"unauthorized"},status_code=401)
        items=await backup.list_backups() if backup else []
        return {"backups":items}
    @app.post("/api/backups/create")
    async def create_backup(request: Request):
        if not authenticated(request): return JSONResponse({"error":"unauthorized"},status_code=401)
        if not backup: return JSONResponse({"error":"backup service unavailable"},status_code=503)
        path=await backup.create()
        return {"created":path.name}
    return app
