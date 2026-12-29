"""Precios del maíz: lee los reportes diarios del USDA y actualiza data/precios.json.

Qué hace:
  Para cada estado de data/precios.json que tiene número de reporte (campo "ams"), baja el PDF
  https://www.ams.usda.gov/mnreports/AMS_<número>.pdf, lo convierte a texto y saca, para el
  maíz amarillo #2 en elevadores del campo ("Country Elevators") con entrega actual ("Current"),
  el rango de precio, el rango de base y el promedio de cada región.
Para qué:
  Que la web y la app muestren los precios del día sin que nadie (ni Claude) los copie a mano.
Cómo:
  1. pdftotext -layout (programa poppler-utils) deja el PDF como texto con las columnas alineadas.
  2. leer_reporte() recorre ese texto línea por línea y reconoce las filas de la tabla con una
     expresión regular (FILA). Todos los estados usan el mismo formato del USDA ("POS Grain Report").
  3. revisar() descarta cifras raras: fecha en el futuro, precio fuera de $2-$10, mínimo mayor que máximo,
     promedio fuera del rango, o un salto de más de 10 % contra el día anterior.
  4. Solo se cambia un estado si el reporte trae una fecha más nueva que la guardada. Si algo falla,
     el estado se queda con sus últimas cifras buenas y el problema queda anotado en data/estado.json.

Formato de cada estado (el mismo bloque STATES que usan las páginas):
  code, es, en, ams, title, date (fecha del reporte), month (letra del futuro: H, K, N, U, Z),
  home (región preseleccionada), avg [español, inglés, $] solo si el reporte da un promedio,
  regions: [español, inglés, precio bajo $, precio alto $, base baja ¢, base alta ¢, promedio $].
"""
import datetime as dt
import re
import subprocess
import tempfile

from . import red, reloj

URL_REPORTE = "https://www.ams.usda.gov/mnreports/AMS_{}.pdf"
LETRAS_FUTURO = "FGHJKMNQUVXZ"   # letras de meses de los contratos de futuros
SALTO_MAXIMO = 0.10              # 10 %: un cambio mayor se considera sospechoso y no se escribe
LINEA_MAXIMA = 300               # una fila real del reporte tiene menos de 200 letras; las más largas se saltan

# Nombres de regiones en español. Si el USDA trae una región nueva, se agrega con este nombre.
ESPANOL = {
    "north": "Norte", "south": "Sur", "east": "Este", "west": "Oeste", "central": "Centro",
    "northwest": "Noroeste", "northeast": "Noreste", "southwest": "Suroeste", "southeast": "Sureste",
    "north central": "Centro norte", "south central": "Centro sur", "east central": "Centro este",
    "west central": "Centro oeste", "wabash": "Wabash", "little egypt": "Little Egypt (sur)",
}

_NUM = r"-?\d*\.?\d+"
_CAMBIO = r"(?:UNCH|(?:UP|DN)\s*\d*\.?\d+)(?:\s*-\s*(?:UNCH|(?:UP|DN)\s*\d*\.?\d+))?"
# Una fila de la tabla, por ejemplo:
#   Northwest   Bid   -16.00H to 25.00H   UNCH   4.2150-4.6250   DN 0.0950   4.4675   3.9508   DLVD-T   Current
# Columnas: región, tipo, base (¢), cambio de base, precio ($), cambio de precio, promedio, hace un año, flete, entrega.
FILA = re.compile(
    rf"^\s*(?P<region>[A-Za-z][A-Za-z .()'/&-]*?)\s+Bid\s+"
    rf"(?P<b1>{_NUM})(?P<mes>[A-Z])(?:\s+to\s+(?P<b2>{_NUM})[A-Z])?\s+"
    rf"{_CAMBIO}\s+"
    rf"(?P<p1>\d+\.\d+)(?:\s*-\s*(?P<p2>\d+\.\d+))?\s+"
    rf"{_CAMBIO}\s+"
    rf"(?P<prom>\d+\.\d+)\s+"
    rf"(?P<resto>.*?)\s*$"
)
FECHA = re.compile(r"Grain Report for\s+(\d{1,2})/(\d{1,2})/(\d{4})")
# Promedio que algunos reportes dan arriba, por ejemplo:
#   Iowa:     "State Average Price: Corn -- $4.08 (-.29H) Down 8 cents"
#   Illinois: "Country Elevator-Central Illinois Average Price:\nCorn: 4.16 (-21H)"
PROMEDIO = re.compile(r"Average Price:\s*Corn\s*(?:--|:)\s*\$?\s*(\d+\.\d+)", re.I)


