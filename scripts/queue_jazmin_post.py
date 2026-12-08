"""One-off script: queue a local video/image for Jazmin's Instagram + TikTok +
Facebook crosspost.

Usage:
  python -m scripts.queue_jazmin_post /path/to/video.mp4 "Caption text here"
  python -m scripts.queue_jazmin_post /path/to/video.mp4
  python -m scripts.queue_jazmin_post /path/to/video.mp4 --tema "como ahorrar en dolares"
  python -m scripts.queue_jazmin_post /path/to/video.mp4 --platforms tiktok

What it does:
  1. Uploads the video/image to Supabase Storage (bucket: media).
  2. Gets a signed URL Buffer can fetch it from (valid 7 days -- see the
     comment above _SIGNED_URL_TTL_SECONDS for why).
  3. Inserts a posts row + a schedules row (scheduled_for=now) for each
     target platform -- by default "instagram" + "facebook" for images,
     "instagram" + "tiktok" + "facebook" for videos. Facebook posts to the
     "Inversiones para Latinos" Page
     (https://www.facebook.com/InversionesparaLatinos/), not a personal
     profile.
     Override the platform list with --platforms (comma-separated) to send
     to only some of them (see its --help text for why you'd do that).

Caption: pass it directly as the second argument, or omit it entirely --
Claude will look at the actual video/image (extracting a few frames via
ffmpeg for video) and write a caption suggestion in Spanish, which you can
accept, regenerate, or edit before continuing. Pass --tema "de que trata el
video" to give Claude extra context alongside what it sees.

This is a manual stand-in for what an automated content pipeline would do
(see cron/tiktok_pipeline.py for how Alex's automated version works).
Jazmin's content is manually produced/edited, so there's no automatic
trigger yet -- run this by hand each time a video is ready to post.

After running this, either run the crons manually to publish right away:
  python3 -m cron.jazmin_instagram_cron
  python3 -m cron.jazmin_tiktok_cron
  python3 -m cron.jazmin_facebook_cron
or wait for Render to run them on their schedule (once registered).
"""

from __future__ import annotations

import argparse
import base64
import os
import random
import re
import subprocess
import sys
import tempfile
import uuid
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from core.database import insert_post, insert_schedule, store_local_transcript
from core.media import get_signed_url, upload_to_storage
from core.models import Post
from platforms.youtube import YouTube

# Matches DD-MM-YYYY at the very start of the filename, e.g.
# "10-07-2026_reel-jazmin.mp4" -- the naming convention Jazmin uses to mark
# the intended publish date. Requires day-month-year in that order (not
# month-day) to match how she names files.
_DATE_PREFIX_RE = re.compile(r"^(\d{2})[-_](\d{2})[-_](\d{4})")

# Horarios fijos de publicacion (hora Bogota). Deben coincidir con los
# "Posting Slots" de cada canal en Buffer (8:00 AM, 2:00 PM, 10:00 PM).
# Con fecha en el nombre del archivo, el post toma el primer slot libre de
# ese dia (hasta 3 por dia); si el dia se llena o el slot ya paso, pasa al
# siguiente slot libre.
_BOGOTA_TZ = ZoneInfo("America/Bogota")
_POST_SLOTS_BOGOTA = (time(8, 0), time(14, 0), time(22, 0))
_SLOT_MIN_LEAD = timedelta(minutes=10)  # Buffer exige dueAt futuro
_SLOT_SEARCH_DAYS = 14


def parse_due_date(filename: str):
    """Extract a DD-MM-YYYY date from the start of a filename.

    Returns a datetime.date, or None if the filename doesn't start with a
    recognizable date.
    """
    match = _DATE_PREFIX_RE.match(os.path.basename(filename))
    if not match:
        return None
    day, month, year = (int(g) for g in match.groups())
    try:
        return datetime(year, month, day).date()
    except ValueError:
        # Matched the pattern but not a real calendar date (e.g. 31-02-2026)
        return None


