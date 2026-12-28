"""Descargas por internet, con buenos modales.

Qué hace: baja páginas, PDFs y JSON de sitios públicos.
Para qué: todas las fuentes (USDA, NWS, elevadores) se piden de la misma forma cuidadosa.
Cómo:
  - Se presenta con un nombre claro (User-Agent) que dice quién pide y dónde está el código.
    El NWS exige ese nombre; a los demás sitios es cortesía.
  - Antes de pedir una página, lee el robots.txt del sitio y no la pide si el sitio lo prohíbe.
  - Espera como máximo 30 segundos por respuesta, reintenta dos veces con pausa
    y no acepta archivos de más de 10 MB.
  - Solo usa https.
No usa librerías de afuera: solo urllib, que viene con Python.
"""
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser

# Nombre con el que el programa se presenta a los sitios.
AGENTE = "KeepWatchAg-datos/1.0 (actualizador de precios, horarios y clima)"
ESPERA_MAX = 30            # segundos por pedido
TAMANO_MAX = 10 * 1024 * 1024
REINTENTOS = 2

_robots = {}  # robots.txt ya leídos, por sitio, para no pedirlos dos veces en la misma corrida


class ErrorDeRed(Exception):
    """Un pedido no se pudo completar (sin conexión, sitio caído, prohibido por robots.txt...)."""


def permitido(url):
    """Dice si el robots.txt del sitio deja a este programa leer `url`.

    Si el robots.txt no se puede leer por un error 4xx, se toma como permitido (así lo indica el estándar);
    si el sitio responde 401/403 al robots.txt, o no responde, se toma como prohibido.
    """
    partes = urllib.parse.urlsplit(url)
    sitio = f"{partes.scheme}://{partes.netloc}"
    if sitio not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            pedido = urllib.request.Request(sitio + "/robots.txt", headers={"User-Agent": AGENTE})
            with urllib.request.urlopen(pedido, timeout=ESPERA_MAX) as r:
                rp.parse(r.read(512 * 1024).decode("utf-8", "replace").splitlines())
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                rp.disallow_all = True
            else:
                rp.allow_all = True
        except (urllib.error.URLError, TimeoutError, OSError):
            rp.disallow_all = True
        _robots[sitio] = rp
    return _robots[sitio].can_fetch(AGENTE, url)


def bajar(url, aceptar="*/*", sin_cache=False):
    """Baja `url` y devuelve los bytes.

    aceptar: tipo de contenido que se pide (por ejemplo "application/geo+json").
    sin_cache: pide al servidor la copia más nueva, no una guardada (sirve con los PDFs del USDA).
    Lanza ErrorDeRed si no se pudo, con un mensaje corto que se guarda en data/estado.json.
    """
    if not url.startswith("https://"):
        raise ErrorDeRed(f"solo se usa https: {url}")
    if not permitido(url):
        raise ErrorDeRed(f"el robots.txt del sitio no permite leer {url}")
    cabeceras = {"User-Agent": AGENTE, "Accept": aceptar}
    if sin_cache:
        cabeceras["Cache-Control"] = "no-cache"
        cabeceras["Pragma"] = "no-cache"
    ultimo = None
    for intento in range(REINTENTOS + 1):
        try:
            pedido = urllib.request.Request(url, headers=cabeceras)
            with urllib.request.urlopen(pedido, timeout=ESPERA_MAX) as r:
                datos = r.read(TAMANO_MAX + 1)
            if len(datos) > TAMANO_MAX:
                raise ErrorDeRed(f"archivo demasiado grande: {url}")
            return datos
        except urllib.error.HTTPError as e:
            ultimo = f"HTTP {e.code} en {url}"
            # 4xx: el sitio dice que no (no existe, prohibido...). Reintentar no sirve, salvo 429 (demasiados pedidos).
            if 400 <= e.code < 500 and e.code != 429:
                break
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            ultimo = f"sin respuesta de {url} ({getattr(e, 'reason', e)})"
        if intento < REINTENTOS:
            time.sleep(5 * (intento + 1))
    raise ErrorDeRed(ultimo or f"no se pudo bajar {url}")


def bajar_texto(url, **opciones):
    """Como bajar(), pero devuelve texto (UTF-8; los caracteres raros se reemplazan)."""
    return bajar(url, **opciones).decode("utf-8", "replace")
