from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse

from app.dependencies import PermissionDeniedException, get_current_user, validate_csrf
from app.models.user import User

router = APIRouter(prefix="/context", tags=["context"])


@router.post("/team")
def switch_active_team(
    request: Request,
    team_id: str = Form(...),
    next_url: str = Form("/"),
    current_user: User = Depends(get_current_user),
    _: None = Depends(validate_csrf),
):
    if team_id == "all":
        request.session["active_team_id"] = "all"
    else:
        try:
            parsed_id = int(team_id)
        except ValueError as exc:
            raise PermissionDeniedException("Équipe sélectionnée invalide.") from exc

        if not current_user.can_read_team(parsed_id):
            raise PermissionDeniedException("Vous n'avez pas accès à cette équipe.")

        request.session["active_team_id"] = parsed_id

    safe_redirect = next_url if (next_url.startswith("/") and not next_url.startswith("//")) else "/"
    return RedirectResponse(url=safe_redirect, status_code=303)