def _taken_due_slots() -> set:
    """UTC datetimes ya usados por posts de las colas manuales (reels y frases, vista de Instagram)."""
    from core.database import get_client

    taken = set()
    try:
        rows = (
            get_client()
            .table("posts")
            .select("metadata,status")
            .eq("platform", "instagram")
            .filter("metadata->>source", "in", "(jazmin_manual_queue,daily_quote)")
            .execute()
            .data
        )
    except Exception as exc:  # no bloquear la cola por esto
        print(f"(No se pudieron leer slots ocupados: {exc}; se asume libre)")
        return taken
    for row in rows:
        if row.get("status") == "failed":
            continue
        raw = (row.get("metadata") or {}).get("due_at")
        if not raw:
            continue
        try:
            taken.add(datetime.fromisoformat(raw).astimezone(timezone.utc))
        except ValueError:
            continue
    return taken


def pick_due_slot(day, taken: set, slots=None) -> datetime:
    """Primer slot libre (por defecto 8AM/2PM/10PM Bogota) desde `day`, en UTC."""
    now = datetime.now(timezone.utc)
    for offset in range(_SLOT_SEARCH_DAYS):
        d = day + timedelta(days=offset)
        for t in (slots or _POST_SLOTS_BOGOTA):
            cand = datetime.combine(d, t, tzinfo=_BOGOTA_TZ).astimezone(timezone.utc)
            if cand > now + _SLOT_MIN_LEAD and cand not in taken:
                return cand
    # Sin slot libre en 14 dias: caer a ahora+5min (comportamiento anterior)
    return now + timedelta(minutes=5)

# Images post to Instagram + Facebook -- our TikTok adapter
# (platforms/tiktok.py) only exercises Buffer's video path; TikTok photo-mode
# posting via Buffer hasn't been tested, so we don't queue images there yet.
# Use `--platforms` to override this default on a per-run basis.
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".webm"}

_IMAGE_MIME_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
}


def _get_video_duration(video_path: str) -> float:
    """Duracion del video en segundos, via ffprobe."""
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", video_path,
        ],
        capture_output=True, text=True, check=True,
    )
    return float(result.stdout.strip())


def extract_video_frames(video_path: str, count: int = 5) -> list[bytes]:
    """Extrae `count` fotogramas distribuidos a lo largo del video con ffmpeg."""
    try:
        duration = _get_video_duration(video_path)
    except FileNotFoundError:
        sys.exit(
            "No se encontro ffmpeg/ffprobe. Instalalo con:\n"
            "  brew install ffmpeg"
        )
    except (subprocess.CalledProcessError, ValueError):
        sys.exit(f"No se pudo leer la duracion del video: {video_path}")

    frames: list[bytes] = []
    with tempfile.TemporaryDirectory() as tmpdir:
        for i in range(count):
            timestamp = duration * (i + 0.5) / count
            frame_path = os.path.join(tmpdir, f"frame_{i}.jpg")
            subprocess.run(
                [
                    "ffmpeg", "-y", "-ss", f"{timestamp:.2f}", "-i", video_path,
                    "-frames:v", "1", "-q:v", "3", frame_path,
                ],
                capture_output=True, check=True,
            )
            with open(frame_path, "rb") as f:
                frames.append(f.read())
    return frames


def _load_anthropic_client():
    try:
        import anthropic
    except ImportError:
        sys.exit(
            "Falta el paquete 'anthropic'. Instalalo con:\n"
            "  pip3 install anthropic"
        )
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        sys.exit(
            "ANTHROPIC_API_KEY no esta configurada en tu .env. Agregala o "
            "pasa un caption manual como segundo argumento."
        )
    return anthropic.Anthropic(api_key=api_key)


