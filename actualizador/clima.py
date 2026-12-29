"""Pronóstico del tiempo: lo trae del Servicio Nacional del Tiempo (NWS) y actualiza data/clima.json.

Qué hace:
  Para cada zona de la app (Columbus, Norfolk, Fremont... ver ZONAS) pide al NWS el pronóstico de
  4 días y los avisos activos, y lo guarda en el mismo formato que la app ya usaba (bloque WXD).
Para qué:
  Que la pestaña del tiempo de la app no se quede con una foto vieja, sin depender de Claude.
Cómo:
  Usa la página de pronóstico del NWS en forecast.weather.gov, en su versión para programas
  (MapClick.php?lat=..&lon=..&FcstType=json). Una sola petición por zona trae 13 periodos de
  12 horas (día y noche) con máxima o mínima, el resumen del cielo, el texto del pronóstico y los
  avisos activos.
  Por qué esta página y no api.weather.gov: el robots.txt de api.weather.gov (y el de Open-Meteo)
  dice "Disallow: /", o sea que no quiere que lo lean programas. El de forecast.weather.gov no
  prohíbe nada (visto el 29 dic 2026). red.py revisa el robots.txt en cada corrida, así que si el NWS
  lo cambia, el programa deja de pedir y el clima se queda con la última copia buena.
  El viento, las ráfagas, la probabilidad y las pulgadas de lluvia o nieve no vienen como números:
  se sacan del texto ("South wind 5 to 10 mph, with gusts as high as 18 mph", "New snow accumulation
  of 1 to 3 inches possible"). Cuando el texto habla de lluvia o nieve pero no da pulgadas, esa
  cantidad queda en null y la app dice "el NWS aún no da pulgadas".
  Si una zona falla, se queda con su pronóstico anterior; la app ya oculta los días que pasaron.
  Las zonas se piden de a cuatro a la vez (red.en_paralelo) para que la corrida termine antes.
  Lo que llega del sitio no se copia a ciegas: las temperaturas deben ser creíbles y los nombres de
  los avisos solo pueden tener letras, números y puntuación simple.

Formato de cada día (igual que antes):
  d fecha, hi/lo máxima y mínima (°F), sky (sun, partly, cloud, rain, snow, mix, storm, fog),
  rain/snow pulgadas (null si el NWS no las da), pop probabilidad (%),
  dir dirección del viento (N, NNE...), s0/s1 velocidad mínima y máxima (mph), g ráfaga máxima (mph).
"""
import datetime as dt
import json
import re

from . import red, reloj

PAGINA = "https://forecast.weather.gov/MapClick.php"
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

# Palabras de dirección del NWS y su letra: "south southeast" = "S" + "SE" = "SSE".
_LETRAS = {"north": "N", "south": "S", "east": "E", "west": "W",
           "northeast": "NE", "northwest": "NW", "southeast": "SE", "southwest": "SW"}
_PALABRA_DIR = r"(?:northeast|northwest|southeast|southwest|north|south|east|west)"

# Números escritos en palabras que usa el NWS para las cantidades ("a quarter of an inch", "one inch").
_NUMEROS = {"three quarters": 0.75, "a quarter": 0.25, "quarter": 0.25, "a tenth": 0.1, "tenth": 0.1,
            "a half": 0.5, "half": 0.5, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
            "seven": 7, "eight": 8, "nine": 9, "ten": 10}

# Palabras que dicen que en el periodo puede llover o nevar.
_HAY_LLUVIA = ("rain", "shower", "drizzle", "thunder", "t-storm", "sleet", "freezing")
_HAY_NIEVE = ("snow", "flurr", "blizzard", "sleet", "wintry")


def _json(url):
    """Pide una dirección del NWS y devuelve el JSON ya leído."""
    return json.loads(red.bajar_texto(url, aceptar="application/json"))


def url_zona(lat, lon):
    """Dirección del pronóstico para programas de un punto (lat, lon) en forecast.weather.gov."""
    return f"{PAGINA}?lat={lat:.4f}&lon={lon:.4f}&FcstType=json"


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


def _oraciones(texto):
    """Parte el texto del pronóstico en oraciones (el NWS termina cada una con punto)."""
    return [o.strip() for o in re.split(r"(?<=\.)\s+", texto or "") if o.strip()]


def direccion(texto):
    """Busca la primera dirección del viento escrita en palabras y la convierte a letras.

    "South southeast wind 5 to 10 mph" da "SSE"; "Calm wind becoming east" da "E".
    Devuelve None si no hay dirección o si no es una de las 16 que conoce la app.
    """
    m = re.search(rf"\b({_PALABRA_DIR})(?:[ -]({_PALABRA_DIR}))?\b", texto or "", re.I)
    if not m:
        return None
    letras = "".join(_LETRAS[p.lower()] for p in m.groups() if p)
    return letras if letras in DIRECCIONES else None


