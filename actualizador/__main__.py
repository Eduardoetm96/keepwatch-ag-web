"""Punto de entrada: `python3 -m actualizador [precios|clima|horarios|paginas|todo]`.

Qué hace:
  Corre las partes pedidas, guarda lo que salió bien en data/*.json, vuelve a armar las páginas
  y anota en data/estado.json cómo le fue a cada fuente (hora, ok, mensaje).
Para qué:
  Es lo que corre GitHub Actions según el horario de .github/workflows/datos.yml, y también se
  puede correr a mano en cualquier computadora con Python 3.11+ y pdftotext (poppler-utils).
Cómo:
  Cada fuente se maneja por separado: si una falla (sitio caído, formato nuevo), las demás siguen
  y los datos de la que falló se quedan como estaban (la "última copia buena").
  El programa termina con código 0 aunque una fuente falle, para que el workflow guarde lo bueno;
  el detalle de las fallas queda en data/estado.json. Solo termina con error si las páginas no se
  pueden armar (eso sí es un problema del código y conviene que GitHub avise).
"""
import sys

from . import archivos, clima, horarios, paginas, precios, reloj

PARTES = ("precios", "clima", "horarios", "paginas", "todo")


def anotar(estado, fuente, notas):
    """Guarda en estado[fuente] el resultado de cada parte (estado, zona o elevador) y desde cuándo es así.

    "desde" solo cambia cuando el resultado cambia. Así data/estado.json no cambia en cada corrida
    y el workflow no hace un commit cada hora solo para decir "todo igual".
    """
    anterior = estado.get(fuente, {})
    if anterior.get("detalle") == notas and "desde" in anterior:
        return
    estado[fuente] = {"desde": reloj.iso(reloj.ahora()), "detalle": notas}


def correr(parte):
    """Corre una parte (o todas) y devuelve el código de salida del programa."""
    estado = archivos.leer_json(archivos.ESTADO, {})
    if parte in ("precios", "todo"):
        datos = archivos.leer_json(archivos.PRECIOS)
        try:
            _, notas = precios.actualizar(datos)
        except Exception as e:  # un error inesperado en una fuente no debe frenar a las demás
            notas = {"error": {"ok": False, "mensaje": f"{type(e).__name__}: {e}"[:300]}}
        archivos.escribir_json(archivos.PRECIOS, datos)
        anotar(estado, "precios", notas)
    if parte in ("clima", "todo"):
        datos = archivos.leer_json(archivos.CLIMA)
        puntos = archivos.leer_json(archivos.PUNTOS_NWS, {})
        try:
            _, notas = clima.actualizar(datos, puntos)
        except Exception as e:
            notas = {"error": {"ok": False, "mensaje": f"{type(e).__name__}: {e}"[:300]}}
        archivos.escribir_json(archivos.CLIMA, datos)
        archivos.escribir_json(archivos.PUNTOS_NWS, puntos)
        anotar(estado, "clima", notas)
    if parte in ("horarios", "todo"):
        datos = archivos.leer_json(archivos.HORARIOS)
        try:
            _, notas = horarios.actualizar(datos)
        except Exception as e:
            notas = {"error": {"ok": False, "mensaje": f"{type(e).__name__}: {e}"[:300]}}
        archivos.escribir_json(archivos.HORARIOS, datos)
        anotar(estado, "horarios", notas)
    # Las páginas se arman siempre, con lo que haya en data/.
    paginas.armar(archivos.leer_json(archivos.PRECIOS), archivos.leer_json(archivos.HORARIOS),
                  archivos.leer_json(archivos.CLIMA))
    if parte != "paginas":
        archivos.escribir_json(archivos.ESTADO, estado)
    for fuente in ("precios", "clima", "horarios"):
        if parte in (fuente, "todo"):
            malas = [k for k, v in estado[fuente]["detalle"].items() if not v.get("ok")]
            print(f"{fuente}: {len(estado[fuente]['detalle']) - len(malas)} bien, {len(malas)} con problema"
                  + (f" ({', '.join(malas)})" if malas else ""))
    return 0


def main(argv):
    """Lee la parte pedida de la línea de comandos (por defecto "todo")."""
    parte = argv[1] if len(argv) > 1 else "todo"
    if parte not in PARTES:
        print(f"uso: python3 -m actualizador [{'|'.join(PARTES)}]", file=sys.stderr)
        return 2
    return correr(parte)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