# --- CTA de los captions de Reels/videos (Instagram + TikTok) -----------------
# Ya NO se menciona la comunidad. El unico CTA del caption es UNO de dos tipos:
#   - "comentar": pedir comentar UNA palabra clave (la de abajo), con el
#     objetivo de que la persona llene el formulario y aplique para trabajar
#     juntos (1:1) en sus metas / portafolio, o para aprender a invertir.
#   - "seguir/compartir": de vez en cuando (~1 de cada 4 captions) se pide
#     seguir o compartir en lugar de comentar -- ese caption NO lleva palabra
#     clave.
# El tipo y la palabra se escogen aqui en Python (no se le deja al modelo)
# para garantizar que roten de verdad entre corridas.
_CTA_KEYWORDS = ("INVERTIR", "PORTAFOLIO", "META", "APRENDER", "INFO", "LLAMADA")
_ENGAGEMENT_CTA_CHANCE = 0.25  # probabilidad de CTA seguir/compartir

# Voz: el cuerpo del caption es educativo e impersonal; Jazmin solo habla en
# primera persona en el CTA ("conmigo", "trabajemos juntos").
_CAPTION_VOICE_INSTRUCTION = (
    "VOZ: el gancho y las lineas de valor son educativos y en tono general o "
    "impersonal (por ejemplo \"Tu 401k tiene un match que casi nadie "
    "aprovecha\"), dirigidos a quien lee. NUNCA hables de Jazmin en tercera "
    "persona ni escribas cosas como \"Jazmin te muestra...\", \"Jazmin "
    "explica...\" o \"Jaz te cuenta...\". Tampoco narres lo que pasa en el "
    "video (\"En este video...\"). Solo la linea del CTA va en primera "
    "persona, con la voz de Jazmin (\"conmigo\", \"te ayudo\", "
    "\"trabajemos juntos\")."
)


# Linea fija para Reels/videos: avisa que el video completo esta en YouTube.
# Se agrega aqui en Python (no la decide el modelo) para que salga SIEMPRE y
# con el mismo texto en Instagram, TikTok y Facebook. Va justo antes de la
# linea del CTA. Cambia el texto aqui si el nombre del canal cambia.
_YOUTUBE_LINE = "\U0001F3A5 Video completo en mi canal de YouTube: Jazmin Bautista"


_YOUTUBE_LINE_CHANCE = 0.2  # ~1 de cada 5 videos


def add_youtube_line(caption: str) -> str:
    """Inserta _YOUTUBE_LINE antes de la ultima linea (el CTA), si no esta ya."""
    if random.random() >= _YOUTUBE_LINE_CHANCE:
        return caption
    caption = (caption or "").strip()
    if not caption or "youtube" in caption.lower():
        return caption
    lines = caption.splitlines()
    idx = max(i for i, ln in enumerate(lines) if ln.strip()) if any(ln.strip() for ln in lines) else 0
    if idx == 0:
        # un solo bloque de texto: la linea va al final
        return caption + "\n\n" + _YOUTUBE_LINE
    head = "\n".join(lines[:idx]).rstrip()
    return head + "\n\n" + _YOUTUBE_LINE + "\n\n" + lines[idx].strip()


def _pick_cta_plan() -> str:
    """Escoge al azar el CTA de este caption y devuelve sus instrucciones."""
    if random.random() < _ENGAGEMENT_CTA_CHANCE:
        action = random.choice(("seguirme", "compartir"))
        if action == "seguirme":
            ejemplo = "Sigueme para mas contenido como este sobre como hacer crecer tu dinero"
        else:
            ejemplo = "Comparte esto con alguien que necesita escucharlo"
        return (
            "CTA de ESTE caption: pide a la persona que " + action + " (NO "
            "pidas comentar ninguna palabra clave, NO menciones formulario, "
            "NO menciones llamada ni comunidad). Una sola linea, corta, en "
            "primera persona de Jazmin cuando aplique (por ejemplo: \""
            + ejemplo + "\")."
        )
    keyword = random.choice(_CTA_KEYWORDS)
    return (
        "CTA de ESTE caption: pide comentar la palabra '" + keyword + "' "
        "(en mayusculas y entre comillas simples; usa SOLO esa palabra, no "
        "otra y no mas de una). El objetivo de comentar es llenar el "
        "formulario y aplicar para trabajar juntos con Jazmin en las metas de "
        "quien comenta, o para aprender a invertir con ella. Redacta la "
        "linea en primera persona de Jazmin y adaptala a la palabra y al "
        "tema del contenido, por ejemplo: \"Comenta 'META' y llena el "
        "formulario para aplicar a trabajar conmigo en tus metas\", "
        "\"Escribe 'APRENDER' y te paso el formulario para que aprendamos "
        "juntos a invertir paso a paso\", \"Comenta 'LLAMADA' y llena el "
        "formulario para que trabajemos juntos 1:1\". Si el reel es de una "
        "llamada/entrevista 1:1 donde se revisa el portafolio de un cliente "
        "(o el contexto menciona el nombre de un cliente como Miriam, Luz, "
        "Moises o Silviano), cambia la palabra a 'PORTAFOLIO' o 'META' y "
        "habla de trabajar 1:1 en su portafolio / metas. NUNCA menciones la "
        "comunidad, ni digas que algo es gratis. No inventes links ni URLs."
    )


