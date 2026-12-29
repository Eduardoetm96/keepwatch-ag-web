"""Mete los datos de data/*.json dentro de las páginas (web y app).

Qué hace:
  - app: toma app/src.html (la app sin datos) y escribe app/index.html con los bloques
    STATES (precios), ELEV (elevadores) y WXD (clima) ya llenos.
  - web: reemplaza el bloque STATES de web/index.html (la web no tiene plantilla aparte).
Para qué:
  Las páginas son un solo archivo HTML que funciona sin servidor. Con los datos adentro, se ven
  bien aunque no haya internet, y cualquier hosting estático (o la app Android) las puede servir.
Cómo:
  Cada bloque va entre dos marcas que no cambian el funcionamiento (son comentarios de JavaScript):
      /*DATOS:STATES:INICIO*/const STATES = [...];/*DATOS:STATES:FIN*/
  En app/src.html el lugar del bloque es una sola marca: /*DATOS:STATES*/.
  El programa reemplaza lo que hay entre las marcas y deja todo lo demás igual.
  Los datos se escriben como JSON (que también es JavaScript válido), un renglón por región
  o por elevador, para que se puedan leer y comparar con git.
"""
import json
import re

from . import archivos

BLOQUES = {"STATES": "precios", "ELEV": "horarios", "WXD": "clima"}


def _js(valor):
    """Escribe un valor como JSON seguro dentro de <script> (no puede cerrar la etiqueta ni romper la línea).

    Todo "<" se escribe como \\u003c: el navegador lo lee igual, pero ningún texto bajado de un sitio
    puede formar "</script>" ni "<!--" dentro de la página. allow_nan=False evita escribir NaN o
    Infinity, que no son JSON válido.
    """
    s = json.dumps(valor, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return s.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def bloque_states(estados):
    """Arma `const STATES = [...]` con un renglón por estado y uno por región, fácil de leer en git."""
    partes = []
    for e in estados:
        cabeza = {k: v for k, v in e.items() if k != "regions"}
        regiones = ",\n".join("    " + _js(r) for r in e.get("regions", []))
        partes.append("  " + _js(cabeza)[:-1] + ',"regions":[' + ("\n" + regiones if regiones else "") + "]}")
    return "const STATES = [\n" + ",\n".join(partes) + "\n];"


def bloque_elev(elevadores):
    """Arma `const ELEV = [...]` con un elevador por renglón."""
    return "const ELEV = [\n" + ",\n".join("  " + _js(e) for e in elevadores) + "\n];"


def bloque_wxd(clima):
    """Arma `const WXD = {...};` en un solo renglón (es largo, pero es una foto del pronóstico)."""
    return "const WXD = " + _js(clima) + ";"


def con_marcas(nombre, codigo):
    """Envuelve un bloque entre sus marcas de inicio y fin."""
    return f"/*DATOS:{nombre}:INICIO*/{codigo}/*DATOS:{nombre}:FIN*/"


def poner(texto, nombre, codigo):
    """Pone `codigo` en el lugar del bloque `nombre` de una página.

    Sirve tanto para la plantilla (marca sola /*DATOS:X*/) como para una página ya armada
    (entre /*DATOS:X:INICIO*/ y /*DATOS:X:FIN*/). Falla si el lugar no existe o está repetido,
    para no escribir una página rota.
    """
    nuevo = con_marcas(nombre, codigo)
    par = re.compile(r"/\*DATOS:%s:INICIO\*/.*?/\*DATOS:%s:FIN\*/" % (nombre, nombre), re.S)
    sola = "/*DATOS:%s*/" % nombre
    if len(par.findall(texto)) == 1:
        return par.sub(lambda _: nuevo, texto)
    if texto.count(sola) == 1:
        return texto.replace(sola, nuevo)
    raise ValueError(f"la página no tiene un solo lugar para el bloque {nombre}")


def armar(precios, horarios, clima):
    """Escribe app/index.html (desde app/src.html) y actualiza web/index.html. Devuelve True si algo cambió."""
    bloques = {
        "STATES": bloque_states(precios["estados"]),
        "ELEV": bloque_elev(horarios["elevadores"]),
        "WXD": bloque_wxd(clima),
    }
    app = archivos.APP_FUENTE.read_text(encoding="utf-8")
    for nombre, codigo in bloques.items():
        app = poner(app, nombre, codigo)
    web = archivos.WEB.read_text(encoding="utf-8")
    web = poner(web, "STATES", bloques["STATES"])
    cambio_app = archivos.escribir_texto(archivos.APP, app)
    cambio_web = archivos.escribir_texto(archivos.WEB, web)
    return cambio_app or cambio_web
