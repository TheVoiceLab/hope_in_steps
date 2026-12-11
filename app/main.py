import html
import json
import logging
import re
import secrets
from pathlib import Path
from urllib.parse import parse_qs

import pymupdf
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import auth, supabase_auth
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


EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")
CODE_RE = re.compile(r"^\d{6,10}$")
MAX_CODE_TRIES = 5
MAX_FORM_BYTES = 2048
SIGNIN_COPY = "Helping every child take the next step. Sign in or sign up with your email: it's one step."


def render_login(copy: str, body: str, error: str = "", notice: str = "") -> HTMLResponse:
    msg = (f'<p class="notice error" role="alert">{html.escape(error)}</p>' if error
           else f'<p class="notice" role="status">{html.escape(notice)}</p>' if notice else "")
    page = (LOGIN_TEMPLATE.replace("{{COPY}}", html.escape(copy))
            .replace("{{ERROR}}", msg).replace("{{PROVIDERS}}", body))
    return HTMLResponse(page)


def csrf_token(request: Request) -> str:
    """Per-session token that every sign-in form posts back, so other sites can't submit them."""
    if "csrf" not in request.session:
        request.session["csrf"] = secrets.token_urlsafe(32)
    return request.session["csrf"]


async def read_form(request: Request) -> dict[str, str]:
    """Parse a small urlencoded form and check its CSRF token. Returns {} if it isn't valid."""
    raw = await request.body()
    if len(raw) > MAX_FORM_BYTES:
        return {}
    try:
        form = {k: v[0] for k, v in parse_qs(raw.decode("utf-8", "replace"), max_num_fields=10).items()}
    except ValueError:  # too many fields
        return {}
    expected = request.session.get("csrf", "")
    if not expected or not secrets.compare_digest(form.get("csrf", ""), expected):
        return {}
    return form


def email_form(request: Request, next: str, email: str = "") -> str:
    return f"""
      <form class="signin-form" method="post" action="/login/email" novalidate>
        <input type="hidden" name="csrf" value="{csrf_token(request)}">
        <input type="hidden" name="next" value="{html.escape(safe_next(next))}">
        <label for="email">Email address</label>
        <input id="email" name="email" type="email" inputmode="email" autocomplete="email"
               maxlength="254" required autofocus value="{html.escape(email)}">
        <button class="splash-button" type="submit">Email me a code{ARROW_SVG}</button>
        <p class="form-note">New and returning parents use this same step. There's no separate
          sign-up and no password: we email you a 6-digit code, and the first time you use it,
          your account is created.</p>
      </form>"""


def code_form(request: Request) -> str:
    token = csrf_token(request)
    return f"""
      <form class="signin-form" method="post" action="/login/code" novalidate>
        <input type="hidden" name="csrf" value="{token}">
        <label for="code">Sign-in code</label>
        <input id="code" name="code" type="text" inputmode="numeric" autocomplete="one-time-code"
               pattern="[0-9]*" minlength="6" maxlength="10" required autofocus class="code-input">
        <button class="splash-button" type="submit">Sign in{ARROW_SVG}</button>
      </form>
      <form class="signin-links" method="post" action="/login/resend">
        <input type="hidden" name="csrf" value="{token}">
        <button class="link-button" type="submit">Send a new code</button>
        <span aria-hidden="true">&middot;</span>
        <a href="/login?change=1">Use a different email</a>
      </form>"""


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = HOME, error: str | None = None, change: bool = False):
    s = get_settings()
    if supabase_auth.configured(s):
        pending = request.session.get("otp")
        if pending and not change:
            return RedirectResponse("/login/code")
        if change:
            request.session.pop("otp", None)
        return render_login(SIGNIN_COPY, email_form(request, next), error or "")
    target = html.escape(safe_next(next))
    items = "".join(
        f'<a class="splash-button{"" if i == 0 else " secondary"}" '
        f'href="/login/{p.key}?next={target}">{html.escape(p.label)}{ARROW_SVG}</a>'
        for i, p in enumerate(auth.providers(s).values())
    ) or (
        # Placeholder until sign-in is configured: go straight to the site. No session is
        # created, so pages in PROTECTED_PAGES still require a real sign-in.
        f'<a class="splash-button" href="{target}">Sign in{ARROW_SVG}</a>'
    )
    return render_login("Helping every child take the next step. Sign in to continue.", items, error or "")


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def root(request: Request):
    """The sign-in page is the main page. Signed-in users go straight to the site."""
    if current_user(request):
        return RedirectResponse(HOME)
    return login_page(request)


