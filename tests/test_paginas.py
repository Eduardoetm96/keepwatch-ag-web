"""Pruebas de actualizador/paginas.py: los bloques se reemplazan sin tocar lo demás."""
import unittest

from actualizador import paginas


class Poner(unittest.TestCase):
    def test_plantilla_y_pagina_armada(self):
        plantilla = "a\n/*DATOS:WXD*/\nb"
        una = paginas.poner(plantilla, "WXD", "const WXD = 1;")
        self.assertEqual(una, "a\n/*DATOS:WXD:INICIO*/const WXD = 1;/*DATOS:WXD:FIN*/\nb")
        dos = paginas.poner(una, "WXD", "const WXD = 2;")
        self.assertEqual(dos, "a\n/*DATOS:WXD:INICIO*/const WXD = 2;/*DATOS:WXD:FIN*/\nb")

    def test_sin_lugar_falla(self):
        with self.assertRaises(ValueError):
            paginas.poner("nada aquí", "STATES", "x")

    def test_texto_no_puede_cerrar_el_script(self):
        codigo = paginas.bloque_elev([{"id": "x", "name": "</script><b>"}])
        self.assertNotIn("</script>", codigo)

    def test_states_un_renglon_por_region(self):
        codigo = paginas.bloque_states([{"code": "NE", "regions": [["Este", "East", 4, 4.1, -45, -28, 4.02]]}, {"code": "MI", "regions": []}])
        self.assertEqual(codigo, 'const STATES = [\n  {"code":"NE","regions":[\n    ["Este","East",4,4.1,-45,-28,4.02]]},\n  {"code":"MI","regions":[]}\n];')


if __name__ == "__main__":
    unittest.main()
