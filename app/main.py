from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request, status
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from app.config import settings
from app.database import get_db
from app.dependencies import (
    NotAuthenticatedException,
    PermissionDeniedException,
    get_current_user,
    get_effective_team_ids,
)
from app.models.user import User
from app.routers import auth, context, finance, matches, players, teams, upcoming_matches, users
from app.services.finance_service import (
    get_cash_summary,
    get_teams_cash_summary,
    list_transactions,
)
from app.services.match_service import list_matches
from app.services.player_service import get_player_counts
from app.services.stats_service import get_global_match_summary, get_player_leaderboard
from app.services.team_service import list_teams
from app.services.upcoming_match_service import (
    get_upcoming_counts_summary,
    list_upcoming_matches,
)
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


@app.exception_handler(PermissionDeniedException)
async def permission_denied_handler(request: Request, exc: PermissionDeniedException):
    return templates.TemplateResponse(
        request=request,
        name="errors/403.html",
        status_code=status.HTTP_403_FORBIDDEN,
        context={
            "app_name": settings.APP_NAME,
            "message": exc.message,
        },
    )


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    if exc.status_code == 404 and "text/html" in request.headers.get("accept", ""):
        return templates.TemplateResponse(
            request=request,
            name="errors/404.html",
            status_code=404,
            context={"app_name": settings.APP_NAME},
        )
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
    )


app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")
app.include_router(auth.router)
app.include_router(players.router)
app.include_router(teams.router)
app.include_router(matches.router)
app.include_router(upcoming_matches.router)
app.include_router(finance.router)
app.include_router(users.router)
app.include_router(context.router)


@app.get("/health", tags=["Système"])
def healthcheck(db: Session = Depends(get_db)):
    """Endpoint de vérification utilisé par les plateformes d'hébergement."""
    db.execute(text("SELECT 1"))
    return {"status": "ok", "app": settings.APP_NAME}


@app.get("/", response_class=HTMLResponse)
def home(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    db.execute(text("SELECT 1"))
    db_label = "SQLite (Local)" if settings.DATABASE_URL.startswith("sqlite") else "PostgreSQL (Serveur)"

    allowed_ids = get_effective_team_ids(request, current_user)
    can_write_any = current_user.is_admin or (current_user.is_captain and current_user.managed_team_id is not None)

    player_counts = get_player_counts(db, allowed_team_ids=allowed_ids)
    teams = list_teams(db, allowed_team_ids=allowed_ids)
    match_summary = get_global_match_summary(db, allowed_team_ids=allowed_ids)
    recent_matches = list_matches(db, allowed_team_ids=allowed_ids)[:5]
    leaderboard = get_player_leaderboard(db, limit=5, allowed_team_ids=allowed_ids)
    cash_summary = get_cash_summary(db, allowed_team_ids=allowed_ids)
    teams_cash = get_teams_cash_summary(db, allowed_team_ids=allowed_ids)
    recent_transactions = list_transactions(db, allowed_team_ids=allowed_ids)[:5]

    # --- new : Chargement des 4 prochains matchs pour le tableau de bord ---
    raw_upcoming = list_upcoming_matches(db, allowed_team_ids=allowed_ids)[:2]
    upcoming_matches_cards = []
    for um in raw_upcoming:
        my_status = None
        if current_user.player_id:
            for av in um.availabilities:
                if av.player_id == current_user.player_id:
                    my_status = av.status
                    break
        upcoming_matches_cards.append(
            {
                "match": um,
                "counts": get_upcoming_counts_summary(um),
                "my_status": my_status,
            }
        )
    # -------------------------------------------------------------------------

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
            "can_write_any": can_write_any,
            "player_counts": player_counts,
            "teams_count": len(teams),
            "match_summary": match_summary,
            "recent_matches": recent_matches,
            "upcoming_matches": upcoming_matches_cards,  # <-- new
            "leaderboard": leaderboard,
            "cash_summary": cash_summary,
            "teams_cash": teams_cash,
            "recent_transactions": recent_transactions,
        },
    )
