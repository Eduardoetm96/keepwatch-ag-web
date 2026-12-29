"""Pruebas de actualizador/clima.py con respuestas de muestra de forecast.weather.gov (MapClick, FcstType=json).

La muestra de Columbus copia la forma y parte del texto de la respuesta real del 29 dic 2026;
los periodos con nieve y lluvia son inventados para probar las pulgadas.
"""
import os
import unittest

from actualizador import clima

INICIOS = ["2026-12-29T08:00:00-06:00", "2026-12-29T18:00:00-06:00", "2026-12-30T06:00:00-06:00",
           "2026-12-30T18:00:00-06:00", "2026-12-31T06:00:00-06:00", "2026-12-31T18:00:00-06:00",
           "2027-01-01T06:00:00-06:00"]
RESPUESTA = {
    "creationDate": "2026-12-29T07:46:09-06:00",
    "time": {"startValidTime": INICIOS, "tempLabel": ["High", "Low", "High", "Low", "High", "Low", "High"]},
    "data": {
        "temperature": ["47", "23", "31", "18", "35", "30", "40"],
        "pop": [None, None, "60", "80", None, None, None],
        "weather": ["Sunny", "Partly Cloudy", "Chance Snow", "Snow", "Rain Likely", "Rain And Snow", "Mostly Sunny"],
        "text": [
            "Sunny, with a high near 47. Calm wind becoming south southeast 5 to 8 mph in the afternoon. ",
            "Partly cloudy, with a low around 23. East southeast wind around 7 mph. ",
            "A chance of snow after noon. High near 31. North wind 10 to 15 mph, with gusts as high as 25 mph. "
            "Chance of precipitation is 60%. New snow accumulation of less than one inch possible. ",
            "Snow. Low around 18. North northwest wind 15 to 20 mph, with gusts as high as 32 mph. "
            "Chance of precipitation is 80%. New snow accumulation of 1 to 3 inches possible. ",
            "Rain likely. High near 35. South wind 5 to 10 mph. Chance of precipitation is 70%. "
            "New precipitation amounts between a quarter and half of an inch possible. ",
            "Rain and snow. Low around 30. South wind around 5 mph. Chance of precipitation is 50%. ",
            "Mostly sunny, with a high near 40. Light and variable wind. ",
        ],
        "hazard": ["Winter Weather Advisory", "Winter Weather Advisory"],
    },
}


class Partes(unittest.TestCase):
    def test_cielo(self):
        self.assertEqual(clima.cielo("Mostly Sunny"), "sun")
        self.assertEqual(clima.cielo("Partly Sunny"), "partly")
        self.assertEqual(clima.cielo("Chance Snow Showers"), "snow")
        self.assertEqual(clima.cielo("Rain And Snow"), "mix")
        self.assertEqual(clima.cielo("Freezing Drizzle"), "mix")
        self.assertEqual(clima.cielo("Showers And Thunderstorms"), "storm")
        self.assertEqual(clima.cielo("Patchy Fog then Mostly Sunny"), "fog")
        self.assertEqual(clima.cielo("Cloudy"), "cloud")

    def test_viento(self):
        self.assertEqual(clima.viento("5 to 10 mph"), (5, 10))
        self.assertEqual(clima.viento("15 mph"), (15, 15))
        self.assertEqual(clima.viento(""), (None, None))

    def test_viento_del_texto(self):
        self.assertEqual(clima.viento_del_texto("South southeast wind 5 to 10 mph, with gusts as high as 18 mph. "),
                         ("SSE", 5, 10, 18))
        self.assertEqual(clima.viento_del_texto("Sunny. Calm wind becoming south southeast 5 to 8 mph in the afternoon."),
                         ("SSE", 0, 8, None))
        self.assertEqual(clima.viento_del_texto("Breezy, with an east southeast wind 13 to 22 mph, with gusts as high as 36 mph."),
                         ("ESE", 13, 22, 36))
        self.assertEqual(clima.viento_del_texto("Light and variable wind."), (None, None, None, None))
        self.assertEqual(clima.viento_del_texto("Sunny, with a high near 47."), (None, None, None, None))

    def test_cantidad(self):
        self.assertEqual(clima.cantidad("of less than a tenth of an inch possible"), 0.05)
        self.assertEqual(clima.cantidad("between a quarter and half of an inch possible"), 0.375)
        self.assertEqual(clima.cantidad("of 1 to 3 inches possible"), 2)
        self.assertEqual(clima.cantidad("of around an inch possible"), 1)
        self.assertEqual(clima.cantidad("between three quarters and one inch possible"), 0.875)
        self.assertIsNone(clima.cantidad("possible"))

    def test_pulgadas(self):
        self.assertEqual(clima.pulgadas("Sunny, with a high near 47.", "Sunny"), (0.0, 0.0))
        self.assertEqual(clima.pulgadas("Snow. Little or no snow accumulation expected.", "Snow"), (0.0, 0.0))
        self.assertEqual(clima.pulgadas("Rain and snow. Low around 30.", "Rain And Snow"), (None, None))

    def test_probabilidad(self):
        self.assertEqual(clima.probabilidad("40", ""), 40)
        self.assertEqual(clima.probabilidad(None, "Rain. Chance of precipitation is 90%."), 90)
        self.assertEqual(clima.probabilidad(None, "Sunny."), 0)


