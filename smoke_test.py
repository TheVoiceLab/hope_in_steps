import os

os.environ.update(
    SESSION_SECRET="test-secret-test-secret-test-secret",
    SITE_DIR=r"C:\Users\minru\OneDrive\Documents\his_website\html",
    PROTECTED_PAGES="profile.html",
    ENTRA_CLIENT_ID="11111111-1111-1111-1111-111111111111",
    ENTRA_CLIENT_SECRET="x",
)

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app, safe_next  # noqa: E402

c = TestClient(app, follow_redirects=False)
for p in ["/", "/assets/css/theme.min.css", "/team.html", "/healthz", "/profile.html",
          "/api/me", "/login", "/login/entra?next=/profile.html", "/login/external",
          "/auth/callback/entra?code=x&state=y"]:
    r = c.get(p)
    print(p, r.status_code, r.headers.get("location", "")[:120])
print("safe_next //evil.com ->", safe_next("//evil.com"), "| https://evil ->", safe_next("https://evil"))
