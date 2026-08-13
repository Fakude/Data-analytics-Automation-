"""Data Analytics Automation Platform — FastAPI entry point."""
import logging
import os

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

load_dotenv()

from middleware.error_handler import ErrorHandlerMiddleware
from routers import dashboard, s3, session, sheets, upload

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger("daa.main")

# ── App ───────────────────────────────────────────────────────────────────────
app = FastAPI(
    title="Data Analytics Automation Platform",
    description="Upload CSV/Excel data and generate interactive dashboards automatically.",
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
)

# ── Middleware ────────────────────────────────────────────────────────────────
app.add_middleware(ErrorHandlerMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],   # Tighten in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routers ───────────────────────────────────────────────────────────────────
app.include_router(session.router)
app.include_router(upload.router)
app.include_router(dashboard.router)
app.include_router(sheets.router)
app.include_router(s3.router)

# ── Static files (HTML/CSS/JS frontend) ──────────────────────────────────────
STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")


@app.on_event("startup")
async def startup():
    logger.info("Data Analytics Automation Platform started.")
    logger.info("API docs available at http://localhost:8000/api/docs")


@app.on_event("shutdown")
async def shutdown():
    # Clean up all sessions on shutdown
    import services.session_manager as sm
    sm.cleanup_expired_sessions()
    logger.info("Server shutting down — sessions cleaned up.")
