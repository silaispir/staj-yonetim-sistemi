"""Staj Yönetim Sistemi — uygulama giriş noktası.

Çalıştırma:  uvicorn app.main:app --reload
"""
from __future__ import annotations

import logging
import mimetypes
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app.config import get_settings
from app.database import SessionLocal, init_db, startup_lock
from app.routers import api, auth, pages, staff, student
from app.security import LoginRequired, current_user
from app.web import redirect, render

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
STATIC = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(_: FastAPI):
    from app.seed import seed_demo, seed_minimal

    with startup_lock():
        init_db()
        with SessionLocal() as db:
            if get_settings().seed_demo_data:
                seed_demo(db)
            else:
                seed_minimal(db)
            # Yönerge/SSS dosyaları ve site içeriği değiştiyse bilgi tabanı açılışta güncellenir
            from app.services import knowledge
            knowledge.seed_knowledge(db)
    yield


settings = get_settings()
app = FastAPI(title=settings.app_name, lifespan=lifespan, docs_url="/api/docs", redoc_url=None)
app.add_middleware(SessionMiddleware, secret_key=settings.secret_key, session_cookie="staj_session",
                   max_age=60 * 60 * 8, same_site="lax", https_only=settings.secure_cookies)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; frame-src 'self'; object-src 'self'",
    )
    return response


mimetypes.add_type("font/woff2", ".woff2")  # Windows kayıt defterinde olmayabilir
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/sw.js", include_in_schema=False)
def service_worker():
    # Service worker kök kapsamda sunulmalı (PWA)
    return FileResponse(STATIC / "js" / "sw.js", media_type="application/javascript")


@app.get("/manifest.webmanifest", include_in_schema=False)
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/saglik", include_in_schema=False)
def health():
    return {"durum": "ok"}


@app.exception_handler(LoginRequired)
async def login_required_handler(request: Request, _exc: LoginRequired):
    return redirect(f"/giris?next={request.url.path}")


@app.exception_handler(HTTPException)
async def http_error_handler(request: Request, exc: HTTPException):
    if request.url.path.startswith("/api/") or "application/json" in request.headers.get("accept", ""):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    with SessionLocal() as db:
        user = current_user(request, db)
        return render(request, "pages/error.html", user=user, code=exc.status_code, message=exc.detail,
                      status_code=exc.status_code)


for r in (pages.router, auth.router, student.router, staff.router, api.router):
    app.include_router(r)
