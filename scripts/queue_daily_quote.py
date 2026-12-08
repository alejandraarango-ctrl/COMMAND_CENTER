"""One-off / daily script: post today's Jazmin-style quote graphic.

Takes a LOCAL image file (you download it yourself from the "Frases del
Dia - Jazmin" Drive folder -- https://drive.google.com/drive/folders/1FulfLFIy3jWP0gL6Piw5JOTEoTuAPLsM
-- to ~/Downloads/, same as every other piece of content in this
pipeline), asks Claude to read the quote in it and write a short
complementary caption with an emoji, and queues it to Buffer for
Instagram and TikTok. Desde dic 2026 queda ya PROGRAMADA a las 10 PM
(Bogota) del primer dia libre -- empieza en la fecha del nombre del archivo
(DD-MM-AAAA al inicio) o, si no tiene, hoy. Con --borrador queda como
borrador y hay que darle "Schedule Post" a mano en Buffer.

YouTube doesn't get automated here: the YouTube Data API has no endpoint
for Community posts (image-only posts), so this script instead prints the
caption text ready to paste, and you publish that one manually in Studio.

Changed 7 sep 2026: this used to pull the image straight from Drive via a
dedicated Google OAuth refresh token (GOOGLE_DRIVE_REFRESH_TOKEN), and
auto-move it to a "Ya publicadas" subfolder afterwards. That refresh token
kept dying (invalid_grant / invalid_scope -- see docs/RUNBOOK.md for the
full saga) with no reliable long-term fix short of a service account, so
this script now works exactly like queue_jazmin_post.py and
queue_youtube_video.py: you pass it a local file, no Google Drive API
calls happen here at all. Marking the quote as "done" in Drive (moving it
to "Ya publicadas") is handled separately by the Centro De Control
artifact's "Ya subido" button, which uses a different, already-working
Drive connection (Claude's own Google Drive connector, not this script's).

Usage:
  cd ~/COMMAND_CENTER
  export $(grep -v '^#' ~/COMMAND_CENTER/.env | xargs)
  python3 -m scripts.queue_daily_quote ~/Downloads/"Frase_01.png"
  python3 -m scripts.queue_daily_quote ~/Downloads/"Frase_01.png" --borrador

Untested territory: TikTok photo-mode posting via Buffer has never been
exercised by this pipeline before (only videos, so far -- see the note in
scripts/queue_jazmin_post.py). If Buffer rejects the TikTok post, this
script still leaves the Instagram one queued and just prints the TikTok
error -- report the exact message back so it can be fixed without losing
the Instagram post.
"""

from __future__ import annotations

import argparse
import base64
import mimetypes
import os
import sys
import uuid
from datetime import datetime, time, timezone

from core.database import insert_post, insert_schedule
from core.media import get_signed_url, upload_to_storage
from core.models import Post

_CAPTION_INSTRUCTION = (
    "Esta es una imagen de frase motivacional/educativa de Jazmin Bautista "
    "(finanzasparamislatinos), para inmigrantes latinos aprendiendo de "
    "finanzas e inversion. Lee el texto de la frase que aparece en la "
    "imagen y escribe SOLO una descripcion corta en espanol que la "
    "complemente (no la repitas literal -- agrega una reflexion breve o "
    "una idea relacionada), seguida de UN SOLO emoji que encaje con el "
    "tono. Maximo 2 lineas. Responde unicamente con la descripcion y el "
    "emoji, sin comillas ni explicaciones adicionales."
)

_MIME_FALLBACK = "image/png"


def _load_anthropic_client():
    try:
        import anthropic
    except ImportError:
        sys.exit("Falta el paquete 'anthropic'. Instalalo con:\n  pip3 install anthropic")
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        sys.exit("ANTHROPIC_API_KEY no esta configurada en tu .env.")
    return anthropic.Anthropic(api_key=api_key)


