"""La hora de Nebraska.

Qué hace: da la fecha y la hora actuales en la zona horaria central (America/Chicago).
Para qué: los reportes del USDA, el pronóstico y los horarios se leen en hora de Nebraska,
aunque GitHub Actions corra en hora UTC.
Cómo: usa zoneinfo, que ya viene con Python 3.9 o más nuevo. Las pruebas pueden fijar la hora
con la variable de entorno KW_AHORA (por ejemplo KW_AHORA=2026-12-28T14:00:00-06:00).
"""
import datetime as dt
import os
from zoneinfo import ZoneInfo

CENTRAL = ZoneInfo("America/Chicago")


def ahora():
    """Devuelve la fecha y hora actuales en hora central (con su desfase, -06:00 o -05:00)."""
    fija = os.environ.get("KW_AHORA")
    if fija:
        return dt.datetime.fromisoformat(fija).astimezone(CENTRAL)
    return dt.datetime.now(CENTRAL)


def hoy():
    """Devuelve la fecha de hoy en Nebraska como texto AAAA-MM-DD."""
    return ahora().date().isoformat()


def iso(momento):
    """Convierte una fecha y hora a texto ISO en hora central, sin fracciones de segundo.

    Ejemplo: 2026-12-28T14:05:00-06:00 (el mismo formato que ya usa la app).
    """
    return momento.astimezone(CENTRAL).isoformat(timespec="seconds")
