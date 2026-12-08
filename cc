#!/usr/bin/env bash
# Lanzador del pipeline: usa SIEMPRE el .venv del proyecto y carga el .env,
# sin importar desde donde lo corras ni si el venv esta activado.
#
# Uso:  ./cc <modulo> [argumentos]
#   ./cc scripts.queue_jazmin_post ~/Downloads/"video.mp4"
#   ./cc cron.jazmin_instagram_cron
#   ./cc cron.youtube_cron
#   ./cc doctor            (revisa entorno, claves y herramientas)
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x .venv/bin/python ]; then
  echo "No existe .venv en $(pwd). Crealo con:" >&2
  echo "  python3 -m venv .venv && .venv/bin/pip install -r requirements.txt" >&2
  exit 1
fi

if [ -f .env ]; then
  export $(grep -v '^#' .env | xargs)
fi

if [ "$#" -lt 1 ]; then
  echo "Uso: ./cc <modulo> [argumentos]   (ej: ./cc cron.youtube_cron)" >&2
  exit 1
fi

# Atajo: "./cc doctor" revisa que el entorno este completo (ver scripts/doctor.py)
if [ "$1" = "doctor" ]; then
  shift
  set -- scripts.doctor "$@"
fi

exec .venv/bin/python -m "$@"
