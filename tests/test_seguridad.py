"""Pruebas de las defensas del actualizador: qué pasa si un sitio manda datos raros o hechos para hacer daño.

No usan internet: las respuestas de los sitios se inventan aquí mismo.
"""
import copy
import io
import json
import os
import pathlib
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

from actualizador import clima, horarios, paginas, precios, red

from tests.test_clima import RESPUESTA

AQUI = pathlib.Path(__file__).parent


class Red(unittest.TestCase):
    def setUp(self):
        red._robots.clear()

    def tearDown(self):
        red._robots.clear()

    def test_redireccion_a_http_se_sigue_por_https(self):
        pedido = urllib.request.Request("https://ejemplo.gov/A.pdf")
        sigue = red._SoloHttps().redirect_request
        nuevo = sigue(pedido, None, 302, "Found", {}, "http://ejemplo.gov:80/a.pdf?x=1")
        self.assertEqual(nuevo.full_url, "https://ejemplo.gov/a.pdf?x=1")
        with self.assertRaises(urllib.error.URLError):
            sigue(pedido, None, 302, "Found", {}, "ftp://ejemplo.gov/a.pdf")

    def test_robots_se_reintenta_si_el_sitio_falla_un_momento(self):
        falla = urllib.error.HTTPError("https://ejemplo.gov/robots.txt", 503, "no", {}, None)
        respuestas = [falla, io.BytesIO(b"User-agent: *\nDisallow: /privado\n")]
        with mock.patch.object(red, "_abrir", side_effect=respuestas), mock.patch.object(red.time, "sleep"):
            self.assertTrue(red.permitido("https://ejemplo.gov/publico"))
            self.assertFalse(red.permitido("https://ejemplo.gov/privado"))

    def test_sitio_caido_no_se_toma_como_permitido_ni_se_espera_de_nuevo(self):
        falla = urllib.error.HTTPError("https://ejemplo.gov/robots.txt", 500, "no", {}, None)
        with mock.patch.object(red, "_abrir", side_effect=falla) as abrir, mock.patch.object(red.time, "sleep"):
            for _ in range(2):
                with self.assertRaises(red.ErrorDeRed):
                    red.permitido("https://ejemplo.gov/x")
        self.assertEqual(abrir.call_count, red.REINTENTOS + 1)

    def test_en_paralelo_respeta_el_orden(self):
        def lento(n):
            time.sleep(0.01 * (5 - n))
            return n * 10
        self.assertEqual(red.en_paralelo(lento, [1, 2, 3, 4, 5]), [10, 20, 30, 40, 50])


class DatosRaros(unittest.TestCase):
    def setUp(self):
        os.environ["KW_AHORA"] = "2026-12-29T08:00:00-06:00"

    def tearDown(self):
        os.environ.pop("KW_AHORA", None)

    def test_texto_de_un_sitio_no_puede_meter_etiquetas_en_la_pagina(self):
        codigo = paginas.bloque_elev([{"id": "x", "name": "<!--<script>"}])
        self.assertNotIn("<", codigo)
        self.assertEqual(json.loads(codigo[codigo.index("["):codigo.rindex("]") + 1])[0]["name"], "<!--<script>")

    def test_temperatura_imposible_deja_la_zona_como_estaba(self):
        for malo in ("inf", "nan", "900"):
            mala = copy.deepcopy(RESPUESTA)
            mala["data"]["temperature"][0] = malo
            datos = {"z": {}}
            cambio, notas = clima.actualizar(datos, pedir=lambda url: mala)
            self.assertFalse(cambio, malo)
            self.assertFalse(notas["columbus"]["ok"], malo)

    def test_probabilidad_y_avisos_se_limpian(self):
        self.assertEqual(clima.probabilidad("9999", ""), 100)
        self.assertEqual(clima.probabilidad("inf", ""), 0)
        avisos = clima.armar_avisos(["<img src=x>Flood Watch", 7, None], "2026-12-29")
        self.assertEqual([a["n"] for a in avisos], ["img srcxFlood Watch", "7"])

    def test_reporte_con_fecha_futura_se_rechaza(self):
        reporte = precios.leer_reporte((AQUI / "muestras" / "reporte_ne.txt").read_text(encoding="utf-8"))
        reporte["fecha"] = "2027-12-28"
        datos = json.loads((AQUI / "muestras" / "precios_base.json").read_text(encoding="utf-8"))
        ne = next(e for e in datos["estados"] if e["code"] == "NE")
        self.assertTrue(any("futuro" in p for p in precios.revisar(ne, reporte)))

    def test_un_reporte_ilegible_no_frena_los_demas_estados(self):
        datos = json.loads((AQUI / "muestras" / "precios_base.json").read_text(encoding="utf-8"))
        def falla(numero):
            raise ValueError("fecha imposible")
        cambio, notas = precios.actualizar(datos, bajar_pdf=falla)
        self.assertFalse(cambio)
        self.assertEqual(sorted(notas), sorted(e["code"] for e in datos["estados"] if e.get("ams")))

    def test_pagina_rota_a_proposito_se_lee_rapido(self):
        antes = time.perf_counter()
        horarios.a_lineas("<script " * 20000 + "<p " * 20000 + "<" * 100000)
        self.assertLess(time.perf_counter() - antes, 2)


if __name__ == "__main__":
    unittest.main()
