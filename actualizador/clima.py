"""Pronóstico del tiempo: lo trae del Servicio Nacional del Tiempo (NWS) y actualiza data/clima.json.

Qué hace:
  Para cada zona de la app (Columbus, Norfolk, Fremont... ver ZONAS) pide al NWS el pronóstico de
  4 días y los avisos activos, y lo guarda en el mismo formato que la app ya usaba (bloque WXD).
Para qué:
  Que la pestaña del tiempo de la app no se quede con una foto vieja.
Cómo:
  El NWS tiene una API pública y gratis en https://api.weather.gov (pide solo un User-Agent claro).
  1. /points/<lat>,<lon> da, para cada zona, las direcciones de su cuadrícula. Se guardan en
     data/nws_puntos.json para no pedirlas cada vez (el NWS pide eso).
  2. .../forecast da periodos de 12 horas (día y noche): temperatura, viento, cielo, probabilidad.
  3. .../gridpoints da cantidades por hora: lluvia (mm), nieve (mm) y ráfagas (km/h).
  4. /alerts/active?point=... da los avisos (tormenta invernal, viento fuerte, etc.).
  Si una zona falla, se queda con su pronóstico anterior; la app ya oculta los días que pasaron.

Formato de cada día (igual que antes):
  d fecha, hi/lo máxima y mínima (°F), sky (sun, partly, cloud, rain, snow, mix, storm, fog),
  rain/snow pulgadas (null si el NWS aún no da cantidades), pop probabilidad (%),
  dir dirección del viento (N, NNE...), s0/s1 velocidad mínima y máxima (mph), g ráfaga máxima (mph).
"""
import datetime as dt
import json
import re

from . import red, reloj

API = "https://api.weather.gov"
DIAS = 4

# Zonas de la app y sus coordenadas (las mismas de TOWNS en app/src.html).
ZONAS = {
    "columbus": (41.430, -97.368), "norfolk": (42.029, -97.417), "fremont": (41.433, -96.498),
    "lincoln": (40.814, -96.703), "york": (40.868, -97.592), "grandisland": (40.926, -98.342),
    "kearney": (40.700, -99.081), "northplatte": (41.124, -100.765), "beatrice": (40.268, -96.747),
    "siouxcity": (42.496, -96.400), "councilbluffs": (41.262, -95.861), "desmoines": (41.587, -93.625),
    "siouxfalls": (43.545, -96.731), "salina": (38.840, -97.611),
}
DIRECCIONES = {"N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"}


def _json(url):
    """Pide una dirección de la API del NWS y devuelve el JSON ya leído."""
    return json.loads(red.bajar_texto(url, aceptar="application/geo+json"))


def cielo(texto):
    """Traduce el resumen corto del NWS ("Mostly Sunny", "Chance Snow Showers"...) a un ícono de la app."""
    t = (texto or "").lower()
    if "thunder" in t or "t-storm" in t:
        return "storm"
    nieve = any(p in t for p in ("snow", "flurr", "blizzard"))
    lluvia = any(p in t for p in ("rain", "shower", "drizzle"))
    if "sleet" in t or "freezing" in t or "wintry" in t or (nieve and lluvia and "snow shower" not in t):
        return "mix"
    if nieve:
        return "snow"
    if lluvia:
        return "rain"
    if "fog" in t or "haze" in t or "smoke" in t:
        return "fog"
    if "partly" in t:
        return "partly"
    if "cloudy" in t or "overcast" in t:
        return "cloud"
    return "sun"


def viento(texto):
    """Convierte "5 to 10 mph" en (5, 10) y "10 mph" en (10, 10). Devuelve (None, None) si no se entiende."""
    numeros = [int(x) for x in re.findall(r"\d+", texto or "")]
    if not numeros:
        return None, None
    return min(numeros), max(numeros)


def _duracion_horas(texto):
    """Convierte una duración ISO 8601 del NWS ("PT6H", "P1DT3H") en horas."""
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?)?", texto)
    if not m:
        return 1
    dias, horas, minutos = (int(x or 0) for x in m.groups())
    return max(1, dias * 24 + horas + (1 if minutos else 0))


def por_dia(serie, modo):
    """Reparte una serie horaria de la cuadrícula del NWS entre los días de Nebraska.

    serie: {"uom": unidad, "values": [{"validTime": "2026-12-28T18:00:00+00:00/PT6H", "value": 2.5}, ...]}
    modo "suma": reparte la cantidad en partes iguales por hora y suma por día (lluvia, nieve).
    modo "max": el mayor valor de cada día (ráfagas).
    Devuelve {fecha: valor}.
    """
    out = {}
    for v in (serie or {}).get("values", []):
        if v.get("value") is None:
            continue
        inicio_txt, _, dur = v["validTime"].partition("/")
        inicio = dt.datetime.fromisoformat(inicio_txt)
        horas = _duracion_horas(dur)
        for h in range(horas):
            dia = (inicio + dt.timedelta(hours=h)).astimezone(reloj.CENTRAL).date().isoformat()
            if modo == "suma":
                out[dia] = out.get(dia, 0) + v["value"] / horas
            else:
                out[dia] = max(out.get(dia, v["value"]), v["value"])
    return out


