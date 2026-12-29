"""Horarios de los elevadores: los lee de la página de cada empresa y actualiza data/horarios.json.

Qué hace:
  Para cada elevador que tiene una página con horario fijo (ver FUENTES), baja la página, busca la
  sección del horario y la convierte al formato de la app.
Para qué:
  Que la app muestre "abierto / cerrado" con el horario que la empresa publica hoy, sin que nadie
  lo copie a mano.
Cómo:
  1. Baja la página (respetando su robots.txt, ver red.py) y la convierte en líneas de texto simple.
  2. Busca la línea "marca" de ese elevador (por ejemplo "Grain Receiving Hours") y lee las líneas
     que siguen hasta el próximo título.
  3. Entiende frases como:
        "Monday - Friday: 8:00 a.m. to 5:00 p.m."
        "7:00 AM to 4:00 PM, Monday through Friday"
        "Monday 8:00am-4:30pm" / "Friday Closed"
  4. Revisa que tenga sentido (hora de cierre después de la de apertura, al menos un día abierto).
     Si no entiende la página, NO toca ese elevador: se queda con el último horario bueno.

Formato en la app (bloque ELEV):
  hrs   = 7 casillas, domingo a sábado; cada una [abre, cierra] en minutos desde medianoche, o null (cerrado).
  dates = {"2026-12-28": [abre, cierra] o null}, para elevadores que publican horario por semana.
  checked = fecha en que se revisó con éxito.

Limitación conocida: ADM Columbus (admadvantage.com) rechaza programas automáticos, así que su
horario se sigue revisando a mano (o con la rutina de Claude mientras exista).
"""
import datetime as dt
import html
import re

from . import red, reloj

# Elevadores que se pueden leer solos.
#   marca: expresión que debe coincidir con la línea completa que abre la sección del horario.
#   modo:  "semana" = horario fijo de cada día (hrs); "fechas" = horario de esta semana (dates).
# La dirección se toma del campo "url" del elevador en data/horarios.json.
FUENTES = {
    "fc-col": {"marca": r"hours:?", "modo": "semana"},
    "fc-sch": {"marca": r"hours:?", "modo": "semana"},
    "car-alb": {"marca": r"operational hours yellow corn:?", "modo": "semana"},
    "car-bla": {"marca": r"truck dump hours:?", "modo": "fechas"},
    "gp-cc": {"marca": r"grain receiving hours:?", "modo": "semana"},
    "gp-wr": {"marca": r"grain receiving hours:?", "modo": "semana"},
}

