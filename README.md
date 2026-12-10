# Hope in Steps web service

FastAPI service that serves the static Hope in Steps site and adds sign-in with:

- **Microsoft Entra ID (multi-tenant)**: work/school accounts from any organization, plus personal Microsoft accounts when `ENTRA_AUTHORITY_TENANT=common`.
- **Microsoft Entra External ID**: a customer tenant where you turn on social providers (Google, Facebook, Apple) and email sign-up.

## Run locally

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
copy .env.example .env   # then fill in values
.\.venv\Scripts\uvicorn app.main:app --reload
```

Open http://localhost:8000. Pages listed in `PROTECTED_PAGES` redirect to `/login` until the user signs in.

## Routes

| Route | Purpose |
|---|---|
| `/` | Sign-in page (main page). Signed-in users are redirected to `/index.html` |
| `/*.html`, `/assets/*` | Static site from `SITE_DIR`, including `home.html`, the policy pages (`privacy-policy`, `childrens-privacy`, `terms-of-use`, `cookie-policy`, `accessibility`), `contact`, `donate`, `how-it-works`, `programs`, `news`, `our-team` |
| `/login` | Choose a sign-in provider |
| `/login/entra`, `/login/external` | Start sign-in (`?next=/page.html` sets where to go afterwards) |
| `/auth/callback/{provider}` | OAuth redirect URI |
| `/logout` | Clear the session |
| `/api/me` | Signed-in user as JSON (name, email, provider, tenant) |

## Azure setup

### 1. Entra ID multi-tenant app
1. Entra admin center > App registrations > New registration.
2. Supported account types: "Accounts in any organizational directory and personal Microsoft accounts" (or "any organizational directory" only, then set `ENTRA_AUTHORITY_TENANT=organizations`).
3. Redirect URI (Web): `http://localhost:8000/auth/callback/entra` (add your production URL later).
4. Certificates & secrets > New client secret.
5. Put the Application (client) ID and secret in `ENTRA_CLIENT_ID` / `ENTRA_CLIENT_SECRET`.
6. Optional: to limit sign-in to partner organizations, list their tenant IDs in `ENTRA_ALLOWED_TENANTS`.

### 2. Entra External ID (customers and social login)
1. Create an external tenant (Entra admin center > Overview > Manage tenants > Create > External).
2. In that tenant, register an app with redirect URI `http://localhost:8000/auth/callback/external` and create a client secret.
3. External Identities > All identity providers: add Google and/or Facebook.
4. External Identities > User flows: create a sign-up/sign-in flow, enable those providers, and add your app under Applications.
5. Set `EXTERNAL_TENANT_NAME` (the `<name>` in `<name>.onmicrosoft.com`), `EXTERNAL_CLIENT_ID`, and `EXTERNAL_CLIENT_SECRET`.

A provider appears on `/login` only when its settings are filled in.

## Production notes
- Serve over HTTPS and set `COOKIE_SECURE=true` and `BASE_URL=https://your-domain`.
- Use a long random `SESSION_SECRET`, for example from `python -c "import secrets; print(secrets.token_urlsafe(48))"`, and keep it in a secret store rather than in the repo.
- The session is a signed cookie (Starlette `SessionMiddleware`). It holds only basic profile claims. Access tokens are not stored.

## Smoke test
`.\.venv\Scripts\python smoke_test.py` runs the service in-process with dummy credentials and prints status codes for the main routes.