def viento_del_texto(texto):
    """Saca del texto del pronóstico la dirección, la velocidad y la ráfaga del viento.

    Qué: lee la oración que habla del viento ("South southeast wind 5 to 10 mph, with gusts as high as 18 mph").
    Cómo: la ráfaga es el número después de "gusts as high as"; la velocidad son los demás números con "mph";
    "Calm" cuenta como 0 mph. Devuelve (dir, s0, s1, g); lo que no aparece queda en None.
    """
    oracion = next((o for o in _oraciones(texto) if re.search(r"\bwinds?\b", o, re.I)), "")
    if not oracion:
        return None, None, None, None
    rafaga = re.search(r"gusts?\s+(?:as high as|up to|around|of)\s+(\d+)\s*mph", oracion, re.I)
    g = int(rafaga.group(1)) if rafaga else None
    sin_rafaga = oracion[:rafaga.start()] if rafaga else oracion
    numeros = [int(x) for a, b in re.findall(r"(\d+)(?:\s+to\s+(\d+))?\s*mph", sin_rafaga, re.I) for x in (a, b) if x]
    calma = bool(re.search(r"\bcalm\b", oracion, re.I))
    if numeros:
        s0, s1 = (0 if calma else min(numeros)), max(numeros)
    elif calma:
        s0 = s1 = 0
    else:
        s0 = s1 = None   # "Light and variable wind": sin número
    return direccion(sin_rafaga), s0, s1, g


def cantidad(frase):
    """Convierte una cantidad del NWS en pulgadas.

    "less than a tenth of an inch" -> 0.05 (la mitad del tope), "between a quarter and half of an inch" -> 0.375
    (el punto medio), "1 to 3 inches" -> 2, "around an inch" -> 1. Devuelve None si no hay número.
    """
    f = (frase or "").lower()
    f = re.sub(r"\s+of an inch", " inch", f)
    f = re.sub(r"\ban inch\b", "1 inch", f)
    palabras = "|".join(sorted((re.escape(k) for k in _NUMEROS), key=len, reverse=True))
    encontrados = re.findall(rf"\d+(?:\.\d+)?|\b(?:{palabras})\b", f)
    valores = [float(x) if x[0].isdigit() else _NUMEROS[x] for x in encontrados]
    if not valores:
        return None
    if "less than" in f:
        return valores[0] / 2
    if len(valores) >= 2 and ("between" in f or " to " in f):
        return (valores[0] + valores[1]) / 2
    return valores[0]


def pulgadas(texto, resumen=""):
    """Saca del texto de un periodo las pulgadas de lluvia y de nieve.

    Lee las oraciones "New rainfall/precipitation amounts ..." y "New snow accumulation ...";
    "Little or no snow accumulation" cuenta como 0. Si el periodo no habla de lluvia (o de nieve),
    esa cantidad es 0; si habla de ella pero no da pulgadas, es None (desconocida).
    Devuelve (lluvia, nieve).
    """
    todo = f"{resumen} {texto}".lower()
    lluvia = nieve = None
    for o in _oraciones(texto):
        b = o.lower()
        if "snow accumulation" in b:
            nieve = 0.0 if "little or no" in b or "no snow accumulation" in b else cantidad(b.split("accumulation", 1)[1])
        elif re.search(r"(?:rainfall|precipitation|rain) amounts?", b):
            lluvia = 0.0 if "little or no" in b else cantidad(re.split(r"amounts?", b, maxsplit=1)[1])
    if lluvia is None and not any(p in todo for p in _HAY_LLUVIA):
        lluvia = 0.0
    if nieve is None and not any(p in todo for p in _HAY_NIEVE):
        nieve = 0.0
    return lluvia, nieve


def probabilidad(valor, texto):
    """La probabilidad de lluvia o nieve (%): el número del NWS si lo trae, o "Chance of precipitation is 40%"."""
    try:
        if valor not in (None, "", "null"):
            return max(0, min(100, int(float(valor))))
    except (TypeError, ValueError, OverflowError):
        pass
    m = re.search(r"chance of precipitation is (\d+)\s*%", texto or "", re.I)
    return min(100, int(m.group(1))) if m else 0


def temperatura(valor):
    """La temperatura (°F) como número entero. Lanza ValueError si no es creíble (fuera de -80 a 140)."""
    t = float(valor)
    if not -80 <= t <= 140:
        raise ValueError(f"temperatura rara: {str(valor)[:20]}")
    return int(t)


def _sumar(valores):
    """Suma cantidades de un día; si alguna es desconocida (None), el total también lo es."""
    if any(v is None for v in valores):
        return None
    return sum(valores)