def armar_zona(pronostico, cuadricula, avisos, hoy):
    """Arma el pronóstico de una zona en el formato de la app a partir de las tres respuestas del NWS.

    cuadricula puede ser None: entonces lluvia, nieve y ráfagas quedan en null.
    Devuelve {"u": hora del pronóstico, "hz": avisos, "days": [...]}.
    """
    props = pronostico["properties"]
    periodos = props.get("periods", [])
    lluvia = nieve = rafaga = {}
    if cuadricula:
        gp = cuadricula["properties"]
        lluvia = por_dia(gp.get("quantitativePrecipitation"), "suma")   # mm de agua
        nieve = por_dia(gp.get("snowfallAmount"), "suma")               # mm de nieve
        rafaga = por_dia(gp.get("windGust"), "max")                     # km/h
    dias = []
    inicio = dt.date.fromisoformat(hoy)
    for k in range(DIAS):
        fecha = (inicio + dt.timedelta(days=k)).isoformat()
        de_dia = next((p for p in periodos if p["isDaytime"] and p["startTime"][:10] == fecha), None)
        # Si se corre de madrugada, el primer periodo es "Overnight" (la noche que ya va pasando);
        # la mínima del día es la de la noche que empieza esa tarde, por eso se toma la última.
        noches = [p for p in periodos if not p["isDaytime"] and p["startTime"][:10] == fecha]
        de_noche = noches[-1] if noches else None
        base = de_dia or de_noche
        if not base:
            continue
        s0, s1 = viento(base.get("windSpeed"))
        pops = [(p.get("probabilityOfPrecipitation") or {}).get("value") or 0 for p in (de_dia, de_noche) if p]
        dia = {
            "d": fecha,
            "hi": de_dia["temperature"] if de_dia else None,
            "lo": de_noche["temperature"] if de_noche else None,
            "sky": cielo(base.get("shortForecast")),
            "rain": None, "snow": None,
            "pop": int(max(pops)) if pops else 0,
            "dir": base.get("windDirection") if base.get("windDirection") in DIRECCIONES else None,
            "s0": s0, "s1": s1,
            "g": round(rafaga[fecha] / 1.609) if fecha in rafaga else None,
        }
        if cuadricula:
            agua = lluvia.get(fecha, 0) / 25.4     # mm a pulgadas
            pulg_nieve = nieve.get(fecha, 0) / 25.4
            # El agua del NWS incluye la nieve derretida (unas 10 pulgadas de nieve = 1 de agua).
            dia["snow"] = round(pulg_nieve, 1)
            dia["rain"] = round(max(0.0, agua - pulg_nieve / 10), 2)
        dias.append(dia)
    actualizado = props.get("updateTime") or props.get("updated") or props.get("generatedAt")
    return {
        "u": reloj.iso(dt.datetime.fromisoformat(actualizado)) if actualizado else reloj.iso(reloj.ahora()),
        "hz": armar_avisos(avisos, hoy),
        "days": dias,
    }


def armar_avisos(avisos, hoy):
    """Convierte los avisos activos del NWS en [{"d": fecha, "n": nombre}], uno por día que cubren (máx. 6)."""
    out = []
    inicio = dt.date.fromisoformat(hoy)
    ultimo = inicio + dt.timedelta(days=DIAS - 1)
    for f in (avisos or {}).get("features", []):
        p = f.get("properties", {})
        nombre = (p.get("event") or "").strip()[:60]
        empieza = p.get("onset") or p.get("effective")
        termina = p.get("ends") or p.get("expires") or empieza
        if not nombre or not empieza:
            continue
        d0 = max(inicio, dt.datetime.fromisoformat(empieza).astimezone(reloj.CENTRAL).date())
        d1 = min(ultimo, dt.datetime.fromisoformat(termina).astimezone(reloj.CENTRAL).date())
        d = d0
        while d <= d1:
            item = {"d": d.isoformat(), "n": nombre}
            if item not in out:
                out.append(item)
            d += dt.timedelta(days=1)
    return sorted(out, key=lambda x: x["d"])[:6]


def actualizar(clima, cache_puntos, pedir=None):
    """Actualiza en su lugar data/clima.json ({"at": hora, "z": {zona: {...}}}).

    cache_puntos: contenido de data/nws_puntos.json (se completa si falta algo).
    pedir: función que recibe una URL y devuelve el JSON (se cambia en las pruebas).
    Devuelve (cambió, notas por zona).
    """
    pedir = pedir or _json
    hoy = reloj.hoy()
    notas, buenas = {}, 0
    for zona, (lat, lon) in ZONAS.items():
        try:
            if zona not in cache_puntos:
                p = pedir(f"{API}/points/{lat:.4f},{lon:.4f}")["properties"]
                cache_puntos[zona] = {"forecast": p["forecast"], "grid": p["forecastGridData"]}
            urls = cache_puntos[zona]
            pron = pedir(urls["forecast"])
            try:
                grid = pedir(urls["grid"])
            except (red.ErrorDeRed, ValueError, KeyError):
                grid = None  # sin cantidades: la app dice "el NWS aún no da pulgadas"
            try:
                avisos = pedir(f"{API}/alerts/active?point={lat:.4f},{lon:.4f}")
            except (red.ErrorDeRed, ValueError):
                avisos = None
            nueva = armar_zona(pron, grid, avisos, hoy)
            if not nueva["days"]:
                raise ValueError("el pronóstico no trae días")
            clima.setdefault("z", {})[zona] = nueva
            buenas += 1
            notas[zona] = {"ok": True, "mensaje": f"{len(nueva['days'])} días" + ("" if grid else ", sin cantidades")}
        except (red.ErrorDeRed, ValueError, KeyError, TypeError) as e:
            cache_puntos.pop(zona, None)  # por si la cuadrícula cambió: se vuelve a pedir la próxima vez
            notas[zona] = {"ok": False, "mensaje": str(e)[:300]}
    if buenas:
        clima["at"] = reloj.iso(reloj.ahora())
    return buenas > 0, notas
