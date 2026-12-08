"""One-time script to mint a Google Drive refresh token for the daily-quote script.

Mirrors scripts/generate_youtube_refresh_token.py exactly (same OAuth
client, same InstalledAppFlow + local-server pattern, same redirect port
-- 8765 is already in this OAuth client's Authorized redirect URIs, so
reusing it here means there's nothing to add in Google Cloud Console).
The existing YOUTUBE_REFRESH_TOKEN does NOT work for Drive -- it was
minted with YouTube-only scopes, and Google refresh tokens only ever
carry the scopes granted at consent time.

How to run:
  1. Export the client ID/secret (same ones already in .env):
        export YOUTUBE_CLIENT_ID=...
        export YOUTUBE_CLIENT_SECRET=...
  2. Run this script:
        python3 -m scripts.generate_drive_refresh_token
  3. Your browser opens. Sign in with alejandraarango@finanzasparamislatinos.com
     (the account that owns the "Frases del Dia - Jazmin" Drive folder) and
     consent to the Drive scope.
  4. Paste the printed refresh token into .env as GOOGLE_DRIVE_REFRESH_TOKEN.

This script is local-only and never runs on Render.
"""

from __future__ import annotations

import errno
import os
import sys

try:
    from google_auth_oauthlib.flow import InstalledAppFlow
except ImportError:
    print(
        "Missing dependency. Install the dev deps:\n"
        "    pip3 install google-auth-oauthlib google-auth",
        file=sys.stderr,
    )
    sys.exit(1)


# Full Drive scope (not drive.file) because Alejandra creates/owns the
# quote images herself in the Drive UI / via Canva's "Save to Drive" --
# they aren't created through this app, so the narrower drive.file scope
# (which only sees files the app itself created or the user explicitly
# picked via a file picker) wouldn't be able to see them.
SCOPES = ["https://www.googleapis.com/auth/drive"]

# Same port as generate_youtube_refresh_token.py -- already whitelisted on
# this OAuth client's Authorized redirect URIs, so no Cloud Console change
# is needed to run this script.
REDIRECT_PORT = 8765


def main() -> int:
    print(
        f"Usando el mismo cliente OAuth de YouTube -- el puerto "
        f"{REDIRECT_PORT} ya esta autorizado, no hace falta tocar Google "
        f"Cloud Console.",
    )
    print()

    client_id = os.environ.get("YOUTUBE_CLIENT_ID")
    client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET")
    if not client_id or not client_secret:
        print(
            "Set YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET before running "
            "this script (export $(grep -v '^#' ~/COMMAND_CENTER/.env | xargs)).",
            file=sys.stderr,
        )
        return 1

    # Inline client config — no JSON file on disk, no accidental git leak.
    client_config = {
        "installed": {
            "client_id": client_id,
            "client_secret": client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [f"http://localhost:{REDIRECT_PORT}/"],
        }
    }

    flow = InstalledAppFlow.from_client_config(client_config, SCOPES)
    # access_type=offline + prompt=consent guarantees Google returns a
    # refresh token instead of an access-token-only response.
    try:
        credentials = flow.run_local_server(
            port=REDIRECT_PORT,
            access_type="offline",
            prompt="consent",
        )
    except OSError as e:
        if e.errno == errno.EADDRINUSE:
            print(
                f"\nPort {REDIRECT_PORT} is already in use. Kill whatever's "
                f"bound to it and re-run.\n"
                f"   Check: lsof -i :{REDIRECT_PORT}\n"
                f"   Kill:  kill $(lsof -t -i :{REDIRECT_PORT})",
                file=sys.stderr,
            )
            return 1
        raise

    print()
    print("=" * 60)
    print("SUCCESS — refresh token minted")
    print("=" * 60)
    print()
    print("Paste this into .env as GOOGLE_DRIVE_REFRESH_TOKEN:")
    print()
    print(credentials.refresh_token)
    print()
    print("(Access tokens expire ~1 hour; the refresh token lives indefinitely")
    print(" until revoked. Treat it like a password.)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