def _caption_instructions() -> str:
    """Instrucciones completas del caption de un Reel/video (con CTA al azar)."""
    return (
        "Tono: cercano, directo, que enganche rapido -- corto e interesante, "
        "nunca una transcripcion ni un resumen literal de lo que se ve o se "
        "dice al inicio del video (ver instruccion del gancho arriba). Despues "
        "del gancho, maximo 1-2 lineas de valor o contexto real -- no una "
        "recapitulacion del video. No incluyas hashtags. "
        + _CAPTION_VOICE_INSTRUCTION + " "
        "El caption termina con UNA sola llamada a la accion, en su propia "
        "linea -- no agregues otra encima. "
        + _pick_cta_plan() + " "
        "Maximo 60 palabras en total (contando la CTA). Responde unicamente "
        "con el caption, sin explicaciones adicionales ni comillas."
    )


# Para las imagenes tipo "frase" (memes de una sola frase con el texto ya
# incrustado en la imagen, carpeta "Frases del Dia") el caption NO debe
# repetir ni parafrasear la frase de la imagen -- debe ser un complemento
# corto (una linea, con un emoji) que le de un toque extra sin duplicar el
# texto que ya se ve en la foto. Nada de gancho largo, hashtags, ni CTA de
# palabra clave aqui -- eso es para Reels/videos, no para estas frases.
_QUOTE_IMAGE_CAPTION_INSTRUCTIONS = (
    "Esta imagen es una 'frase' de Jazmin: el texto completo de la frase ya "
    "esta incrustado en la imagen, visible para quien la vea. El caption de "
    "Instagram NO debe repetir ni parafrasear esa frase. Escribe solo una "
    "linea CORTA (maximo unas 8-10 palabras) que la complemente -- un "
    "remate, una reaccion, o un pequeno empujon -- y termina con UN emoji "
    "relevante. Nada de hashtags, nada de llamada a la accion larga, nada "
    "de explicaciones. Responde unicamente con esa linea corta, sin "
    "comillas."
)


# Lineas de CTA que no deben alimentar al generador de titulos. El caption
# siempre termina con un CTA ("Comenta 'META'...", "Sigueme...", "Comparte..."); si el
# generador lo lee, el titulo sale sobre el CTA en vez de sobre el contenido.
_CTA_LINE_RE = re.compile(
    r"^\s*(comenta|escribe|guarda|comparte|s[ií]gueme|sigue|sigan)\b"
    r"|['\"‘’“”]\s*(invertir|portafolio|meta|aprender|info|llamada)\s*['\"‘’“”]"
    r"|formulario"
    r"|\byoutube\b",
    re.IGNORECASE,
)


def _title_seed_from_caption(caption: str) -> str:
    """Devuelve el caption sin sus lineas de CTA, para titular el Short.

    Si el recorte se lleva casi todo (captions cortos tipo "frase"), es mejor
    mandar el caption completo que mandar dos palabras.
    """
    kept = [ln for ln in (caption or "").splitlines() if not _CTA_LINE_RE.search(ln)]
    seed = "\n".join(kept).strip()
    if len(seed) < 40:
        return (caption or "").strip()
    return seed


