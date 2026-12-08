"""One-off script: list the Buffer organizations and channels visible to
whatever BUFFER_ACCESS_TOKEN is currently exported in this terminal session.

Why this exists
----------------
Switching the pipeline from the old personal Buffer account to the new
company one (info@finanzas) only requires two env vars in `.env`:
`BUFFER_ACCESS_TOKEN` and `BUFFER_ORG_ID` -- `core/buffer.py` already looks
up the right Instagram/TikTok channel dynamically by (org, service) on every
run (see `get_channel_id`), so there is no per-channel ID to hardcode
anywhere in the code. The only missing piece is finding the new account's
`BUFFER_ORG_ID` -- this script finds it for you, and lists every channel in
each organization so you can confirm Instagram and TikTok are both
connected under "info@finanzas" (and match against the channel ID in the
link you already have, e.g. 6a54effa80cc80cdcaab5639).

Usage
-----
1. Log into the NEW Buffer account (info@finanzas) in your browser.
2. Go to https://publish.buffer.com/settings/api and copy the API key.
   (You must be an organization owner to see this page. Paste the key
   directly into your own `.env` as BUFFER_ACCESS_TOKEN -- never share it
   in chat.)
3. Run:
     cd ~/COMMAND_CENTER
     export $(grep -v '^#' ~/COMMAND_CENTER/.env | xargs)
     python3 -m scripts.buffer_find_org
4. The script prints every organization your key can see, and every
   channel (Instagram, TikTok, etc.) inside each one. Find the org named
   "info@finanzas" (or whatever the account's org is actually called),
   confirm its Instagram and TikTok channels are listed, and copy that
   org's id into `.env` as BUFFER_ORG_ID.

No code changes needed after this -- once BUFFER_ACCESS_TOKEN and
BUFFER_ORG_ID point at the new account, every script/cron that posts via
Buffer (queue_jazmin_post.py, the Instagram/TikTok crons) automatically
posts through the new company channels instead of the old personal ones.
"""

from __future__ import annotations

import os
import sys

import httpx

BUFFER_GRAPHQL_URL = "https://api.buffer.com/graphql"


def _request(token: str, query: str, variables: dict | None = None) -> dict:
    resp = httpx.post(
        BUFFER_GRAPHQL_URL,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
        },
        json={"query": query, "variables": variables or {}},
        timeout=30,
    )
    if resp.status_code == 401:
        sys.exit(
            "Buffer rechazó el token (401 Unauthorized). Confirma que "
            "BUFFER_ACCESS_TOKEN en tu .env es el de la cuenta NUEVA "
            "(info@finanzas), generado en "
            "https://publish.buffer.com/settings/api, y que lo exportaste "
            "en esta terminal antes de correr el script."
        )
    if not resp.is_success:
        sys.exit(f"Buffer API error {resp.status_code}: {resp.text}")
    body = resp.json()
    if body.get("errors"):
        messages = ", ".join(e.get("message", "") for e in body["errors"])
        sys.exit(f"Buffer GraphQL error: {messages}")
    return body.get("data", {})


def main() -> None:
    token = os.environ.get("BUFFER_ACCESS_TOKEN", "")
    if not token:
        sys.exit(
            "Falta BUFFER_ACCESS_TOKEN en el entorno. Corre primero:\n"
            "  export $(grep -v '^#' ~/COMMAND_CENTER/.env | xargs)\n"
            "despues de haber puesto el token nuevo en tu .env."
        )

    print("Buscando organizaciones visibles para este token...\n")
    org_data = _request(
        token,
        """
        query GetOrganizations {
            account {
                organizations {
                    id
                    name
                }
            }
        }
        """,
    )
    orgs = (org_data.get("account") or {}).get("organizations") or []
    if not orgs:
        sys.exit(
            "El token no ve ninguna organizacion. Confirma que es el API "
            "key de la cuenta info@finanzas (publish.buffer.com/settings/api), "
            "no el de la cuenta personal vieja."
        )

    for org in orgs:
        org_id = org.get("id", "?")
        org_name = org.get("name", "(sin nombre)")
        print(f"Organizacion: {org_name!r}  ->  BUFFER_ORG_ID={org_id}")

        chan_data = _request(
            token,
            """
            query GetChannels($orgId: OrganizationId!) {
                channels(input: { organizationId: $orgId }) {
                    id
                    service
                    name
                }
            }
            """,
            {"orgId": org_id},
        )
        channels = chan_data.get("channels") or []
        if not channels:
            print("  (sin canales conectados)")
        for ch in channels:
            print(f"  - {ch.get('service', '?'):<10} {ch.get('name', '?'):<30} id={ch.get('id')}")
        print()

    print(
        "Busca arriba la organizacion 'info@finanzas' (o el nombre real de "
        "la cuenta empresa), confirma que tenga canales de instagram y "
        "tiktok, y copia su BUFFER_ORG_ID a tu .env. Si uno de los ids de "
        "canal listados coincide con 6a54effa80cc80cdcaab5639 (el link que "
        "ya tenias), esa es la organizacion correcta."
    )


if __name__ == "__main__":
    main()