class ArmarZona(unittest.TestCase):
    def setUp(self):
        os.environ["KW_AHORA"] = "2026-12-29T08:00:00-06:00"

    def tearDown(self):
        os.environ.pop("KW_AHORA", None)

    def test_cuatro_dias(self):
        z = clima.armar_zona(RESPUESTA, "2026-12-29")
        self.assertEqual(z["u"], "2026-12-29T07:46:09-06:00")
        self.assertEqual([d["d"] for d in z["days"]], ["2026-12-29", "2026-12-30", "2026-12-31", "2027-01-01"])
        hoy, manana, jueves, viernes = z["days"]
        self.assertEqual((hoy["hi"], hoy["lo"], hoy["sky"], hoy["dir"], hoy["s0"], hoy["s1"], hoy["g"]),
                         (47, 23, "sun", "SSE", 0, 8, None))
        self.assertEqual((hoy["rain"], hoy["snow"], hoy["pop"]), (0.0, 0.0, 0))
        self.assertEqual((manana["sky"], manana["snow"], manana["rain"], manana["pop"], manana["g"]),
                         ("snow", 2.5, 0.0, 80, 32))   # 0.5 + 2 pulgadas; la ráfaga más alta del día
        self.assertIsNone(jueves["rain"])   # la noche dice lluvia y nieve pero no da pulgadas
        self.assertIsNone(viernes["lo"])    # el último periodo es de día
        self.assertEqual(z["hz"], [{"d": "2026-12-29", "n": "Winter Weather Advisory"}])

    def test_actualizar_guarda_lo_anterior_si_falla_una_zona(self):
        viejo = {"u": "2026-12-24T10:00:00-06:00", "hz": [], "days": [{"d": "2026-12-24"}]}
        datos = {"at": "2026-12-24T10:00:00-06:00", "z": {"norfolk": viejo}}
        lat_norfolk = f"lat={clima.ZONAS['norfolk'][0]:.4f}"

        def pedir(url):
            self.assertTrue(url.startswith("https://forecast.weather.gov/MapClick.php?"))
            if lat_norfolk in url:
                raise clima.red.ErrorDeRed("NWS no respondió")
            return RESPUESTA
        cambio, notas = clima.actualizar(datos, pedir=pedir)
        self.assertTrue(cambio)
        self.assertEqual(datos["z"]["norfolk"], viejo)
        self.assertFalse(notas["norfolk"]["ok"])
        self.assertTrue(notas["columbus"]["ok"])
        self.assertEqual(len(datos["z"]["columbus"]["days"]), 4)
        self.assertTrue(datos["at"].startswith("2026-12-29T08:00"))

    def test_respuesta_rara_no_rompe(self):
        cambio, notas = clima.actualizar({"z": {}}, pedir=lambda url: {"error": "x"})
        self.assertFalse(cambio)
        self.assertFalse(notas["columbus"]["ok"])


if __name__ == "__main__":
    unittest.main()
