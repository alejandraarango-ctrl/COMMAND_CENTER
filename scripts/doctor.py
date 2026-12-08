"""Chequeo del entorno local del pipeline de contenido.

Uso:  ./cc doctor            (o:  ./cc scripts.doctor)
      ./cc doctor --online   (ademas prueba que Supabase responda)

Por que existe: cuando otra persona del equipo instala el proyecto en su
computadora, casi todos los errores son de entorno (falta una variable en el
.env, falta ffmpeg, se corrio con el python del sistema). Este script los
detecta todos juntos y dice que hacer, en vez de descubrirlos uno por uno a
mitad de una subida.

IMPORTANTE: nunca imprime el VALOR de ningun secreto, solo si esta puesto o no.
"""
from __future__ import annotations

import importlib
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# nombre -> para que se usa. Si falta una de estas, el pipeline no funciona.
REQUIRED_ENV = {
    "SUPABASE_URL": "cola de publicacion (core/database.py)",
    "SUPABASE_SERVICE_KEY": "cola de publicacion (core/database.py)",
    "ANTHROPIC_API_KEY": "captions y titulos en espanol con Claude",
    "BUFFER_ACCESS_TOKEN": "envio de borradores a Buffer",
    "BUFFER_ORG_ID": "envio de borradores a Buffer",
    "YOUTUBE_CLIENT_ID": "YouTube: subida y programacion",
    "YOUTUBE_CLIENT_SECRET": "YouTube: subida y programacion",
    "YOUTUBE_REFRESH_TOKEN": "YouTube: subida y programacion",
}
# Solo hacen falta para flujos concretos.
OPTIONAL_ENV = {
    "GOOGLE_DRIVE_REFRESH_TOKEN": "scripts que leen Drive directo",
    "DEEPGRAM_API_KEY": "transcripcion de videos subidos a mano",
    "CRON_SECRET": "llamadas cron -> dashboard",
}

REQUIRED_MODULES = {
    "supabase": "cliente de Supabase",
    "anthropic": "captions con Claude",
    "httpx": "llamadas HTTP",
}
OPTIONAL_MODULES = {
    "PIL": "comprimir thumbnails de YouTube (pip install Pillow)",
    "whisper": "transcripcion local de clips (pip install openai-whisper)",
}

_problems = 0


def _line(status: str, text: str) -> None:
    print(f"  [{status}] {text}")


def ok(text: str) -> None:
    _line(" ok ", text)


def warn(text: str) -> None:
    _line("aviso", text)


def bad(text: str) -> None:
    global _problems
    _problems += 1
    _line("FALTA", text)


def read_env_file(path: Path) -> dict[str, str]:
    """Lector minimo de KEY=VALUE (sin depender de python-dotenv)."""
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        out[key.strip()] = val.strip().strip('"').strip("'")
    return out


def is_set(value: str | None) -> bool:
    """Puesto de verdad: no vacio y no el placeholder de .env.example."""
    if not value:
        return False
    v = value.lower()
    return not (v.startswith("your-") or "your-project" in v or v.endswith("..."))


def main() -> int:
    online = "--online" in sys.argv[1:]
    print("Chequeo del entorno de COMMAND_CENTER\n")

    print("Python y entorno virtual")
    if sys.version_info >= (3, 12):
        ok(f"Python {sys.version_info.major}.{sys.version_info.minor} (se necesita 3.12 o mas)")
    else:
        bad(f"Python {sys.version_info.major}.{sys.version_info.minor}: se necesita 3.12 o mas")
    if Path(sys.prefix).resolve() == (ROOT / ".venv").resolve():
        ok("corriendo con el .venv del proyecto")
    else:
        bad("no estas usando el .venv del proyecto -> usa  ./cc <modulo>  (o corre ./setup)")

    print("\nLibrerias de Python")
    for mod, why in REQUIRED_MODULES.items():
        try:
            importlib.import_module(mod)
            ok(f"{mod}  ({why})")
        except Exception as exc:  # noqa: BLE001 - queremos cualquier fallo de import
            bad(f"{mod} no se puede importar ({type(exc).__name__}) -> corre ./setup")
    for mod, why in OPTIONAL_MODULES.items():
        try:
            importlib.import_module(mod)
            ok(f"{mod}  ({why})")
        except Exception:  # noqa: BLE001
            warn(f"{mod} no esta instalado: {why}")

    print("\nHerramientas")
    if shutil.which("ffmpeg"):
        ok("ffmpeg  (fotogramas de los videos)")
    else:
        bad("ffmpeg no esta instalado -> brew install ffmpeg")
    downloads = Path.home() / "Downloads"
    if downloads.is_dir():
        ok(f"carpeta de descargas existe ({downloads})")
    else:
        warn("no existe ~/Downloads; los comandos del artefacto lo usan por defecto")

    print("\nVariables del .env (solo se dice si estan puestas, nunca su valor)")
    env_path = ROOT / ".env"
    if not env_path.is_file():
        bad("no existe el archivo .env -> corre ./setup y llenalo con las claves del gestor de contrasenas")
    file_env = read_env_file(env_path)
    merged = {**file_env, **{k: v for k, v in os.environ.items() if k in {**REQUIRED_ENV, **OPTIONAL_ENV}}}
    for name, why in REQUIRED_ENV.items():
        if is_set(merged.get(name)):
            ok(f"{name}  ({why})")
        else:
            bad(f"{name} vacia o sin llenar  ({why})")
    for name, why in OPTIONAL_ENV.items():
        if is_set(merged.get(name)):
            ok(f"{name}  ({why})")
        else:
            warn(f"{name} sin llenar  ({why})")
    try:
        mode = env_path.stat().st_mode & 0o077
        if env_path.is_file() and mode:
            warn("el .env lo pueden leer otros usuarios de esta computadora -> chmod 600 .env")
    except OSError:
        pass

    if online:
        print("\nConexion")
        url = merged.get("SUPABASE_URL")
        key = merged.get("SUPABASE_SERVICE_KEY")
        if is_set(url) and is_set(key):
            try:
                import httpx

                r = httpx.get(
                    url.rstrip("/") + "/rest/v1/",
                    headers={"apikey": key, "Authorization": f"Bearer {key}"},
                    timeout=15,
                )
                if r.status_code < 400:
                    ok(f"Supabase responde (HTTP {r.status_code})")
                else:
                    bad(f"Supabase respondio HTTP {r.status_code}: revisa SUPABASE_URL y la clave")
            except Exception as exc:  # noqa: BLE001
                bad(f"no se pudo hablar con Supabase ({type(exc).__name__})")
        else:
            warn("se omite: faltan SUPABASE_URL / SUPABASE_SERVICE_KEY")

    print()
    if _problems:
        print(f"Resultado: {_problems} problema(s) por resolver arriba (lineas FALTA).")
        return 1
    print("Resultado: todo listo para subir contenido.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
