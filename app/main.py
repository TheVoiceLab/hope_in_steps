import html
import json
import logging
import re
from pathlib import Path

import pymupdf
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import auth, google_auth
from .config import Settings, get_settings

log = logging.getLogger("hope_in_steps")
settings = get_settings()
HOME = "/dashboard.html"  # where signed-in users land; "/" is the sign-in page

if not (settings.site_dir / "index.html").is_file():
    raise RuntimeError(f"SITE_DIR does not contain index.html: {settings.site_dir}")

app = FastAPI(title="Hope in Steps", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.session_secret,
    https_only=settings.cookie_secure,
    same_site="lax",
    max_age=8 * 3600,
)


@app.middleware("http")
async def revalidate_site_files(request: Request, call_next):
    """Make browsers re-check pages, scripts, styles and data on every load, so edits show up right away."""
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.endswith((".html", ".js", ".css", ".json")):
        response.headers["Cache-Control"] = "no-cache"
    return response


def safe_next(value: str | None) -> str:
    """Allow only local paths, to prevent open redirects."""
    if value and value.startswith("/") and not value.startswith(("//", "/\\")):
        return value
    return HOME


def current_user(request: Request) -> dict | None:
    return request.session.get("user")


def require_user(request: Request) -> dict:
    user = current_user(request)
    if not user:
        raise HTTPException(
            status_code=307, headers={"Location": f"/login?next={request.url.path}"}
        )
    return user


LOGIN_TEMPLATE = (Path(__file__).parent / "templates" / "login.html").read_text(encoding="utf-8")
ARROW_SVG = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>'


@app.get("/login", response_class=HTMLResponse)
def login_page(next: str = HOME, error: str | None = None):
    target = html.escape(safe_next(next))
    google = (f'<a class="splash-button" href="/login/google?next={target}">Sign in with Google{ARROW_SVG}</a>'
              if google_auth.configured(get_settings()) else "")
    items = google + "".join(
        f'<a class="splash-button{"" if i == 0 else " secondary"}" '
        f'href="/login/{p.key}?next={target}">{html.escape(p.label)}{ARROW_SVG}</a>'
        for i, p in enumerate(auth.providers(get_settings()).values())
    ) or (
        # Placeholder until sign-in is configured: go straight to the site. No session is
        # created, so pages in PROTECTED_PAGES still require a real sign-in.
        f'<a class="splash-button" href="{target}">Sign in{ARROW_SVG}</a>'
    )
    err = f'<p class="notice error" role="alert">{html.escape(error)}</p>' if error else ""
    return LOGIN_TEMPLATE.replace("{{ERROR}}", err).replace("{{PROVIDERS}}", items)


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def root(request: Request):
    """The sign-in page is the main page. Signed-in users go straight to the site."""
    if current_user(request):
        return RedirectResponse(HOME)
    return login_page()


@app.get("/login/google")
def login_google(request: Request, next: str = HOME):
    s = get_settings()
    if not google_auth.configured(s):
        raise HTTPException(404, "Google sign-in is not set up")
    url, flow = google_auth.start(s)
    request.session["google_flow"] = {**flow, "next": safe_next(next)}
    return RedirectResponse(url)


@app.get(google_auth.CALLBACK_PATH)
def google_callback(request: Request):
    s = get_settings()
    flow = request.session.pop("google_flow", None)
    if not flow or not google_auth.configured(s):
        return RedirectResponse("/login?error=Sign-in+session+expired.+Please+try+again.")
    if request.query_params.get("error") == "access_denied":
        return RedirectResponse("/login?error=Google+sign-in+was+cancelled.")
    try:
        claims = google_auth.finish(s, flow, dict(request.query_params))
    except google_auth.GoogleAuthError as e:
        log.warning("Google sign-in failed: %s", e)
        return RedirectResponse("/login?error=Google+sign-in+failed.+Please+try+again.")
    request.session.clear()  # new session on login
    request.session["user"] = {
        "provider": "google",
        "id": claims["sub"],
        "email": claims.get("email") if claims.get("email_verified") else None,
        "name": claims.get("name"),
    }
    return RedirectResponse(flow["next"])


@app.get("/login/{provider}")
def login(request: Request, provider: str, next: str = HOME):
    s = get_settings()
    if provider not in auth.providers(s):
        raise HTTPException(404, "Unknown provider")
    flow = auth.start_flow(s, provider)
    request.session["flow"] = {"provider": provider, "data": flow, "next": safe_next(next)}
    return RedirectResponse(flow["auth_uri"])


