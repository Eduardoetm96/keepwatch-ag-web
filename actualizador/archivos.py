"""Lectura y escritura de los archivos del repositorio.

Qué hace: da las rutas de los archivos de datos y de las páginas, y lee y escribe JSON.
Para qué: que todos los módulos usen las mismas rutas y escriban los archivos de la misma forma.
Cómo: las rutas salen de la carpeta del repositorio (la que contiene esta carpeta).
La escritura es "atómica": primero se escribe un archivo temporal y luego se renombra,
así un corte a mitad nunca deja un JSON roto.
"""
import json
import os
import pathlib
import tempfile

# Carpeta raíz del repositorio (actualizador/ está dentro de ella).
RAIZ = pathlib.Path(__file__).resolve().parent.parent
DATA = RAIZ / "data"

PRECIOS = DATA / "precios.json"    # precios del maíz por estado (bloque STATES de las páginas)
HORARIOS = DATA / "horarios.json"  # elevadores y sus horarios (bloque ELEV de la app)
CLIMA = DATA / "clima.json"        # pronóstico por zona (bloque WXD de la app)
ESTADO = DATA / "estado.json"      # resultado de la última corrida de cada fuente
PUNTOS_NWS = DATA / "nws_puntos.json"  # direcciones de la cuadrícula del NWS por zona (casi nunca cambian)

WEB = RAIZ / "web" / "index.html"
APP_FUENTE = RAIZ / "app" / "src.html"
APP = RAIZ / "app" / "index.html"


def leer_json(ruta, si_falta=None):
    """Lee un archivo JSON y devuelve su contenido.

    Si el archivo no existe devuelve `si_falta` (por omisión None).
    Si existe pero está roto, deja que el error suba: es mejor parar que seguir con datos dañados.
    """
    ruta = pathlib.Path(ruta)
    if not ruta.exists():
        return si_falta
    with ruta.open(encoding="utf-8") as f:
        return json.load(f)


def escribir_json(ruta, datos, sangria=1):
    """Escribe `datos` como JSON en `ruta` sin dejar nunca un archivo a medias.

    Usa UTF-8 sin escapar acentos (ensure_ascii=False) para que se lea bien en GitHub.
    Devuelve True si el contenido cambió y False si quedó igual (así no se hacen commits vacíos).
    """
    ruta = pathlib.Path(ruta)
    return escribir_texto(ruta, json.dumps(datos, ensure_ascii=False, indent=sangria) + "\n")


def escribir_texto(ruta, texto):
    """Escribe texto en un archivo de forma atómica (temporal + renombrar).

    Así, si el programa se corta a la mitad, el archivo anterior queda entero.
    Devuelve True si el contenido cambió y False si ya era igual (y entonces no lo toca).
    """
    ruta = pathlib.Path(ruta)
    if ruta.exists() and ruta.read_text(encoding="utf-8") == texto:
        return False
    ruta.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=ruta.parent, prefix=".tmp-", suffix=ruta.suffix)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(texto)
        os.chmod(tmp, 0o644)  # el temporal nace privado (0600); el archivo final debe ser legible normal
        os.replace(tmp, ruta)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return True