@app.post("/login/email", response_class=HTMLResponse)
async def login_email(request: Request):
    """Step 1: email the parent a one-time code."""
    s = get_settings()
    if not supabase_auth.configured(s):
        raise HTTPException(404)
    form = await read_form(request)
    if not form:
        return RedirectResponse("/login?error=Your+sign-in+page+expired.+Please+try+again.", status_code=303)
    email = form.get("email", "").strip().lower()
    next_url = safe_next(form.get("next"))
    if len(email) > 254 or not EMAIL_RE.match(email):
        return render_login(SIGNIN_COPY, email_form(request, next_url, email), "Enter a valid email address.")
    try:
        supabase_auth.send_code(s, email)
    except supabase_auth.AuthError as e:
        if e.status == 429:
            # Rate limited, usually because a code was just sent. Let them enter that code.
            request.session["otp"] = {"email": email, "next": next_url, "tries": 0}
            return login_code_page(request, error=e.message)
        return render_login(SIGNIN_COPY, email_form(request, next_url, email), e.message)
    request.session["otp"] = {"email": email, "next": next_url, "tries": 0}
    return RedirectResponse("/login/code", status_code=303)


@app.get("/login/code", response_class=HTMLResponse)
def login_code_page(request: Request, error: str = "", notice: str = ""):
    """Step 2: the page where the parent types the code."""
    pending = request.session.get("otp")
    if not pending:
        return RedirectResponse("/login")
    copy = (f"We emailed a code to {pending['email']}. Enter it below to sign in. If this is your first "
            "time, this also creates your account. The email can take a minute to arrive.")
    return render_login(copy, code_form(request), error, notice)


@app.post("/login/code", response_class=HTMLResponse)
async def login_code(request: Request):
    """Step 2: check the code with Supabase and start the session."""
    s = get_settings()
    pending = request.session.get("otp")
    if not pending or not supabase_auth.configured(s):
        return RedirectResponse("/login", status_code=303)
    form = await read_form(request)
    if not form:
        return RedirectResponse("/login?error=Your+sign-in+page+expired.+Please+try+again.", status_code=303)
    if pending["tries"] >= MAX_CODE_TRIES:
        return login_code_page(request, error="Too many tries. Send a new code and try again.")
    code = re.sub(r"\s+", "", form.get("code", ""))
    if not CODE_RE.match(code):
        return login_code_page(request, error="Enter the code from the email. It's made of numbers only.")
    pending["tries"] += 1
    request.session["otp"] = pending
    try:
        user = supabase_auth.verify_code(s, pending["email"], code)
    except supabase_auth.AuthError as e:
        return login_code_page(request, error=e.message)
    request.session.clear()  # new session on login
    request.session["user"] = {
        "provider": "supabase",
        "id": user["id"],
        "email": user.get("email") or pending["email"],
        "name": (user.get("user_metadata") or {}).get("full_name"),
    }
    return RedirectResponse(pending["next"], status_code=303)


@app.post("/login/resend", response_class=HTMLResponse)
async def login_resend(request: Request):
    """Send a fresh code to the email the parent already entered."""
    s = get_settings()
    pending = request.session.get("otp")
    if not pending or not supabase_auth.configured(s):
        return RedirectResponse("/login", status_code=303)
    if not await read_form(request):
        return RedirectResponse("/login?error=Your+sign-in+page+expired.+Please+try+again.", status_code=303)
    try:
        supabase_auth.send_code(s, pending["email"])
    except supabase_auth.AuthError as e:
        return login_code_page(request, error=e.message)
    pending["tries"] = 0
    request.session["otp"] = pending
    return login_code_page(request, notice="We sent a new code. Use the newest email.")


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