def generate_quote_caption(image_bytes: bytes, mime_type: str) -> str:
    """Ask Claude to read the quote in the image and write a short caption."""
    client = _load_anthropic_client()
    message = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=150,
        messages=[{
            "role": "user",
            "content": [
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": mime_type,
                        "data": base64.standard_b64encode(image_bytes).decode("utf-8"),
                    },
                },
                {"type": "text", "text": _CAPTION_INSTRUCTION},
            ],
        }],
    )
    return message.content[0].text.strip()


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("image_path", help="Path to the local quote image file")
    parser.add_argument(
        "--borrador",
        action="store_true",
        help="Deja la frase como borrador en Buffer en vez de programarla.",
    )
    args = parser.parse_args()

    if not os.path.isfile(args.image_path):
        sys.exit(f"File not found: {args.image_path}")

    image_name = os.path.basename(args.image_path)
    ext = os.path.splitext(image_name)[1].lower()
    mime_type = mimetypes.guess_type(image_name)[0] or _MIME_FALLBACK

    with open(args.image_path, "rb") as f:
        image_bytes = f.read()

    print(f"Usando: {image_name!r} ({mime_type})")

    print("Generando caption con Claude...")
    caption = generate_quote_caption(image_bytes, mime_type)
    print(f"\n--- Caption sugerido ---\n{caption}\n------------------------\n")

    storage_path = f"jazmin/frases/{uuid.uuid4().hex}{ext}"
    print(f"Subiendo a Supabase Storage -> media/{storage_path} ...")
    upload_to_storage(args.image_path, storage_path)

    # Posts sit as Buffer drafts until manually approved, which can take
    # days -- match queue_jazmin_post.py's 7-day signed URL TTL so the
    # link doesn't expire before Buffer ever fetches it.
    _SIGNED_URL_TTL_SECONDS = 7 * 24 * 3600
    media_url = get_signed_url(storage_path, expires_in=_SIGNED_URL_TTL_SECONDS)

    metadata = {
        "source": "daily_quote",
        "source_filename": image_name,
        "save_to_draft": bool(args.borrador),
    }

    # Horario fijo de las frases: 10 PM Bogota, primer dia libre desde la
    # fecha del nombre del archivo (o desde hoy). Misma logica de slots que
    # los reels, para que ninguna pieza pise el horario de otra.
    from scripts.queue_jazmin_post import (
        _BOGOTA_TZ,
        _taken_due_slots,
        parse_due_date,
        pick_due_slot,
    )

    start_day = parse_due_date(image_name) or datetime.now(_BOGOTA_TZ).date()
    due_at = pick_due_slot(start_day, _taken_due_slots(), slots=(time(22, 0),))
    due_local = due_at.astimezone(_BOGOTA_TZ)
    metadata["due_at"] = due_at.isoformat()
    print(
        f"Fecha final para Buffer: {due_local.strftime('%Y-%m-%d %I:%M %p')} Bogota "
        f"-- se enviara como {'borrador' if args.borrador else 'PROGRAMADA'}"
    )

    queued_any = False
    for platform in ("instagram", "tiktok"):
        try:
            post = Post(
                platform=platform,
                media_type="image",
                media_urls=[media_url],
                caption=caption,
                hashtags=[],
                metadata=metadata,
            )
            post_id = insert_post(post)
            insert_schedule(post_id, datetime.now(timezone.utc))
            print(f"Encolado para {platform}: post {post_id}")
            queued_any = True
        except Exception as exc:
            print(
                f"AVISO: fallo encolar para {platform}: {exc}\n"
                "  (si es TikTok: esta es la primera vez que este pipeline "
                "manda una imagen a TikTok via Buffer -- puede necesitar un "
                "ajuste. El resto sigue funcionando.)"
            )

    print(
        "\nPara YouTube Community (la API de YouTube no soporta esto, "
        "publica a mano):\n"
        f"  Imagen: {image_name}\n"
        f"  Texto:  {caption}\n"
    )

    if queued_any:
        print(
            "Listo. Cuando la marques como \"Ya subido\" en el artefacto de "
            "Centro De Control, se mueve sola a la subcarpeta \"Ya publicadas\" "
            "de Drive para que no se repita manana."
        )
    else:
        print(
            "No se encolo en ninguna plataforma -- revisa los avisos de "
            "arriba antes de marcarla como subida en el artefacto."
        )

    print("\nCorre los crons para publicar ahora (o espera a Render):")
    print("  python3 -m cron.jazmin_instagram_cron")
    print("  python3 -m cron.jazmin_tiktok_cron")


if __name__ == "__main__":
    main()
