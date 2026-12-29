"""Pruebas de actualizador/precios.py con textos de muestra.

Las muestras (tests/muestras/reporte_*.txt) imitan la salida de `pdftotext -layout` de los reportes
del USDA, armadas a partir de los PDF del 28 de diciembre de 2026 (Nebraska, Iowa e Illinois).
No son copias exactas del PDF: si el USDA cambia el formato, estas pruebas no lo van a detectar;
para eso está data/estado.json, que anota cada estado que no se pudo leer.
"""
import copy
import json
import pathlib
import unittest

from actualizador import precios

AQUI = pathlib.Path(__file__).parent
# Copia fija de data/precios.json del 28 de diciembre (el archivo de data/ cambia solo cada día).
DATOS = json.loads((AQUI / "muestras" / "precios_base.json").read_text(encoding="utf-8"))


def muestra(nombre):
    """Lee una muestra de reporte."""
    return (AQUI / "muestras" / nombre).read_text(encoding="utf-8")


def estado(code):
    """Copia del estado `code` guardado en data/precios.json."""
    return copy.deepcopy(next(e for e in DATOS["estados"] if e["code"] == code))


class LeerReporte(unittest.TestCase):
    def test_nebraska_regiones_y_cifras(self):
        r = precios.leer_reporte(muestra("reporte_ne.txt"))
        self.assertEqual(r["fecha"], "2026-12-28")
        self.assertEqual(r["mes"], "H")
        nombres = [x[0] for x in r["regiones"]]
        self.assertEqual(nombres, ["Northwest", "Southwest", "Central", "Northeast", "South", "East", "Southeast"])
        self.assertEqual(r["regiones"][0], ("Northwest", 4.215, 4.625, -16, 25, 4.4675))
        # La fila de entrega "Jan" de East y la sección orgánica no se toman.
        self.assertEqual(r["regiones"][5], ("East", 3.925, 4.095, -45, -28, 4.02))

    def test_no_mezcla_soya(self):
        r = precios.leer_reporte(muestra("reporte_ne.txt"))
        self.assertTrue(all(x[2] < 5 for x in r["regiones"]))

    def test_iowa_promedio_y_sin_terminales(self):
        r = precios.leer_reporte(muestra("reporte_ia.txt"))
        self.assertEqual(r["promedio"], 4.08)
        self.assertEqual([x[0] for x in r["regiones"]], ["Northwest", "North Central"])

    def test_illinois_promedio_en_dos_lineas_y_base_sola(self):
        r = precios.leer_reporte(muestra("reporte_il.txt"))
        self.assertEqual(r["promedio"], 4.16)
        self.assertEqual(r["regiones"], [("Northern", 4.19, 4.29, -25, -15, 4.24), ("Wabash", 4.26, 4.26, -18, -18, 4.26)])
        self.assertEqual(r["mes"], "H")


class RevisarYAplicar(unittest.TestCase):
    def test_reporte_bueno_pasa_y_mantiene_espanol(self):
        e = estado("NE")
        e["date"] = "2026-12-24"
        r = precios.leer_reporte(muestra("reporte_ne.txt"))
        self.assertEqual(precios.revisar(e, r), [])
        nuevo = precios.aplicar(e, r)
        self.assertEqual(nuevo["regions"][0][:2], ["Noroeste", "Northwest"])
        self.assertEqual(nuevo["date"], "2026-12-28")
        self.assertEqual(nuevo["home"], "East")

    def test_salto_grande_se_rechaza(self):
        e = estado("NE")
        e["regions"][0][6] = 3.0  # ayer "valía" $3.00: hoy $4.47 es un salto de casi 50 %
        problemas = precios.revisar(e, precios.leer_reporte(muestra("reporte_ne.txt")))
        self.assertTrue(any("saltó" in p for p in problemas))

    def test_texto_vacio_no_cambia_nada(self):
        e = estado("NE")
        self.assertTrue(precios.revisar(e, precios.leer_reporte("")))

    def test_actualizar_solo_si_la_fecha_es_nueva(self):
        datos = {"estados": [estado("NE")]}
        datos["estados"][0]["date"] = "2026-12-24"
        cambio, notas = precios.actualizar(datos, bajar_pdf=lambda n: muestra("reporte_ne.txt"))
        self.assertTrue(cambio)
        self.assertTrue(notas["NE"]["ok"])
        cambio, notas = precios.actualizar(datos, bajar_pdf=lambda n: muestra("reporte_ne.txt"))
        self.assertFalse(cambio)  # mismo reporte otra vez: nada que hacer

    def test_falla_de_red_deja_lo_anterior(self):
        datos = {"estados": [estado("NE")]}
        antes = copy.deepcopy(datos)

        def falla(numero):
            raise precios.red.ErrorDeRed("sin conexión")
        cambio, notas = precios.actualizar(datos, bajar_pdf=falla)
        self.assertFalse(cambio)
        self.assertFalse(notas["NE"]["ok"])
        self.assertEqual(datos, antes)

    def test_estados_sin_reporte_se_saltan(self):
        datos = {"estados": [estado("MI")]}
        cambio, notas = precios.actualizar(datos, bajar_pdf=lambda n: self.fail("no debía bajar nada"))
        self.assertEqual(notas, {})


if __name__ == "__main__":
    unittest.main()