def pdf_a_texto(pdf):
    """Convierte los bytes de un PDF en texto con pdftotext -layout (mantiene las columnas)."""
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(pdf)
        f.flush()
        salida = subprocess.run(["pdftotext", "-layout", f.name, "-"],
                                capture_output=True, timeout=60, check=True)
    return salida.stdout.decode("utf-8", "replace")


def _clave(nombre):
    """Nombre de región normalizado para comparar: minúsculas, sin paréntesis ni espacios dobles.

    "Little Egypt (south)" y "Little Egypt" dan lo mismo: "little egypt".
    """
    nombre = re.sub(r"\(.*?\)", "", nombre)
    return re.sub(r"\s+", " ", nombre).strip().lower()


def leer_reporte(texto):
    """Saca del texto de un reporte del USDA la fecha, la letra del futuro, las regiones y el promedio.

    Devuelve un diccionario:
      fecha "AAAA-MM-DD" (o None), mes "H" (o None), promedio (float o None),
      regiones: lista de (nombre en inglés, bajo, alto, base baja, base alta, promedio), en el orden del reporte.
    Solo toma la sección "US #2 Yellow Corn", subsección "Country Elevators", filas con entrega "Current",
    y la primera fila de cada región.
    """
    fecha = None
    m = FECHA.search(texto)
    if m:
        mes_, dia, anio = (int(x) for x in m.groups())
        fecha = dt.date(anio, mes_, dia).isoformat()
    m = PROMEDIO.search(texto)
    promedio = float(m.group(1)) if m else None

    regiones, vistas, letras = [], set(), set()
    en_maiz = False      # ¿estamos dentro de la tabla del maíz amarillo #2?
    en_campo = False     # ¿dentro de ella, en la parte de elevadores del campo?
    for linea in texto.splitlines():
        s = linea.strip()
        # Encabezado de producto: "US #2 Yellow Corn (Bulk)", "US #1 Yellow Soybeans (Bulk)", ...
        if re.match(r"US\s*#\s*\d", s) or re.search(r"\(Bulk\)|\(Bagged\)", s):
            en_maiz = bool(re.search(r"Yellow\s+Corn", s, re.I))
            en_campo = False
            continue
        # Subencabezado: "Country Elevators - Conventional", "Terminal Elevators - ...", "Processors - ..."
        if re.match(r"[A-Z][A-Za-z/ ]+\s+-\s+[A-Z][A-Za-z ]+$", s) and "Bid" not in s:
            en_campo = s.lower().startswith("country elevator") and "organic" not in s.lower()
            continue
        if not (en_maiz and en_campo) or len(linea) > LINEA_MAXIMA:
            continue
        f = FILA.match(linea)
        if not f:
            continue
        if not f.group("resto").split() or f.group("resto").split()[-1].lower() != "current":
            continue  # entregas a futuro (Jan, Feb, New Crop...) no se usan
        nombre = re.sub(r"\s+", " ", f.group("region")).strip()
        if _clave(nombre) in vistas:
            continue
        b1 = float(f.group("b1"))
        b2 = float(f.group("b2")) if f.group("b2") is not None else b1
        p1 = float(f.group("p1"))
        p2 = float(f.group("p2")) if f.group("p2") is not None else p1
        vistas.add(_clave(nombre))
        letras.add(f.group("mes"))
        regiones.append((nombre, p1, p2, round(b1), round(b2), float(f.group("prom"))))
    mes = letras.pop() if len(letras) == 1 else None
    return {"fecha": fecha, "mes": mes, "promedio": promedio, "regiones": regiones}


def revisar(estado, reporte):
    """Revisa que las cifras de un reporte sean creíbles comparadas con las guardadas del estado.

    Devuelve una lista de problemas (vacía si todo está bien). Un solo problema basta para no
    escribir ese estado: es preferible mostrar el precio de ayer que uno equivocado.
    """
    problemas = []
    if not reporte["fecha"]:
        problemas.append("el reporte no trae fecha")
    elif reporte["fecha"] > reloj.hoy():
        # Si se guardara, los reportes de verdad de después parecerían viejos y no entrarían.
        problemas.append(f"la fecha del reporte está en el futuro ({reporte['fecha']})")
    if not reporte["regiones"]:
        problemas.append("no se encontraron filas de maíz en elevadores del campo")
    if reporte["mes"] is None or reporte["mes"] not in LETRAS_FUTURO:
        problemas.append("no se pudo leer la letra del futuro (o hay más de una)")
    anteriores = {_clave(r[1]): r for r in estado.get("regions", [])}
    for nombre, bajo, alto, b1, b2, prom in reporte["regiones"]:
        if not (2 <= bajo <= alto <= 10):
            problemas.append(f"{nombre}: precio fuera de rango ({bajo}-{alto})")
        if not (bajo - 0.005 <= prom <= alto + 0.005):
            problemas.append(f"{nombre}: promedio {prom} fuera del rango {bajo}-{alto}")
        if not (-300 <= b1 <= b2 <= 300):
            problemas.append(f"{nombre}: base rara ({b1} a {b2})")
        antes = anteriores.get(_clave(nombre))
        if antes and antes[6] and abs(prom / antes[6] - 1) > SALTO_MAXIMO:
            problemas.append(f"{nombre}: el promedio saltó más de 10 % ({antes[6]} a {prom})")
    if reporte["promedio"] is not None and not (2 <= reporte["promedio"] <= 10):
        problemas.append(f"promedio del estado fuera de rango ({reporte['promedio']})")
    return problemas


