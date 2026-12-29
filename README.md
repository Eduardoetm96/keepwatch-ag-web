# KeepWatch Ag: web y app

La página web y la app de KeepWatch Ag (monitoreo de silos de grano en Nebraska e Iowa), publicadas con GitHub Pages:

- Web: https://eduardoetm96.github.io/keepwatch-ag-web/web/
- App: https://eduardoetm96.github.io/keepwatch-ag-web/app/

Los precios del maíz, los horarios de los elevadores y el clima se actualizan solos varias veces al día.

## Cómo funciona

| Parte | Qué hace |
| --- | --- |
| `actualizador/` | Programa en Python (sin librerías extra; `pdftotext` para los PDF del USDA) que baja los reportes de precios del USDA AMS, el pronóstico del Servicio Nacional del Clima y las horas de 6 elevadores. Revisa que los números tengan sentido; si una fuente falla, se queda el dato anterior. |
| `data/` | Lo último que trajo. `estado.json` dice cómo le fue a cada fuente. |
| `.github/workflows/datos.yml` | Le dice a GitHub a qué horas correr el actualizador y guarda los cambios. |
| `web/index.html` | La página web. Sus precios se escriben solos entre las marcas `/*DATOS:STATES:INICIO*/` y `FIN`. |
| `app/src.html` | La fuente de la app. **Edita este**, no `app/index.html`, que se arma solo con los datos. |
| `tests/` | Pruebas del actualizador. |

Cada función tiene encima un comentario con qué hace, para qué y cómo.

Probarlo en tu computadora (Python 3):

    python3 -m unittest
    python3 -m actualizador todo      # o: precios, clima, horarios, paginas

Fuentes: USDA AMS (reportes diarios de granos), el NWS en forecast.weather.gov y las páginas públicas de cada elevador. Se respeta el `robots.txt` de cada sitio. Los precios son de referencia; el precio real lo da cada elevador.

Las alertas, las temperaturas de los silos y los formularios de la app son de ejemplo: no envían ni cobran nada.

## Derechos

© 2026 KeepWatch Technologies, LLC. Todos los derechos reservados (All rights reserved). Este repositorio es público solo para servir las páginas; no se concede licencia de uso. Ver `LICENSE`.
