"""Prueba de una corrida completa (python3 -m actualizador todo) sin internet.

Simula que todas las fuentes fallan y revisa lo más importante: los datos quedan como estaban,
las páginas se arman igual y data/estado.json anota cada falla. Trabaja en una copia temporal
del repo para no tocar los archivos de verdad.
"""
import json
import pathlib
import shutil
import tempfile
import unittest
from unittest import mock

from actualizador import __main__ as principal, archivos, red

RAIZ = pathlib.Path(__file__).parent.parent


class CorridaSinInternet(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        for carpeta in ("data", "app", "web"):
            shutil.copytree(RAIZ / carpeta, self.tmp / carpeta)
        rutas = {"DATA": "data", "PRECIOS": "data/precios.json", "HORARIOS": "data/horarios.json",
                 "CLIMA": "data/clima.json", "ESTADO": "data/estado.json", "PUNTOS_NWS": "data/nws_puntos.json",
                 "WEB": "web/index.html", "APP_FUENTE": "app/src.html", "APP": "app/index.html"}
        self.parches = [mock.patch.object(archivos, k, self.tmp / v) for k, v in rutas.items()]

        def sin_red(*a, **k):
            raise red.ErrorDeRed("sin internet (prueba)")
        self.parches.append(mock.patch.object(red, "bajar", sin_red))
        for p in self.parches:
            p.start()

    def tearDown(self):
        for p in self.parches:
            p.stop()
        shutil.rmtree(self.tmp)

    def test_todo_falla_y_nada_se_pierde(self):
        antes = {n: (self.tmp / "data" / n).read_text() for n in ("precios.json", "horarios.json", "clima.json")}
        with mock.patch("builtins.print"):
            self.assertEqual(principal.main(["x", "todo"]), 0)
        for n, texto in antes.items():
            self.assertEqual(json.loads((self.tmp / "data" / n).read_text()), json.loads(texto), n)
        estado = json.loads((self.tmp / "data" / "estado.json").read_text())
        self.assertFalse(estado["precios"]["detalle"]["NE"]["ok"])
        self.assertFalse(estado["clima"]["detalle"]["columbus"]["ok"])
        self.assertFalse(estado["horarios"]["detalle"]["gp-cc"]["ok"])
        self.assertIn("/*DATOS:WXD:INICIO*/", (self.tmp / "app" / "index.html").read_text())


if __name__ == "__main__":
    unittest.main()
