"""Switches between the light (default) and the dark theme and goes back to the page.

Like the language, the choice is a cookie in the browser, so the server keeps no state.
"""

from fastapi import APIRouter
from fastapi.responses import RedirectResponse

from app.ui.language import ONE_YEAR, safe_next

router = APIRouter(prefix="/ui/theme", include_in_schema=False)
THEMES = ("light", "dark")
DEFAULT = "light"
COOKIE = "theme"


def pick(value: str | None) -> str:
    return value if value in THEMES else DEFAULT


@router.get("/{name}")
def set_theme(name: str, next: str = "/ui") -> RedirectResponse:
    response = RedirectResponse(safe_next(next), status_code=303)
    response.set_cookie(
        COOKIE, pick(name), max_age=ONE_YEAR, samesite="lax", httponly=True
    )
    return response
