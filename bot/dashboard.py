from __future__ import annotations
import hmac, secrets
from fastapi import FastAPI, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from bot.config import Settings
from bot.db import Database

def create_dashboard(settings: Settings, db: Database) -> FastAPI:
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
        response.set_cookie("dashboard_session",serializer.dumps({"user":username}),httponly=True,secure=False,samesite="strict")
        return response
    @app.post("/logout")
    async def logout():
        response=RedirectResponse("/login",status_code=303); response.delete_cookie("dashboard_session"); return response
    @app.get("/")
    async def home(request: Request):
        if not authenticated(request): return RedirectResponse("/login")
        return HTMLResponse("<h1>Ultimate Telegram Bot</h1><p><a href='/api/overview'>Overview API</a></p><form method='post' action='/logout'><button>Logout</button></form>")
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
        return {"message":"Use the CLI backup command in the deployment host; backup files are never exposed as public URLs."}
    return app