def aplicar(estado, reporte):
    """Devuelve una copia del estado con las cifras del reporte (ya revisado).

    Mantiene el orden y los nombres en español de las regiones que ya existían, agrega al final
    las regiones nuevas y quita las que el reporte de hoy ya no trae (no se mezclan días distintos).
    """
    nuevo = dict(estado)
    por_clave = {_clave(r[0]): r for r in reporte["regiones"]}
    regiones = []
    for r in estado.get("regions", []):
        dato = por_clave.pop(_clave(r[1]), None)
        if dato:
            regiones.append([r[0], r[1], *_cifras(dato)])
    for clave, dato in por_clave.items():
        regiones.append([ESPANOL.get(clave, dato[0]), dato[0], *_cifras(dato)])
    nuevo["regions"] = regiones
    nuevo["date"] = reporte["fecha"]
    nuevo["month"] = reporte["mes"]
    if "avg" in estado:
        if reporte["promedio"] is not None:
            nuevo["avg"] = [estado["avg"][0], estado["avg"][1], reporte["promedio"]]
        else:
            del nuevo["avg"]  # el reporte de hoy no da promedio: no se muestra el viejo
    if nuevo.get("home") and not any(r[1] == nuevo["home"] for r in regiones):
        nuevo.pop("home")  # la región preseleccionada ya no viene en el reporte
    return nuevo


def _cifras(dato):
    """Las cinco cifras de una región en el orden de las páginas: bajo, alto, base baja, base alta, promedio."""
    _, bajo, alto, b1, b2, prom = dato
    return [round(bajo, 4), round(alto, 4), b1, b2, round(prom, 4)]


def actualizar(datos, bajar_pdf=None):
    """Actualiza en su lugar la lista de estados de data/precios.json.

    datos: el contenido de data/precios.json ({"estados": [...]}).
    bajar_pdf: función que recibe el número de reporte y devuelve el texto (se cambia en las pruebas).
    Devuelve (cambió, notas): cambió es True si algún estado tiene cifras nuevas;
    notas es un diccionario por estado con lo que pasó, para data/estado.json.
    """
    if bajar_pdf is None:
        bajar_pdf = lambda numero: pdf_a_texto(red.bajar(URL_REPORTE.format(numero), aceptar="application/pdf", sin_cache=True))
    def una(estado):
        """Baja y lee el reporte de un estado. Devuelve (reporte, None) o (None, motivo por el que falló)."""
        try:
            return leer_reporte(bajar_pdf(estado["ams"])), None
        except (red.ErrorDeRed, subprocess.SubprocessError, OSError, ValueError) as e:
            return None, f"no se pudo leer el reporte: {e}"[:400]

    # Michigan y Wisconsin no tienen reporte diario (no tienen "ams").
    pendientes = [(i, e) for i, e in enumerate(datos["estados"]) if e.get("ams")]
    # Los reportes se bajan de a cuatro; las cifras se revisan y aplican después, una por una y en orden.
    leidos = red.en_paralelo(una, [e for _, e in pendientes])
    cambio, notas = False, {}
    for (i, estado), (reporte, problema) in zip(pendientes, leidos):
        if problema:
            notas[estado["code"]] = {"ok": False, "mensaje": problema}
            continue
        if reporte["fecha"] and estado.get("date") and reporte["fecha"] <= estado["date"]:
            notas[estado["code"]] = {"ok": True, "mensaje": f"sin reporte nuevo (el último es del {estado['date']})"}
            continue
        problemas = revisar(estado, reporte)
        if problemas:
            notas[estado["code"]] = {"ok": False, "mensaje": "; ".join(problemas)[:400]}
            continue
        datos["estados"][i] = aplicar(estado, reporte)
        cambio = True
        notas[estado["code"]] = {"ok": True, "mensaje": f"reporte del {reporte['fecha']}, {len(reporte['regiones'])} regiones"}
    return cambio, notas
