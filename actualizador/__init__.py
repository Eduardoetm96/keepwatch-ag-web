"""Actualizador de datos de KeepWatch Ag.

Trae de fuentes públicas los precios del maíz (USDA), el pronóstico del tiempo (NWS)
y los horarios de algunos elevadores, los guarda en la carpeta data/ del repositorio
y los mete dentro de web/index.html y app/index.html.

Corre solo en GitHub Actions (ver .github/workflows/datos.yml) y también a mano:

    python3 -m actualizador todo

La guía completa está en docs/COMO_FUNCIONA.md.
"""
