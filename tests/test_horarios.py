"""Pruebas de actualizador/horarios.py con páginas de muestra (el texto de cada sitio, en HTML simple)."""
import copy
import json
import os
import pathlib
import unittest

from actualizador import horarios

# Copia fija de data/horarios.json del 28 de diciembre. No se usa el archivo de data/ porque el actualizador
# lo cambia solo, y las pruebas empezarían a fallar (y con ellas, la actualización entera).
DATOS = json.loads((pathlib.Path(__file__).parent / "muestras" / "horarios_base.json").read_text(encoding="utf-8"))

# Textos como se leían el 28 de diciembre de 2026 en cada página.
PAGINAS = {
    "frontiercooperative.com": "<nav><a>Hours</a></nav><h2>Hours</h2>"
                               "<p>Monday - Friday: 8:00 a.m. to 5:00 p.m. Seasonal hours vary.</p>",
    "albion-cah": "<h3>Operational Hours YELLOW CORN</h3><ul><li><strong>Monday</strong> 8:00am-4:30pm</li>"
                  "<li>Tuesday 8:00am-4:30pm</li><li>Wednesday 8:00am-4:30pm</li><li>Thursday 8:00am-4:30am</li>"
                  "<li>Friday Closed</li><li>Saturday Closed</li><li>Sunday Closed</li></ul>"
                  "<h3>Operational Hours YELLOW SOYBEANS</h3><ul><li>Monday 9:00am-1pm</li></ul>",
    "blair-ssna": "<p>Truck Dump Hours:</p><p>Monday: 6am - 6pm</p><p>Tuesday: 6am - 6pm</p>"
                  "<p>Office Hours</p><p>Monday through Friday: 8:00am - 4:30pm</p>",
    "central-city": "<h4>Grain Receiving Hours</h4><p>8:00 AM - 4:00 PM, Monday through Friday and are subject to change</p>"
                    "<h4>Distiller Load Out Hours</h4><p>Dry - 7:00 AM - 7:00 PM, Monday through Friday</p>",
    "wood-river": "<h4>Grain Receiving Hours</h4><p>7:00 AM to 4:00 PM, Monday through Friday and are subject to change</p>",
}


def bajar(url):
    """Devuelve la página de muestra que corresponde a `url`."""
    for clave, html in PAGINAS.items():
        if clave in url:
            return html
    raise horarios.red.ErrorDeRed("página no incluida en la prueba")


class Lineas(unittest.TestCase):
    def test_frases(self):
        self.assertEqual(horarios.leer_linea("Mon-Fri 8am-5pm", []), ([1, 2, 3, 4, 5], [480, 1020]))
        self.assertEqual(horarios.leer_linea("Tues & Sat 9am-noon", []), ([2, 6], [540, 720]))
        self.assertEqual(horarios.leer_linea("Sunday Closed", []), ([0], None))
        self.assertIsNone(horarios.leer_linea("Monthly meeting at 7pm", []))

    def test_dia_y_horas_en_parrafos_separados(self):
        """Así venía la página de Cargill Albion el 29 de diciembre de 2026."""
        pagina = "<h6>Operational Hours YELLOW CORN</h6>" + "".join(
            f"<div><p>{d}</p><p>{h}</p></div>" for d, h in [
                ("Monday", "8:00am-4:30pm"), ("Tuesday", "8:00am-4:30pm"), ("Wednesday", "8:00am-4:30pm"),
                ("Thursday", "8:00am-4:30am"), ("Friday", "Closed"), ("Saturday", "Closed"), ("Sunday", "Closed")])
        semana = horarios.leer_horario(horarios.a_lineas(pagina), horarios.FUENTES["car-alb"]["marca"], [])
        self.assertEqual(semana, {1: [480, 990], 2: [480, 990], 3: [480, 990], 4: [480, 990], 5: None, 6: None, 0: None})

    def test_error_am_pm_se_corrige_y_se_anota(self):
        notas = []
        self.assertEqual(horarios.leer_linea("Thursday 8:00am-4:30am", notas), ([4], [480, 990]))
        self.assertEqual(len(notas), 1)


class Actualizar(unittest.TestCase):
    def setUp(self):
        os.environ["KW_AHORA"] = "2026-12-29T10:13:00-06:00"
        self.datos = copy.deepcopy(DATOS)

    def tearDown(self):
        os.environ.pop("KW_AHORA", None)

    def elev(self, ident):
        return next(e for e in self.datos["elevadores"] if e["id"] == ident)

    def test_lee_igual_que_lo_revisado_a_mano(self):
        antes = copy.deepcopy(DATOS)
        cambio, notas = horarios.actualizar(self.datos, bajar=bajar)
        self.assertTrue(cambio)  # cambia la fecha de revisión
        for ident in horarios.FUENTES:
            self.assertTrue(notas[ident]["ok"], (ident, notas[ident]))
            a = next(e for e in antes["elevadores"] if e["id"] == ident)
            self.assertEqual(self.elev(ident).get("hrs"), a.get("hrs"), ident)
            self.assertEqual(self.elev(ident).get("dates"), a.get("dates"), ident)
            self.assertEqual(self.elev(ident)["checked"], "2026-12-29")

    def test_adm_columbus_no_se_toca(self):
        antes = copy.deepcopy(self.elev("adm-col"))
        horarios.actualizar(self.datos, bajar=bajar)
        self.assertEqual(self.elev("adm-col"), antes)

    def test_pagina_cambiada_deja_el_horario_anterior(self):
        antes = copy.deepcopy(self.elev("gp-cc"))
        cambio, notas = horarios.actualizar(self.datos, bajar=lambda url: "<p>Página nueva sin horario</p>")
        self.assertFalse(notas["gp-cc"]["ok"])
        self.assertEqual(self.elev("gp-cc"), antes)


if __name__ == "__main__":
    unittest.main()
