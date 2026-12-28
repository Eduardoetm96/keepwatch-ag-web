"""Pruebas de actualizador/clima.py con respuestas de muestra del NWS (formato de api.weather.gov)."""
import os
import unittest

from actualizador import clima


def periodo(inicio, de_dia, temp, cielo, viento="5 to 10 mph", direccion="NW", pop=None):
    """Un periodo de 12 horas como los de /gridpoints/.../forecast."""
    return {"startTime": inicio, "isDaytime": de_dia, "temperature": temp, "shortForecast": cielo,
            "windSpeed": viento, "windDirection": direccion,
            "probabilityOfPrecipitation": {"unitCode": "wmoUnit:percent", "value": pop}}


PRONOSTICO = {"properties": {"updateTime": "2026-12-28T10:05:00+00:00", "periods": [
    periodo("2026-12-28T06:00:00-06:00", True, 31, "Mostly Sunny", "10 to 15 mph", "NW", 0),
    periodo("2026-12-28T18:00:00-06:00", False, 12, "Mostly Clear", "5 mph", "W", 0),
    periodo("2026-12-29T06:00:00-06:00", True, 28, "Chance Snow Showers", "10 mph", "N", 40),
    periodo("2026-12-29T18:00:00-06:00", False, 18, "Snow", "15 to 20 mph", "N", 70),
    periodo("2026-12-30T06:00:00-06:00", True, 35, "Partly Sunny", "5 to 10 mph", "S", None),
    periodo("2026-12-30T18:00:00-06:00", False, 22, "Rain And Snow", "10 mph", "S", 30),
    periodo("2026-12-31T06:00:00-06:00", True, 40, "Slight Chance Showers And Thunderstorms", "10 mph", "SSW", 20),
]}}
CUADRICULA = {"properties": {
    # 0 mm de agua el 28; 10 mm el 29 (6 h en UTC: 12-18 UTC = 6 AM-12 PM en Nebraska)
    "quantitativePrecipitation": {"uom": "wmoUnit:mm", "values": [
        {"validTime": "2026-12-28T12:00:00+00:00/PT6H", "value": 0},
        {"validTime": "2026-12-29T12:00:00+00:00/PT6H", "value": 10.16}]},
    # 50.8 mm de nieve (2 pulgadas) el 29
    "snowfallAmount": {"uom": "wmoUnit:mm", "values": [
        {"validTime": "2026-12-29T12:00:00+00:00/PT6H", "value": 50.8}]},
    # ráfaga de 48.28 km/h = 30 mph
    "windGust": {"uom": "wmoUnit:km_h-1", "values": [
        {"validTime": "2026-12-29T12:00:00+00:00/PT3H", "value": 48.28}]},
}}
AVISOS = {"features": [{"properties": {"event": "Winter Weather Advisory",
                                       "onset": "2026-12-29T06:00:00-06:00", "ends": "2026-12-30T00:00:00-06:00"}}]}


class Partes(unittest.TestCase):
    def test_cielo(self):
        self.assertEqual(clima.cielo("Mostly Sunny"), "sun")
        self.assertEqual(clima.cielo("Partly Sunny"), "partly")
        self.assertEqual(clima.cielo("Chance Snow Showers"), "snow")
        self.assertEqual(clima.cielo("Rain And Snow"), "mix")
        self.assertEqual(clima.cielo("Freezing Drizzle"), "mix")
        self.assertEqual(clima.cielo("Showers And Thunderstorms"), "storm")
        self.assertEqual(clima.cielo("Patchy Fog"), "fog")
        self.assertEqual(clima.cielo("Cloudy"), "cloud")

    def test_viento(self):
        self.assertEqual(clima.viento("5 to 10 mph"), (5, 10))
        self.assertEqual(clima.viento("15 mph"), (15, 15))
        self.assertEqual(clima.viento(""), (None, None))


class ArmarZona(unittest.TestCase):
    def setUp(self):
        os.environ["KW_AHORA"] = "2026-12-28T11:00:00-06:00"

    def tearDown(self):
        os.environ.pop("KW_AHORA", None)

    def test_cuatro_dias_con_cantidades(self):
        z = clima.armar_zona(PRONOSTICO, CUADRICULA, AVISOS, "2026-12-28")
        self.assertEqual([d["d"] for d in z["days"]], ["2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31"])
        hoy, manana = z["days"][0], z["days"][1]
        self.assertEqual((hoy["hi"], hoy["lo"], hoy["sky"], hoy["s0"], hoy["s1"], hoy["dir"]), (31, 12, "sun", 10, 15, "NW"))
        self.assertEqual(manana["snow"], 2.0)
        self.assertEqual(manana["rain"], 0.2)   # 0.4 in de agua - 2 in de nieve / 10
        self.assertEqual(manana["g"], 30)
        self.assertEqual(manana["pop"], 70)
        self.assertIsNone(z["days"][3]["lo"])  # el último día no trae noche
        self.assertEqual(z["hz"], [{"d": "2026-12-29", "n": "Winter Weather Advisory"}, {"d": "2026-12-30", "n": "Winter Weather Advisory"}])

    def test_sin_cuadricula_cantidades_null(self):
        z = clima.armar_zona(PRONOSTICO, None, None, "2026-12-28")
        self.assertIsNone(z["days"][1]["snow"])
        self.assertIsNone(z["days"][1]["g"])
        self.assertEqual(z["hz"], [])

    def test_actualizar_guarda_lo_anterior_si_falla_una_zona(self):
        viejo = {"u": "2026-12-24T10:00:00-06:00", "hz": [], "days": [{"d": "2026-12-24"}]}
        datos = {"at": "2026-12-24T10:00:00-06:00", "z": {"norfolk": viejo}}
        puntos = {z: {"forecast": f"https://x/{z}/f", "grid": f"https://x/{z}/g"} for z in clima.ZONAS}

        def pedir(url):
            if "/norfolk/" in url:
                raise clima.red.ErrorDeRed("NWS no respondió")
            if url.endswith("/f"):
                return PRONOSTICO
            if url.endswith("/g"):
                return CUADRICULA
            return AVISOS
        cambio, notas = clima.actualizar(datos, puntos, pedir=pedir)
        self.assertTrue(cambio)
        self.assertEqual(datos["z"]["norfolk"], viejo)
        self.assertFalse(notas["norfolk"]["ok"])
        self.assertTrue(notas["columbus"]["ok"])
        self.assertEqual(len(datos["z"]["columbus"]["days"]), 4)
        self.assertNotIn("norfolk", puntos)  # se vuelve a pedir su cuadrícula la próxima vez
        self.assertTrue(datos["at"].startswith("2026-12-28T11:00"))


if __name__ == "__main__":
    unittest.main()
