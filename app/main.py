import html
import logging
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import auth
from .config import Settings, get_settings

log = logging.getLogger("hope_in_steps")
settings = get_settings()
HOME = "/index.html"  # where signed-in users land; "/" is the sign-in page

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
    items = "".join(
        f'<a class="splash-button{"" if i == 0 else " secondary"}" '
        f'href="/login/{p.key}?next={target}">{html.escape(p.label)}{ARROW_SVG}</a>'
        for i, p in enumerate(auth.providers(get_settings()).values())
    ) or '<p class="notice">No sign-in provider is configured.</p>'
    err = f'<p class="notice error" role="alert">{html.escape(error)}</p>' if error else ""
    return LOGIN_TEMPLATE.replace("{{ERROR}}", err).replace("{{PROVIDERS}}", items)


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def root(request: Request):
    """The sign-in page is the main page. Signed-in users go straight to the site."""
    if current_user(request):
        return RedirectResponse(HOME)
    return login_page()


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