@app.get("/auth/callback/{provider}")
def callback(request: Request, provider: str):
    s = get_settings()
    saved = request.session.pop("flow", None)
    if not saved or saved["provider"] != provider:
        return RedirectResponse("/login?error=Sign-in+session+expired.+Try+again.")
    try:
        result = auth.finish_flow(provider, saved["data"], dict(request.query_params))
    except ValueError:  # state mismatch, possible CSRF
        log.warning("State mismatch on %s callback", provider)
        return RedirectResponse("/login?error=Sign-in+failed.+Try+again.")
    if "error" in result:
        log.warning("Sign-in error: %s", result.get("error"))
        return RedirectResponse("/login?error=Sign-in+failed.")

    claims = result.get("id_token_claims", {})
    tid = str(claims.get("tid", "")).lower()
    if provider == "entra" and s.allowed_tenants and tid not in s.allowed_tenants:
        log.warning("Rejected sign-in from tenant %s", tid)
        return RedirectResponse("/login?error=Your+organization+is+not+allowed.")

    request.session.clear()  # new session on login
    request.session["user"] = {
        "provider": provider,
        "id": claims.get("oid") or claims.get("sub"),
        "tenant": tid,
        "name": claims.get("name"),
        "email": claims.get("email") or claims.get("preferred_username"),
    }
    return RedirectResponse(saved["next"])


@app.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/")


@app.get("/api/me")
def me(user: dict = Depends(require_user)):
    return JSONResponse(user)


MAX_PAGES_PER_REQUEST = 80
_book_files: dict = {"mtime": None, "files": {}}


def _book_file(book_id: str) -> Path:
    """Map a book id to its PDF using the "file" fields in skills.json. Only listed books can be read."""
    data_path = settings.site_dir / "data" / "skills.json"
    mtime = data_path.stat().st_mtime
    if _book_files["mtime"] != mtime:
        data = json.loads(data_path.read_text(encoding="utf-8"))
        targets = data.get("library", []) + [t for s in data.get("skills", []) for t in s.get("targets", [])]
        _book_files["files"] = {t["id"]: t["file"] for t in targets if t.get("file")}
        _book_files["mtime"] = mtime
    rel = _book_files["files"].get(book_id)
    if not rel or not settings.books_dir:
        raise HTTPException(404, "Book pages are not available")
    root = settings.books_dir.resolve()
    path = (root / rel).resolve()
    if root not in path.parents or not path.is_file():
        raise HTTPException(404, "Book pages are not available")
    return path


@app.get("/api/books/{book_id}/pages")
def book_pages(
    book_id: str,
    start: int = Query(ge=1),
    end: int = Query(ge=1),
    download: bool = False,
    name: str = Query("", max_length=120),
):
    """Return pages start..end (1-based, inclusive) of a book as a small PDF.
    With download=true the browser saves it as a file, named from `name` when given."""
    if end < start or end - start + 1 > MAX_PAGES_PER_REQUEST:
        raise HTTPException(400, "Invalid page range")
    src = pymupdf.open(_book_file(book_id))
    try:
        if end > src.page_count:
            raise HTTPException(400, "Invalid page range")
        out = pymupdf.open()
        out.insert_pdf(src, from_page=start - 1, to_page=end - 1)
        body = out.tobytes(garbage=3, deflate=True)
        out.close()
    finally:
        src.close()
    # Only letters, digits, spaces, dots, dashes and underscores reach the header.
    label = re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 ._-]+", " ", name)).strip(" .")[:100]
    filename = f"{label or book_id} (pages {start}-{end}).pdf"
    disposition = "attachment" if download else "inline"
    return Response(body, media_type="application/pdf", headers={
        "Content-Disposition": f'{disposition}; filename="{filename}"',
        "Cache-Control": "private, max-age=3600",
    })


@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"status": "ok"}


def _register_protected(name: str) -> None:
    target = (settings.site_dir / name).resolve()
    if settings.site_dir.resolve() not in target.parents or not target.is_file():
        raise RuntimeError(f"Protected page not found in SITE_DIR: {name}")

    def page(_: dict = Depends(require_user)):
        return FileResponse(target)

    app.add_api_route(f"/{name}", page, methods=["GET"], include_in_schema=False)


for _name in settings.protected_list:
    _register_protected(_name)

# Must be last: serves the remaining pages and everything under assets/.
app.mount("/", StaticFiles(directory=settings.site_dir, html=True), name="site")
