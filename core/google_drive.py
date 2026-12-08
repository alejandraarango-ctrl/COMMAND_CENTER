"""[SIN USO desde el 7 sep 2026 -- ver docs/RUNBOOK.md] Este modulo dejo de usarse cuando scripts/queue_daily_quote.py paso a recibir la imagen como archivo local en vez de leerla de Drive (el GOOGLE_DRIVE_REFRESH_TOKEN de abajo se rompia con invalid_grant/invalid_scope sin arreglo confiable a corto plazo). Se deja el codigo tal cual, sin tocar, por si algún día hace falta retomarlo -- no lo importa nada mas en el repo (confirmado con `grep -rl GoogleDrive`). El "mover a Ya publicadas" ahora lo hace el boton "Ya subido" del artefacto Centro De Control, con una conexion de Drive distinta (el conector de Claude) que si funciona.

Google Drive API adapter — minimal read/move access for the daily-quote pipeline.

Used by `scripts/queue_daily_quote.py` to find the newest quote image
Alejandra exports straight from Canva into the "Frases del Día - Jazmin"
Drive folder, download its bytes, and move it into a "Ya publicadas"
subfolder once queued so the next run doesn't pick it up again.

Authentication: same Google OAuth CLIENT as `platforms/youtube.py`
(YOUTUBE_CLIENT_ID/YOUTUBE_CLIENT_SECRET — a Google Cloud OAuth client
isn't API-specific, it can mint tokens for any scope it requests), but
with a SEPARATE refresh token minted with Drive scope — the existing
YOUTUBE_REFRESH_TOKEN was only ever authorized for YouTube scopes and
will NOT work here (Google tokens only carry the scopes granted at
consent time). See scripts/generate_drive_refresh_token.py to mint one.

Required env vars:
  YOUTUBE_CLIENT_ID          — same Google OAuth client as YouTube
  YOUTUBE_CLIENT_SECRET      — same Google OAuth client as YouTube
  GOOGLE_DRIVE_REFRESH_TOKEN — refresh token minted with drive scope
"""

from __future__ import annotations

import logging

import httpx

from core.auth import refresh_oauth_token
from core.exceptions import PlatformAPIError, PlatformAuthError

logger = logging.getLogger(__name__)

_TOKEN_URL = "https://oauth2.googleapis.com/token"
_API_BASE = "https://www.googleapis.com/drive/v3"
_REQUEST_TIMEOUT = 30.0

_IMAGE_MIME_TYPES = {"image/png", "image/jpeg", "image/webp", "image/gif", "image/bmp"}


class GoogleDrive:
    """Minimal Drive client: list images in a folder, download, move between folders."""

    def __init__(self) -> None:
        self._access_token: str | None = None

    def refresh_credentials(self) -> None:
        self._access_token = refresh_oauth_token(
            token_url=_TOKEN_URL,
            client_id_env="YOUTUBE_CLIENT_ID",
            client_secret_env="YOUTUBE_CLIENT_SECRET",
            refresh_token_env="GOOGLE_DRIVE_REFRESH_TOKEN",
        )

    def _auth_headers(self) -> dict[str, str]:
        if not self._access_token:
            raise PlatformAuthError(
                "GoogleDrive adapter has no access token — call refresh_credentials() first"
            )
        return {"Authorization": f"Bearer {self._access_token}"}

    def list_images_in_folder(self, folder_id: str) -> list[dict]:
        """Return image files directly inside folder_id, oldest-created first.

        Only direct children are matched (`'{folder_id}' in parents`), so
        anything already moved into the "Ya publicadas" subfolder is
        naturally excluded without any extra filtering — it no longer has
        this folder as a parent.
        """
        query = f"'{folder_id}' in parents and trashed = false"
        resp = httpx.get(
            f"{_API_BASE}/files",
            params={
                "q": query,
                "fields": "files(id,name,mimeType,createdTime,modifiedTime)",
                "orderBy": "createdTime",
                "pageSize": 100,
            },
            headers=self._auth_headers(),
            timeout=_REQUEST_TIMEOUT,
        )
        _raise_for_drive_error(resp)
        files = resp.json().get("files", [])
        return [f for f in files if f.get("mimeType") in _IMAGE_MIME_TYPES]

    def download_file(self, file_id: str) -> bytes:
        resp = httpx.get(
            f"{_API_BASE}/files/{file_id}",
            params={"alt": "media"},
            headers=self._auth_headers(),
            timeout=_REQUEST_TIMEOUT,
        )
        _raise_for_drive_error(resp)
        return resp.content

    def get_or_create_subfolder(self, parent_id: str, name: str) -> str:
        """Return the id of `name` folder inside parent_id, creating it if missing."""
        escaped_name = name.replace("'", "\\'")
        query = (
            f"'{parent_id}' in parents and trashed = false and "
            f"mimeType = 'application/vnd.google-apps.folder' and name = '{escaped_name}'"
        )
        resp = httpx.get(
            f"{_API_BASE}/files",
            params={"q": query, "fields": "files(id,name)"},
            headers=self._auth_headers(),
            timeout=_REQUEST_TIMEOUT,
        )
        _raise_for_drive_error(resp)
        existing = resp.json().get("files", [])
        if existing:
            return existing[0]["id"]

        create_resp = httpx.post(
            f"{_API_BASE}/files",
            json={
                "name": name,
                "mimeType": "application/vnd.google-apps.folder",
                "parents": [parent_id],
            },
            headers=self._auth_headers(),
            timeout=_REQUEST_TIMEOUT,
        )
        _raise_for_drive_error(create_resp)
        return create_resp.json()["id"]

    def move_file(self, file_id: str, *, from_folder: str, to_folder: str) -> None:
        resp = httpx.patch(
            f"{_API_BASE}/files/{file_id}",
            params={"addParents": to_folder, "removeParents": from_folder},
            headers=self._auth_headers(),
            timeout=_REQUEST_TIMEOUT,
        )
        _raise_for_drive_error(resp)


def _raise_for_drive_error(response: httpx.Response) -> None:
    if response.is_success:
        return
    status = response.status_code
    try:
        body = response.json()
    except Exception:  # pragma: no cover — only hit on non-JSON errors
        body = {"raw": response.text}
    logger.error("Google Drive API %s error: %s", status, body)
    if status == 401:
        raise PlatformAuthError(f"Google Drive API 401: {body}")
    raise PlatformAPIError(f"Google Drive API {status}: {body}", status_code=status)
