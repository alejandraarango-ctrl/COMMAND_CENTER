"""Corre el cron de YouTube una vez, pero programando N Shorts por día
(por defecto 2: 9:00 AM y 6:00 PM hora Bogotá) en vez de los 10 slots
fijos de core.youtube_slots. No modifica core/ — solo parchea en memoria.

Uso (desde ~/COMMAND_CENTER, con el .env exportado):
    YOUTUBE_STUDIO_DRY_RUN=1 python3 -m scripts.run_youtube_cron_2_per_day   # simulacro
    python3 -m scripts.run_youtube_cron_2_per_day                            # real

Horas configurables: YT_SLOTS_LOCAL="09:00,18:00"  (hora America/Bogota)
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import core.youtube_studio_scheduler as sched
from core.youtube_slots import (
    AssignedSlot,
    CONFLICT_WINDOW_MINUTES,
    MIN_LEAD_MINUTES,
    SlotExhaustedError,
    _to_iso_z,
)

_TZ = ZoneInfo("America/Bogota")
_LOOKAHEAD_DAYS = 10
_TIMES = [
    tuple(int(p) for p in t.strip().split(":"))
    for t in os.environ.get("YT_SLOTS_LOCAL", "09:00,18:00").split(",")
    if t.strip()
]


def _assign_next_slot(now, taken, *, min_lead_minutes=MIN_LEAD_MINUTES,
                      conflict_window_minutes=CONFLICT_WINDOW_MINUTES,
                      lookahead_days=_LOOKAHEAD_DAYS):
    earliest = now + timedelta(minutes=min_lead_minutes)
    window = timedelta(minutes=conflict_window_minutes)
    today = now.astimezone(_TZ).date()
    for offset in range(lookahead_days):
        d = today + timedelta(days=offset)
        for hh, mm in sorted(_TIMES):
            slot = datetime(d.year, d.month, d.day, hh, mm, tzinfo=_TZ).astimezone(timezone.utc)
            if slot < earliest:
                continue
            if any(abs(slot - t) <= window for t in taken):
                continue
            return AssignedSlot(publish_at=slot, iso=_to_iso_z(slot))
    raise SlotExhaustedError(lookahead_days)


sched.assign_next_slot = _assign_next_slot

if __name__ == "__main__":
    from cron.youtube_cron import main
    main()