def generate_caption_from_media(
    media_path: str,
    media_type: str,
    tema: str | None = None,
    feedback: str | None = None,
    previous: str | None = None,
) -> str:
    """Analiza el video/imagen (vision) y genera una sugerencia de caption."""
    client = _load_anthropic_client()

    if media_type == "video":
        print("Extrayendo fotogramas del video con ffmpeg...")
        images = extract_video_frames(media_path, count=5)
        mime_type = "image/jpeg"
    else:
        with open(media_path, "rb") as f:
            images = [f.read()]
        ext = os.path.splitext(media_path)[1].lower()
        mime_type = _IMAGE_MIME_TYPES.get(ext, "image/jpeg")

    content: list[dict] = [
        {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": mime_type,
                "data": base64.standard_b64encode(img_bytes).decode("utf-8"),
            },
        }
        for img_bytes in images
    ]

    if media_type == "image":
        instruction = (
            "Estas viendo una imagen tipo 'frase' (meme de una sola frase) "
            "de Jazmin Bautista, educadora financiera para inmigrantes "
            "latinos en Estados Unidos (finanzasparamislatinos), publicada "
            "en Instagram. "
        )
        if tema:
            instruction += f"Contexto adicional dado por el equipo: {tema}. "
        instruction += _QUOTE_IMAGE_CAPTION_INSTRUCTIONS
    else:
        instruction = (
            "Estas viendo fotogramas de un Reel/post de Instagram y TikTok de "
            "Jazmin Bautista, educadora financiera para inmigrantes latinos en "
            "Estados Unidos (finanzasparamislatinos). Identifica de que trata "
            "el contenido a partir de lo que aparece en pantalla (texto en "
            "pantalla, graficas, escenas) -- pero el caption NO es una "
            "transcripcion ni un parafraseo de eso. No copies ni repitas el "
            "texto en pantalla ni la primera frase/gancho del video tal cual "
            "aparece: escribe un gancho PROPIO y mas interesante (una "
            "pregunta, una afirmacion que sorprenda, una promesa concreta) "
            "que le de curiosidad a alguien que no ha visto el video de "
            "verlo completo. "
        )
        if tema:
            instruction += f"Contexto adicional dado por el equipo: {tema}. "
        instruction += _caption_instructions()
    if feedback:
        instruction += (
            "\n\nIMPORTANTE -- Esta es una regeneracion. "
            + (f"El caption anterior fue:\n{previous}\n\n" if previous else "")
            + f"La indicacion de Alejandra para mejorarlo es: {feedback}\n"
            "Aplica esa indicacion al pie de la letra y mantén todas las demas "
            "reglas (CTA al final, sin hashtags, largo maximo)."
        )
    content.append({"type": "text", "text": instruction})

    print("Generando sugerencia de caption con Claude...")
    message = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=400,
        messages=[{"role": "user", "content": content}],
    )
    return message.content[0].text.strip()