# Nombres de días en inglés -> posición en hrs (0 = domingo, como en la app).
DIAS = {"sun": 0, "mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5, "sat": 6}
# Solo nombres completos o abreviaturas comunes, para no confundir "monthly" con lunes.
_DIA = r"(sun|mon|tue|wed|thu|fri|sat)(?:day|s|sday|nesday|r|rs|rsday|urday)?\b\.?"
_RANGO_DIAS = re.compile(_DIA + r"\s*(?:-|–|—|through|thru|to)\s*" + _DIA, re.I)
_UN_DIA = re.compile(r"\b" + _DIA, re.I)
_HORA = re.compile(r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s*m\b\.?|\b(noon|midnight)\b", re.I)
_SOLO_DIA = re.compile(_DIA + r"\s*:?", re.I)          # un renglón que es solo el nombre de un día
_TITULO = re.compile(r"[A-Za-z /&]*\bhours\b:?", re.I)  # una línea que es solo un título "... Hours"
MAX_LINEAS = 12  # cuántas líneas leer después de la marca como máximo


def _sin_bloques(pagina):
    """Quita los bloques <script>, <style> y <noscript> completos (lo que no se ve en la página).

    Hace lo mismo que la expresión <(script|style|noscript)\\b.*?</\\1>, pero recuerda qué etiquetas ya
    no tienen cierre: con miles de "<script" sin cerrar, la expresión sola recorrería la página entera
    una vez por cada uno y podría tardar horas.
    """
    partes, hasta, sin_cierre = [], 0, set()
    for m in re.finditer(r"(?i)<(script|style|noscript)\b", pagina):
        etiqueta = m.group(1).lower()
        if m.start() < hasta or etiqueta in sin_cierre:
            continue
        cierre = re.compile(f"</{etiqueta}>", re.I).search(pagina, m.end())
        if not cierre:
            sin_cierre.add(etiqueta)
            continue
        partes += [pagina[hasta:m.start()], " "]
        hasta = cierre.end()
    partes.append(pagina[hasta:])
    return "".join(partes)


def _cambiar_etiquetas(patron, nuevo, texto):
    """re.sub de etiquetas solo hasta el último ">": después de él no puede haber ninguna completa.

    Así un texto con miles de "<" sin cerrar se recorre una sola vez.
    """
    corte = texto.rfind(">") + 1
    return re.sub(patron, nuevo, texto[:corte]) + texto[corte:]


def a_lineas(pagina):
    """Convierte el HTML de una página en una lista de líneas de texto limpio (sin etiquetas ni scripts)."""
    s = _sin_bloques(pagina)
    s = _cambiar_etiquetas(r"(?i)<br\s*/?>|</?(p|div|li|ul|ol|h[1-6]|tr|td|th|section|article|dt|dd|header|footer|nav)\b[^>]*>", "\n", s)
    s = _cambiar_etiquetas(r"<[^>]+>", " ", s)
    s = html.unescape(s).replace("\xa0", " ")
    return [re.sub(r"\s+", " ", x).strip() for x in s.split("\n") if x.strip()]


def minutos(m):
    """Convierte una hora encontrada por _HORA ("8:00 a.m.", "4pm", "noon") en minutos desde medianoche."""
    if m.group(4):
        return 720 if m.group(4).lower() == "noon" else 1440
    h, mi, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3).lower()
    if h > 12 or mi > 59:
        raise ValueError(f"hora rara: {m.group(0)}")
    return (h % 12) * 60 + mi + (720 if ap == "p" else 0)


def dias_de(linea):
    """Devuelve las posiciones de día (0-6) que nombra una línea: "Monday - Friday" -> [1, 2, 3, 4, 5]."""
    dias = []
    for m in _RANGO_DIAS.finditer(linea):
        a, b = DIAS[m.group(1).lower()], DIAS[m.group(2).lower()]
        k = a
        while True:
            dias.append(k)
            if k == b:
                break
            k = (k + 1) % 7
    resto = _RANGO_DIAS.sub(" ", linea)
    dias += [DIAS[m.group(1).lower()] for m in _UN_DIA.finditer(resto)]
    return sorted(set(dias))


def leer_linea(linea, notas):
    """Lee una línea de horario. Devuelve (días, [abre, cierra] o None si dice cerrado) o None si no es horario.

    Si la hora de cierre sale antes de la de apertura y se arregla cambiando am por pm
    (por ejemplo "8:00am-4:30am", un error de escritura que se ve en una página), la corrige y lo anota.
    """
    dias = dias_de(linea)
    if not dias:
        return None
    if re.search(r"\bclosed\b", linea, re.I) and not _HORA.search(linea):
        return dias, None
    if re.search(r"24\s*hours", linea, re.I):
        return dias, [0, 1440]
    horas = [minutos(m) for m in _HORA.finditer(linea)]
    if len(horas) < 2:
        return None
    abre, cierra = horas[0], horas[1]
    if cierra <= abre and cierra < 720 and cierra + 720 > abre:
        notas.append(f"se corrigió '{linea}' (cierre am -> pm)")
        cierra += 720
    if not (0 <= abre < cierra <= 1440):
        raise ValueError(f"horario sin sentido: {linea}")
    return dias, [abre, cierra]


def unir_dia_y_hora(lineas):
    """Junta "Monday" con el renglón siguiente cuando ese trae las horas o "Closed".

    Algunas páginas (Cargill Albion) ponen el día y sus horas en párrafos separados.
    """
    out = []
    for linea in lineas:
        if out and _SOLO_DIA.fullmatch(out[-1]) and (_HORA.search(linea) or re.fullmatch(r"closed\.?", linea, re.I)) and not dias_de(linea):
            out[-1] += " " + linea
        else:
            out.append(linea)
    return out


def secciones(lineas, marca):
    """Devuelve, una por una, las secciones que empiezan en una línea que coincide con `marca`.

    Cada sección son las líneas que siguen a la marca, hasta el próximo título o MAX_LINEAS.
    Puede haber varias (por ejemplo, un menú que también dice "Hours"): se prueban en orden.
    """
    patron = re.compile(marca, re.I)
    lineas = unir_dia_y_hora(lineas)
    for i, linea in enumerate(lineas):
        if patron.fullmatch(linea):
            seccion = []
            for siguiente in lineas[i + 1:i + 1 + MAX_LINEAS]:
                if _TITULO.fullmatch(siguiente):
                    break  # empieza otra sección (p. ej. "Administration Hours")
                seccion.append(siguiente)
            yield seccion


def leer_horario(lineas, marca, notas):
    """Lee la primera sección de horario que tenga días abiertos y devuelve {día 0-6: [abre, cierra] o None}."""
    vistas = 0
    for seccion in secciones(lineas, marca):
        vistas += 1
        semana, avisos = {}, []
        for linea in seccion:
            r = leer_linea(linea, avisos)
            if r:
                for d in r[0]:
                    semana.setdefault(d, r[1])  # si un día sale dos veces, vale la primera
        if any(v for v in semana.values()):
            notas += avisos
            return semana
    if not vistas:
        raise ValueError("no se encontró la sección del horario en la página")
    raise ValueError("la sección del horario no trae ningún día abierto que se entienda")


def fechas_de_la_semana(semana, hoy):
    """Pasa {día: horario} a {fecha: horario} usando la semana (lunes a domingo) que contiene `hoy`."""
    lunes = hoy - dt.timedelta(days=hoy.weekday())
    out = {}
    for d, s in semana.items():
        fecha = lunes + dt.timedelta(days=(d - 1) % 7)  # d=1 lunes ... d=0 domingo (al final de la semana)
        out[fecha.isoformat()] = s
    return dict(sorted(out.items()))


def actualizar(datos, bajar=None):
    """Actualiza en su lugar data/horarios.json ({"elevadores": [...]}).

    bajar: función que recibe una URL y devuelve el HTML (se cambia en las pruebas).
    Devuelve (cambió, notas por elevador). Un elevador que falla queda como estaba.
    """
    bajar = bajar or red.bajar_texto
    hoy = reloj.hoy()
    hoy_fecha = dt.date.fromisoformat(hoy)
    cambio, notas = False, {}
    for e in datos.get("elevadores", []):
        fuente = FUENTES.get(e.get("id"))
        if not fuente:
            continue
        avisos = []
        try:
            semana = leer_horario(a_lineas(bajar(e["url"])), fuente["marca"], avisos)
            antes = (e.get("hrs"), e.get("dates"))
            # Un elevador usa hrs o dates, nunca los dos (la app mira primero dates).
            if fuente["modo"] == "fechas":
                e["dates"] = fechas_de_la_semana(semana, hoy_fecha)
                e.pop("hrs", None)
            else:
                e["hrs"] = [semana.get(d) for d in range(7)]
                e.pop("dates", None)
            if (e.get("hrs"), e.get("dates")) != antes or e.get("checked") != hoy:
                cambio = True
            e["checked"] = hoy
            notas[e["id"]] = {"ok": True, "mensaje": "; ".join(avisos) or "leído"}
        except (red.ErrorDeRed, ValueError, KeyError) as err:
            notas[e["id"]] = {"ok": False, "mensaje": str(err)[:300]}
    return cambio, notas
