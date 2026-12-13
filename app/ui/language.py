"""Switches the interface language (English or Turkish) and goes back to the page.

The choice is stored in a cookie in the browser, so the server keeps no state.
"""

from fastapi import APIRouter
from fastapi.responses import RedirectResponse

from app import i18n

router = APIRouter(prefix="/ui/language", include_in_schema=False)
ONE_YEAR = 365 * 24 * 3600


def safe_next(value: str) -> str:
    """Only a path on this site: never another site (open redirect)."""
    if value.startswith("/") and not value.startswith(("//", "/\\")):
        return value
    return "/ui"


@router.get("/{code}")
def set_language(code: str, next: str = "/ui") -> RedirectResponse:
    response = RedirectResponse(safe_next(next), status_code=303)
    response.set_cookie(
        i18n.COOKIE, i18n.pick(code), max_age=ONE_YEAR, samesite="lax", httponly=True
    )
    return response