def prompt_for_caption(media_path: str, media_type: str, tema: str | None = None) -> str:
    """Genera un caption (analizando el archivo) y permite aceptar, regenerar con indicaciones o editar."""
    feedback: str | None = None
    previous: str | None = None
    while True:
        raw = generate_caption_from_media(media_path, media_type, tema, feedback, previous)
        suggestion = add_youtube_line(raw) if media_type == "video" else raw
        print("\n--- Sugerencia de caption ---")
        print(suggestion)
        print("-----------------------------")
        choice = input(
            "\n[Enter] usar esta / 'r' regenerar / 'f' regenerar con indicaciones "
            "/ 'm' escribirla manualmente: "
        ).strip().lower()
        if choice == "r":
            feedback, previous = None, None
            continue
        if choice == "f":
            feedback = input(
                "Que quieres cambiar? (ej: 'habla del interes compuesto, no de la "
                "primera frase' / 'mas corto' / 'gancho con una pregunta'): "
            ).strip()
            previous = raw
            continue
        if choice == "m":
            return input("Escribe tu caption: ").strip()
        return suggestion


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("media_path", help="Path to the local video or image file")
    parser.add_argument(
        "caption",
        nargs="?",
        default=None,
        help="Caption text for the post (si se omite, Claude analiza el archivo y sugiere uno)",
    )
    parser.add_argument(
        "--tema",
        default=None,
        help="Contexto adicional sobre el video para ayudar a Claude a generar el caption",
    )
    parser.add_argument(
        "--platforms",
        default=None,
        help=(
            "Lista separada por comas de plataformas a encolar (ej. 'tiktok' "
            "o 'instagram,tiktok'). Si se omite, usa el default: solo "
            "'instagram' para imagenes, 'instagram,tiktok' para videos. "
            "Util para republicar el mismo archivo en una sola plataforma "
            "sin duplicarlo en las demas -- por ejemplo, convertir una frase "
            "(imagen) a un video corto y mandarla solo a 'tiktok' cuando la "
            "version imagen ya se encolo a Instagram por separado."
        ),
    )
    parser.add_argument(
        "--borrador",
        action="store_true",
        help=(
            "Deja la pieza como BORRADOR en Buffer (hay que darle Schedule "
            "Post a mano). Sin esta opcion, si el nombre del archivo trae "
            "fecha, la pieza queda ya PROGRAMADA en el primer horario libre "
            "(8AM/2PM/10PM Bogota)."
        ),
    )
    args = parser.parse_args()

    if not os.path.isfile(args.media_path):
        sys.exit(f"File not found: {args.media_path}")

    ext = os.path.splitext(args.media_path)[1].lower()
    if ext in IMAGE_EXTENSIONS:
        media_type = "image"
        platforms = ["instagram", "facebook"]
    elif ext in VIDEO_EXTENSIONS:
        media_type = "video"
        platforms = ["instagram", "tiktok", "facebook"]
    else:
        sys.exit(f"Unrecognized file type: {ext}")

    if args.platforms:
        platforms = [p.strip() for p in args.platforms.split(",") if p.strip()]

    if args.caption:
        caption = add_youtube_line(args.caption) if media_type == "video" else args.caption
    else:
        caption = prompt_for_caption(args.media_path, media_type, args.tema)

    storage_path = f"jazmin/{uuid.uuid4().hex}{ext}"

    print(f"Uploading {args.media_path} ({media_type}) -> media/{storage_path} ...")
    upload_to_storage(args.media_path, storage_path)

    # Posts sit as Buffer drafts until Alejandra manually clicks "Schedule
    # Post" -- that can be hours or days after queuing, not the "immediate"
    # fetch a 1-hour signed URL assumes. A short-lived URL expires before
    # Buffer ever fetches the media, producing "Please update the media URL
    # to be publicly accessible" errors that "Retry Now" can't fix (it
    # retries the same dead URL). 7 days comfortably covers manual review.
    _SIGNED_URL_TTL_SECONDS = 7 * 24 * 3600
    media_url = get_signed_url(storage_path, expires_in=_SIGNED_URL_TTL_SECONDS)
    print(f"Signed URL (valid 7 dias): {media_url}")

    due_day = parse_due_date(args.media_path)
    metadata = {"source": "jazmin_manual_queue"}
    if due_day:
        # Slot fijo (8AM/2PM/10PM Bogota) -- primer libre desde la fecha del
        # nombre del archivo. Buffer rechaza dueAt en el pasado, por eso
        # pick_due_slot solo acepta slots futuros.
        due_at = pick_due_slot(due_day, _taken_due_slots())
        due_local = due_at.astimezone(_BOGOTA_TZ)
        if due_local.date() != due_day:
            print(
                f"Los slots del {due_day.isoformat()} estan llenos o ya pasaron -- "
                f"se movio al {due_local.date().isoformat()}."
            )

        # Desde dic 2026 se PROGRAMA directo en Buffer (customScheduled) en
        # ese horario; con --borrador queda en Drafts como antes y hay que
        # darle "Schedule Post" a mano.
        metadata["due_at"] = due_at.isoformat()
        metadata["save_to_draft"] = bool(args.borrador)
        modo = "borrador" if args.borrador else "PROGRAMADO"
        print(
            f"Fecha final para Buffer: {due_local.strftime('%Y-%m-%d %I:%M %p')} Bogota "
            f"({due_at.isoformat()}) -- se enviara como {modo}"
        )
    else:
        print("No se detecto fecha DD-MM-AAAA en el nombre del archivo -- se enviara sin due_at (Buffer usara su proxima hora de cola: 8AM/2PM/10PM Bogota).")

    for platform in platforms:
        post = Post(
            platform=platform,
            media_type=media_type,
            media_urls=[media_url],
            caption=caption,
            hashtags=[],
            metadata=metadata,
        )
        post_id = insert_post(post)
        # Our own internal schedule is separate from Buffer's due_at -- this
        # just controls when OUR cron picks it up and hands it to Buffer.
        # Procesalo de inmediato: el cron debe entregarlo a Buffer ANTES de la
        # hora programada (Buffer rechaza un dueAt en el pasado).
        insert_schedule(post_id, datetime.now(timezone.utc))
        print(f"Queued for {platform}: post {post_id}")

    # Cross-post reels to YouTube as Shorts. Videos only (images have no
    # Shorts equivalent) -- uploaded as a Private draft with just a
    # placeholder title; the next run of the YouTube studio-scheduler cron
    # picks it up, generates the real Spanish title/description from the
    # transcript, and schedules it, exactly like a manually-Studio-uploaded
    # reel. This costs YouTube quota (~1600 units/upload) so failures here
    # are reported but never block the Instagram/TikTok queueing above,
    # which already succeeded.
    #
    # Only do this when actually queueing to Instagram -- e.g. a "frase"
    # image re-encoded as a short video and sent only to `--platforms tiktok`
    # (because the image version already went to Instagram separately)
    # shouldn't also land as a YouTube Short; that's not what a static quote
    # card is for, and it would burn quota for no reason.
    if media_type == "video" and "instagram" in platforms:
        placeholder_title = os.path.splitext(os.path.basename(args.media_path))[0]
        print(f"\nSubiendo tambien a YouTube como Short (borrador Private): {placeholder_title!r} ...")
        try:
            yt = YouTube()
            yt.refresh_credentials()
            video_id = yt.upload_video(args.media_path, title=placeholder_title)
            print(
                f"Subido a YouTube: video {video_id}. El cron de YouTube le "
                "pondra titulo/descripcion en espanol y lo programara en su "
                "proxima corrida."
            )
            # Sin esto el cron no encuentra transcripcion (captions.list da
            # 403 por el scope de OAuth) y termina poniendo el nombre del
            # archivo como titulo. Guardamos el caption recien generado como
            # fuente del titulo: describe el video, ya esta pago y no
            # necesita Deepgram. Nunca bloquea lo ya encolado.
            try:
                seed = _title_seed_from_caption(caption)
                if seed:
                    store_local_transcript(video_id, seed)
                    print(
                        "Guardado el caption como fuente del titulo "
                        f"({len(seed)} caracteres)."
                    )
                else:
                    print("AVISO: caption vacio, el titulo saldra de respaldo.")
            except Exception as exc:
                print(
                    f"AVISO: no se pudo guardar la fuente del titulo ({exc}). "
                    "El video quedo subido; el titulo saldra de respaldo."
                )
        except Exception as exc:
            print(
                f"AVISO: no se pudo subir a YouTube ({exc}). El post de "
                "Instagram/TikTok si quedo encolado correctamente -- puedes "
                "subir este video a YouTube Studio manualmente si quieres "
                "que tambien salga ahi."
            )

    print("\nDone. Run the crons to publish now:")
    for platform in platforms:
        print(f"  python3 -m cron.jazmin_{platform}_cron")


if __name__ == "__main__":
    main()
