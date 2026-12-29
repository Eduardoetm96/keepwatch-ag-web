"""Descargas por internet, con buenos modales.

Qué hace: baja páginas, PDFs y JSON de sitios públicos.
Para qué: todas las fuentes (USDA, NWS, elevadores) se piden de la misma forma cuidadosa.
Cómo:
  - Se presenta con un nombre claro (User-Agent) que dice quién pide y dónde está el código.
    El NWS exige ese nombre; a los demás sitios es cortesía.
  - Antes de pedir una página, lee el robots.txt del sitio y no la pide si el sitio lo prohíbe.
  - Espera como máximo 30 segundos por respuesta, reintenta dos veces con pausa
    y no acepta archivos de más de 10 MB.
  - Solo usa https, también cuando el sitio redirige a otra dirección.
  - Puede pedir varias cosas a la vez (en_paralelo), pocas, para terminar antes sin molestar al sitio.
No usa librerías de afuera: solo urllib, que viene con Python.
"""
import concurrent.futures
import threading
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
A_LA_VEZ = 4               # pedidos al mismo tiempo como máximo (pocos, por cortesía)

_robots = {}  # robots.txt ya leídos, por sitio, para no pedirlos dos veces en la misma corrida
_candado = threading.Lock()   # para que dos pedidos a la vez no lean el mismo robots.txt dos veces


class ErrorDeRed(Exception):
    """Un pedido no se pudo completar (sin conexión, sitio caído, prohibido por robots.txt...)."""


class _SoloHttps(urllib.request.HTTPRedirectHandler):
    """Sigue las redirecciones de un sitio siempre por https.

    Qué hace: si el sitio manda a una dirección http, pide esa misma dirección con https; si manda a
    otra cosa (ftp...), corta el pedido.
    Para qué: por http cualquiera en el camino puede cambiar lo que llega (por ejemplo, los precios).
    El USDA hace justo eso: su dirección https redirige a la misma en http.
    Cómo: urllib llama a redirect_request antes de seguir cada redirección.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        partes = urllib.parse.urlsplit(newurl)
        if partes.scheme == "http":
            sitio = partes.netloc[:-3] if partes.netloc.endswith(":80") else partes.netloc
            newurl = urllib.parse.urlunsplit(("https", sitio) + tuple(partes)[2:])
        elif partes.scheme != "https":
            raise urllib.error.URLError(f"el sitio redirige a una dirección sin https: {newurl[:200]}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_abrir = urllib.request.build_opener(_SoloHttps).open


def _leer_robots(sitio):
    """Baja el robots.txt de un sitio y devuelve sus reglas, o un texto con el motivo si el sitio está fallando.

    Sigue el estándar de robots.txt (RFC 9309): un error 4xx al pedirlo (no existe) cuenta como permitido,
    salvo 401 o 403, que cuentan como prohibido. Si el sitio está fallando (429, 5xx o no responde)
    se reintenta dos veces con pausa antes de darse por vencido.
    """
    problema = ""
    for intento in range(REINTENTOS + 1):
        rp = urllib.robotparser.RobotFileParser()
        try:
            pedido = urllib.request.Request(sitio + "/robots.txt", headers={"User-Agent": AGENTE})
            with _abrir(pedido, timeout=ESPERA_MAX) as r:
                rp.parse(r.read(512 * 1024).decode("utf-8", "replace").splitlines())
            return rp
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500:
                if e.code in (401, 403):
                    rp.disallow_all = True
                else:
                    rp.allow_all = True
                return rp
            problema = f"HTTP {e.code} al leer {sitio}/robots.txt"
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            problema = f"sin respuesta de {sitio}/robots.txt ({getattr(e, 'reason', e)})"
        if intento < REINTENTOS:
            time.sleep(5 * (intento + 1))
    return problema


def permitido(url):
    """Dice si el robots.txt del sitio deja a este programa leer `url`.

    El robots.txt de cada sitio se pide una sola vez por corrida. Si el sitio está fallando lanza
    ErrorDeRed (con el motivo), y los demás pedidos a ese sitio fallan enseguida, sin volver a esperar.
    """
    partes = urllib.parse.urlsplit(url)
    sitio = f"{partes.scheme}://{partes.netloc}"
    with _candado:
        if sitio not in _robots:
            _robots[sitio] = _leer_robots(sitio)
        reglas = _robots[sitio]
    if isinstance(reglas, str):
        raise ErrorDeRed(reglas)
    return reglas.can_fetch(AGENTE, url)


def en_paralelo(funcion, cosas):
    """Aplica funcion a cada cosa, hasta A_LA_VEZ al mismo tiempo, y devuelve los resultados en el mismo orden.

    Qué hace: en vez de esperar una descarga para empezar la otra, deja varias esperando juntas.
    Para qué: casi todo el tiempo de la corrida es esperar al sitio; así las 14 zonas del clima o los
    10 reportes del USDA tardan como la cuarta parte.
    Cómo: un grupo de hilos (ThreadPoolExecutor). Cada funcion debe atrapar sus propios errores.
    """
    with concurrent.futures.ThreadPoolExecutor(max_workers=A_LA_VEZ) as hilos:
        return list(hilos.map(funcion, cosas))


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
            with _abrir(pedido, timeout=ESPERA_MAX) as r:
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
