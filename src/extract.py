"""Extracción (la "E" del ETL) desde las dos APIs públicas.

- BCRA, API de Estadísticas Monetarias v4.0 (https://api.bcra.gob.ar)
- Series de Tiempo de datos.gob.ar (https://apis.datos.gob.ar/series)

Cada función devuelve los registros "crudos" en una lista de diccionarios con
el mismo esquema mínimo (fuente, serie, metadatos, fecha, valor). La limpieza
fuerte se hace después, en transform.py, para separar responsabilidades.
"""

from __future__ import annotations

import logging
from typing import Any

import requests

from .config import Settings
from .http_client import APIError, get_json

logger = logging.getLogger(__name__)

BCRA_PAGE_SIZE = 1000  # La API admite hasta 3000; 1000 es su default.
DATOS_GOB_PAGE_SIZE = 1000  # Máximo permitido por la API de Series de Tiempo.


# --------------------------------------------------------------------------- #
# BCRA
# --------------------------------------------------------------------------- #
def _bcra_is_last_page(payload: dict[str, Any], n_received: int) -> bool:
    """Decide si no hay más páginas.

    Ojo: en la v4.0 `metadata.resultset.count` informa los registros que quedan
    DESDE el offset pedido (no el total), así que la página es la última cuando
    trae menos registros que el tamaño de página o cuando cubre todo lo restante.
    """
    remaining = payload.get("metadata", {}).get("resultset", {}).get("count", 0)
    return n_received == 0 or n_received < BCRA_PAGE_SIZE or n_received >= remaining


def fetch_bcra_catalog(session: requests.Session, settings: Settings) -> dict[int, dict[str, Any]]:
    """Descarga el catálogo de variables (paginado) y lo indexa por idVariable."""
    url = f"{settings.bcra_base_url}/monetarias"
    catalog: dict[int, dict[str, Any]] = {}
    offset = 0
    while True:
        payload = get_json(
            session, url, params={"limit": BCRA_PAGE_SIZE, "offset": offset},
            timeout=settings.request_timeout, verify=settings.verify_ssl,
        )
        results = payload.get("results", [])
        for item in results:
            catalog[item["idVariable"]] = item
        offset += len(results)
        if _bcra_is_last_page(payload, len(results)):
            break
    logger.info("Catálogo BCRA: %d variables disponibles.", len(catalog))
    return catalog


def fetch_bcra_variable(
    session: requests.Session, settings: Settings, id_variable: int, meta: dict[str, Any]
) -> list[dict[str, Any]]:
    """Trae la serie histórica de una variable, paginando con limit/offset."""
    url = f"{settings.bcra_base_url}/monetarias/{id_variable}"
    rows: list[dict[str, Any]] = []
    offset = 0
    while True:
        payload = get_json(
            session, url,
            params={
                "desde": settings.fecha_desde.isoformat(),
                "hasta": settings.fecha_hasta.isoformat(),
                "limit": BCRA_PAGE_SIZE,
                "offset": offset,
            },
            timeout=settings.request_timeout, verify=settings.verify_ssl,
        )
        detalle = [d for res in payload.get("results", []) for d in res.get("detalle", [])]
        for obs in detalle:
            rows.append({
                "fuente": "BCRA",
                "serie_id": str(id_variable),
                "descripcion": meta.get("descripcion"),
                "unidad": meta.get("unidadExpresion"),
                "frecuencia": meta.get("periodicidad"),
                "fecha": obs.get("fecha"),
                "valor": obs.get("valor"),
            })
        offset += len(detalle)
        if _bcra_is_last_page(payload, len(detalle)):
            break
    return rows


def extract_bcra(session: requests.Session, settings: Settings) -> list[dict[str, Any]]:
    catalog = fetch_bcra_catalog(session, settings)
    rows: list[dict[str, Any]] = []
    for id_variable in settings.bcra_variables:
        meta = catalog.get(id_variable)
        if meta is None:
            logger.warning("La variable BCRA %s no existe en el catálogo; se omite.", id_variable)
            continue
        try:
            serie = fetch_bcra_variable(session, settings, id_variable, meta)
        except APIError as exc:  # Una variable que falla no tira abajo el resto.
            logger.error("No se pudo descargar la variable BCRA %s: %s", id_variable, exc)
            continue
        logger.info("BCRA %-3s %-55s -> %d obs.", id_variable, (meta["descripcion"] or "")[:55], len(serie))
        rows.extend(serie)
    return rows


# --------------------------------------------------------------------------- #
# datos.gob.ar (Series de Tiempo)
# --------------------------------------------------------------------------- #
_FREQ_MAP = {"day": "D", "week": "S", "month": "M", "quarter": "T", "semester": "Sem", "year": "A"}


def fetch_datos_gob_serie(session: requests.Session, settings: Settings, serie_id: str) -> list[dict[str, Any]]:
    """Trae una serie paginando con limit/start (de a 1000 observaciones).

    Se pide cada serie por separado para respetar su frecuencia original: si se
    piden juntas, la API las lleva todas a la frecuencia más baja.
    """
    url = f"{settings.datos_gob_base_url}/series/"
    rows: list[dict[str, Any]] = []
    start = 0
    while True:
        payload = get_json(
            session, url,
            params={
                "ids": serie_id,
                "start_date": settings.fecha_desde.isoformat(),
                "end_date": settings.fecha_hasta.isoformat(),
                "limit": DATOS_GOB_PAGE_SIZE,
                "start": start,
                "metadata": "simple",
                "format": "json",
            },
            timeout=settings.request_timeout, verify=settings.verify_ssl,
        )
        meta = payload.get("meta", [{}, {}])
        field = meta[1].get("field", {}) if len(meta) > 1 else {}
        frecuencia = _FREQ_MAP.get(meta[0].get("frequency", ""), meta[0].get("frequency"))
        data = payload.get("data", [])
        for fecha, valor in data:
            rows.append({
                "fuente": "datos.gob.ar",
                "serie_id": serie_id,
                "descripcion": field.get("description"),
                "unidad": field.get("units"),
                "frecuencia": frecuencia,
                "fecha": fecha,
                "valor": valor,
            })
        start += len(data)
        if not data or start >= payload.get("count", 0):
            break
    return rows


def extract_datos_gob(session: requests.Session, settings: Settings) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for serie_id in settings.datos_gob_series:
        try:
            serie = fetch_datos_gob_serie(session, settings, serie_id)
        except APIError as exc:
            logger.error("No se pudo descargar la serie %s de datos.gob.ar: %s", serie_id, exc)
            continue
        descripcion = (serie[0]["descripcion"] if serie else "") or ""
        logger.info("datos.gob.ar %-28s %-40s -> %d obs.", serie_id, descripcion[:40], len(serie))
        rows.extend(serie)
    return rows