def armar_zona(respuesta, hoy):
    """Arma el pronóstico de una zona en el formato de la app a partir de la respuesta de MapClick.

    respuesta: el JSON de forecast.weather.gov (claves "time", "data" y "creationDate").
    El día toma la máxima del periodo de día ("High") y la mínima de la noche que empieza esa fecha ("Low").
    Devuelve {"u": hora del pronóstico, "hz": avisos, "days": [...]}.
    """
    tiempo, datos = respuesta["time"], respuesta["data"]
    inicios, etiquetas = tiempo["startValidTime"], tiempo["tempLabel"]
    temps, resumenes, textos = datos["temperature"], datos["weather"], datos["text"]
    pops = datos.get("pop") or []
    periodos = []
    for i, inicio in enumerate(inicios):
        periodos.append({"fecha": inicio[:10], "dia": etiquetas[i] == "High", "temp": temperatura(temps[i]),
                         "resumen": resumenes[i] or "", "texto": textos[i] or "",
                         "pop": probabilidad(pops[i] if i < len(pops) else None, textos[i])})
    dias = []
    inicio = dt.date.fromisoformat(hoy)
    for k in range(DIAS):
        fecha = (inicio + dt.timedelta(days=k)).isoformat()
        de_dia = next((p for p in periodos if p["dia"] and p["fecha"] == fecha), None)
        # Si se corre de madrugada, el primer periodo es "Overnight" (la noche que ya va pasando);
        # la mínima del día es la de la noche que empieza esa tarde, por eso se toma la última.
        noches = [p for p in periodos if not p["dia"] and p["fecha"] == fecha]
        de_noche = noches[-1] if noches else None
        base = de_dia or de_noche
        if not base:
            continue
        del_dia = [p for p in (de_dia, de_noche) if p]
        cantidades = [pulgadas(p["texto"], p["resumen"]) for p in del_dia]
        vientos = [viento_del_texto(p["texto"]) for p in del_dia]
        rafagas = [v[3] for v in vientos if v[3] is not None]
        lluvia, nieve = _sumar([c[0] for c in cantidades]), _sumar([c[1] for c in cantidades])
        d, s0, s1, _ = vientos[0]   # el viento del día (o de la noche si el día ya pasó)
        dias.append({
            "d": fecha,
            "hi": de_dia["temp"] if de_dia else None,
            "lo": de_noche["temp"] if de_noche else None,
            "sky": cielo(base["resumen"]),
            "rain": None if lluvia is None else round(lluvia, 2),
            "snow": None if nieve is None else round(nieve, 1),
            "pop": max(p["pop"] for p in del_dia),
            "dir": d, "s0": s0, "s1": s1,
            "g": max(rafagas) if rafagas else None,
        })
    creado = respuesta.get("creationDate")
    return {
        "u": reloj.iso(dt.datetime.fromisoformat(creado)) if creado else reloj.iso(reloj.ahora()),
        "hz": armar_avisos(datos.get("hazard"), hoy),
        "days": dias,
    }


def armar_avisos(nombres, hoy):
    """Convierte la lista de avisos activos del NWS ("Winter Storm Warning"...) en [{"d": hoy, "n": nombre}].

    Esta página no dice qué días cubre cada aviso, así que se anotan para hoy (máx. 6, sin repetir).
    De cada nombre se quitan los signos que un aviso del NWS no usa (por ejemplo < y >).
    """
    out = []
    for n in nombres or []:
        n = re.sub(r"[^A-Za-z0-9 .,'()/-]", "", str(n or "")).strip()[:60]
        if n and {"d": hoy, "n": n} not in out:
            out.append({"d": hoy, "n": n})
    return out[:6]


def actualizar(clima, pedir=None):
    """Actualiza en su lugar data/clima.json ({"at": hora, "z": {zona: {...}}}).

    pedir: función que recibe una URL y devuelve el JSON (se cambia en las pruebas).
    Devuelve (cambió, notas por zona).
    """
    pedir = pedir or _json
    hoy = reloj.hoy()

    def una(zona):
        """Pide y arma una zona. Devuelve (pronóstico, None) o (None, motivo por el que falló)."""
        try:
            nueva = armar_zona(pedir(url_zona(*ZONAS[zona])), hoy)
            if not nueva["days"]:
                raise ValueError("el pronóstico no trae días")
            return nueva, None
        except Exception as e:   # cualquier respuesta rara deja esa zona como estaba, sin frenar las otras
            return None, str(e)[:300]

    notas, buenas = {}, 0
    for zona, (nueva, problema) in zip(ZONAS, red.en_paralelo(una, ZONAS)):
        if nueva:
            clima.setdefault("z", {})[zona] = nueva
            buenas += 1
            notas[zona] = {"ok": True, "mensaje": f"{len(nueva['days'])} días"}
        else:
            notas[zona] = {"ok": False, "mensaje": problema}
    if buenas:
        clima["at"] = reloj.iso(reloj.ahora())
    return buenas > 0, notas
