"""Punto de entrada del pipeline: extrae, limpia y guarda las series macro.

Uso:
    python main.py

Códigos de salida:
    0 = OK | 1 = error de configuración | 2 = no se pudo extraer ningún dato
"""

from __future__ import annotations

import logging
import sys

from src.config import ConfigError, load_settings
from src.extract import extract_bcra, extract_datos_gob
from src.http_client import APIError, build_session
from src.load import export
from src.transform import to_clean_dataframe, validate

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)-7s | %(message)s", datefmt="%H:%M:%S")
logger = logging.getLogger("pipeline")


def main() -> int:
    try:
        settings = load_settings()
    except ConfigError as exc:
        logger.error("Configuración inválida: %s", exc)
        return 1

    logger.info("Período: %s a %s", settings.fecha_desde, settings.fecha_hasta)
    session = build_session(max_retries=settings.max_retries)

    records = []
    # Cada fuente se extrae de forma independiente: si una API está caída,
    # se informa el problema y se sigue con la otra en lugar de romper todo.
    for nombre, extractor in (("BCRA", extract_bcra), ("datos.gob.ar", extract_datos_gob)):
        try:
            records.extend(extractor(session, settings))
        except APIError as exc:
            logger.error("Falló la extracción desde %s: %s", nombre, exc)

    if not records:
        logger.error("No se obtuvo ningún dato de las APIs. No se generan archivos de salida.")
        return 2

    df = to_clean_dataframe(records)
    validate(df)
    export(df, settings.output_dir)

    resumen = df.groupby(["fuente", "serie_id", "descripcion"], observed=True)["fecha"].agg(["count", "min", "max"])
    logger.info("Resumen por serie:\n%s", resumen.to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
