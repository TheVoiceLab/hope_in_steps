"""Sign-in providers built on MSAL.

entra    Multi-tenant Entra ID (work/school accounts, optionally personal Microsoft accounts).
external Entra External ID customer tenant. Social identity providers (Google, Facebook,
         Apple, ...) are attached to the user flow in the External ID tenant, so this
         app only talks to the tenant's ciamlogin.com authority.
"""
from dataclasses import dataclass
from functools import lru_cache

import msal

from .config import Settings, get_settings


@dataclass(frozen=True)
class Provider:
    key: str
    label: str
    authority: str
    client_id: str
    client_secret: str


def providers(s: Settings) -> dict[str, Provider]:
    found: dict[str, Provider] = {}
    if s.entra_client_id and s.entra_client_secret:
        found["entra"] = Provider(
            "entra",
            "Sign in with Microsoft",
            f"https://login.microsoftonline.com/{s.entra_authority_tenant}",
            s.entra_client_id,
            s.entra_client_secret,
        )
    if s.external_tenant_name and s.external_client_id and s.external_client_secret:
        t = s.external_tenant_name
        found["external"] = Provider(
            "external",
            "Sign in with Google, Facebook or email",
            f"https://{t}.ciamlogin.com/{t}.onmicrosoft.com",
            s.external_client_id,
            s.external_client_secret,
        )
    return found


@lru_cache
def _client(key: str) -> msal.ConfidentialClientApplication:
    p = providers(get_settings())[key]
    return msal.ConfidentialClientApplication(
        p.client_id, client_credential=p.client_secret, authority=p.authority
    )


def redirect_uri(s: Settings, key: str) -> str:
    return f"{s.base_url.rstrip('/')}/auth/callback/{key}"


def start_flow(s: Settings, key: str) -> dict:
    return _client(key).initiate_auth_code_flow(
        scopes=[], redirect_uri=redirect_uri(s, key)
    )


def finish_flow(key: str, flow: dict, query: dict) -> dict:
    return _client(key).acquire_token_by_auth_code_flow(flow, query)
