import time
from collections import defaultdict, deque

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import settings
from .database import init_db
from .routers import access, admin, ai, auth, doctor, medications, patient

app = FastAPI(
    title="MediFact AI API",
    description="Two-sided healthcare management platform: patient medical records, verified AI extraction, medications, doctor portal, consent-based sharing.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_hits: dict[str, deque] = defaultdict(deque)


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    if settings.rate_limit_enabled and request.url.path.startswith("/api/"):
        ip = request.client.host if request.client else "unknown"
        now = time.time()
        window = _hits[ip]
        while window and now - window[0] > 60:
            window.popleft()
        if len(window) >= settings.rate_limit_per_minute:
            return JSONResponse(status_code=429, content={"detail": "Too many requests. Please wait a moment and try again."},
                                headers={"Retry-After": "60"})
        window.append(now)
    return await call_next(request)


@app.on_event("startup")
def on_startup():
    init_db()
    settings.storage_dir.mkdir(parents=True, exist_ok=True)


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "medifact-ai", "groq_configured": bool(settings.groq_api_key),
            "storage": str(settings.storage_dir)}


@app.get("/")
def root():
    return {"name": "MediFact AI API", "docs": "/docs", "health": "/api/health"}


for r in (auth.router, patient.router, medications.router, doctor.router, access.router, access.doctor_router, ai.router,
          admin.router, doctor.public_router_alt):
    app.include_router(r)
