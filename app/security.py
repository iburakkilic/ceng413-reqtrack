"""Security headers sent with every response (DevSecOps, course slide 8).

The pages have no inline scripts, inline styles or event attributes, so the Content
Security Policy allows only files from this site: injected HTML cannot run a script or
load anything from elsewhere. The API documentation (/docs, /redoc) is the exception:
FastAPI builds it with an inline script and files from a CDN, so it gets no CSP, but
still gets the other headers.
"""

from collections.abc import Awaitable, Callable

from fastapi import Request, Response

DIRECTIVES = (
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self'",
    "img-src 'self' data:",  # data: for the empty favicon in base.html
    "font-src 'self'",
    "connect-src 'self'",  # live updates and the JSON API calls
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
)
CSP = "; ".join(DIRECTIVES)

HEADERS = {
    "X-Content-Type-Options": "nosniff",  # no guessing of file types
    "X-Frame-Options": "DENY",  # no framing by other sites (clickjacking)
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
}

DOCS = ("/docs", "/redoc")


async def add_security_headers(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    response = await call_next(request)
    for name, value in HEADERS.items():
        response.headers.setdefault(name, value)
    if not request.url.path.startswith(DOCS):
        response.headers.setdefault("Content-Security-Policy", CSP)
    return response
