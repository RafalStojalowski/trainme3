import json

from fastapi import Request, Response, status

from app.config import settings
from app.core.security import csrf_token_matches

CSRF_HEADER = "X-CSRF-Token"

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

# Tu sesji jeszcze nie ma (albo w przeglądarce zostało ciasteczko po wygasłej), więc nie ma
# z czego wyprowadzić tokena - te żądania chroni samo sprawdzenie Origin.
CSRF_EXEMPT_PATHS = {"/api/auth/login", "/api/auth/register"}


def _reject(detail: str) -> Response:
    return Response(
        content=json.dumps({"detail": detail}),
        status_code=status.HTTP_403_FORBIDDEN,
        media_type="application/json",
    )


async def guard_requests(request: Request, call_next):
    """Odrzuca żądania spoza frontendu i żądania zmieniające stan bez tokena CSRF."""
    unsafe = request.method not in SAFE_METHODS

    # Przeglądarka dokleja Origin do każdego żądania cross-origin i do każdego zmieniającego stan.
    # Brak nagłówka przy GET to zwykła nawigacja lub <audio src>; przy POST/PUT/PATCH/DELETE - odrzucamy.
    origin = request.headers.get("origin")
    if origin is None:
        if unsafe:
            return _reject("Origin required")
    elif origin not in settings.allowed_origins:
        return _reject("Origin not allowed")

    if unsafe and request.url.path not in CSRF_EXEMPT_PATHS:
        session_token = request.cookies.get(settings.session_cookie_name)
        # Bez ciasteczka sesji nie ma uwierzytelnienia, które dałoby się podrobić - endpoint zwróci 401.
        if session_token and not csrf_token_matches(session_token, request.headers.get(CSRF_HEADER, "")):
            return _reject("Invalid CSRF token")

    return await call_next(request)
