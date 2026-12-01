from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from app.config import settings
from app.database import get_db
from app.dependencies import NotAuthenticatedException, get_current_user
from app.models.user import User
from app.routers import auth, finance, matches, players, teams
from app.templating import templates

APP_DIR = Path(__file__).resolve().parent


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(
    title=settings.APP_NAME,
    lifespan=lifespan,
)

app.add_middleware(
    SessionMiddleware,
    secret_key=settings.SECRET_KEY,
    session_cookie="fg_session",
    max_age=60 * 60 * 24 * 7,
    same_site="lax",
    https_only=(settings.ENVIRONMENT == "production"),
)


@app.exception_handler(NotAuthenticatedException)
async def not_authenticated_handler(request: Request, exc: NotAuthenticatedException):
    return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)


app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")
app.include_router(auth.router)
app.include_router(players.router)
app.include_router(teams.router)
app.include_router(matches.router)
app.include_router(finance.router)


@app.get("/", response_class=HTMLResponse)
def home(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    db.execute(text("SELECT 1"))
    db_label = (
        "SQLite (Local)"
        if settings.DATABASE_URL.startswith("sqlite")
        else "PostgreSQL (Serveur)"
    )
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "page_title": "Tableau de bord",
            "active_nav": "dashboard",
            "app_name": settings.APP_NAME,
            "environment": settings.ENVIRONMENT,
            "db_label": db_label,
            "current_user": current_user,
        },
    )