"""Carga y validación de la configuración del pipeline.

Toda la configuración (URLs, series, fechas, timeouts, tokens) vive en variables
de entorno que se leen desde un archivo `.env` con python-dotenv. Así el código
no tiene valores sensibles ni "números mágicos" hardcodeados y se puede cambiar
el comportamiento sin tocar una línea de Python.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class ConfigError(ValueError):
    """La configuración del .env es inválida o está incompleta."""


@dataclass(frozen=True)
class Settings:
    bcra_base_url: str
    bcra_variables: tuple[int, ...]
    datos_gob_base_url: str
    datos_gob_series: tuple[str, ...]
    fecha_desde: date
    fecha_hasta: date
    request_timeout: float
    max_retries: int
    verify_ssl: bool
    output_dir: Path


def _get_str(name: str, default: str | None = None) -> str:
    value = os.getenv(name, default)
    if value is None or not value.strip():
        raise ConfigError(f"Falta la variable de entorno obligatoria '{name}' (revisá tu .env).")
    return value.strip()


def _parse_date(name: str, raw: str) -> date:
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise ConfigError(f"'{name}' debe tener formato AAAA-MM-DD y vale '{raw}'.") from exc


def _parse_list(raw: str) -> list[str]:
    return [item.strip() for item in raw.split(",") if item.strip()]


def load_settings(env_file: Path | None = None) -> Settings:
    """Lee el .env (si existe) y devuelve la configuración validada."""
    load_dotenv(env_file or PROJECT_ROOT / ".env", override=False)

    try:
        bcra_variables = tuple(int(v) for v in _parse_list(_get_str("BCRA_VARIABLES")))
    except ValueError as exc:
        raise ConfigError("BCRA_VARIABLES debe ser una lista de enteros separados por coma.") from exc

    fecha_desde = _parse_date("FECHA_DESDE", _get_str("FECHA_DESDE"))
    fecha_hasta_raw = os.getenv("FECHA_HASTA", "").strip()
    fecha_hasta = _parse_date("FECHA_HASTA", fecha_hasta_raw) if fecha_hasta_raw else date.today()
    if fecha_desde > fecha_hasta:
        raise ConfigError("FECHA_DESDE no puede ser posterior a FECHA_HASTA.")

    output_dir = Path(os.getenv("OUTPUT_DIR", "data"))
    if not output_dir.is_absolute():
        output_dir = PROJECT_ROOT / output_dir

    return Settings(
        bcra_base_url=_get_str("BCRA_BASE_URL").rstrip("/"),
        bcra_variables=bcra_variables,
        datos_gob_base_url=_get_str("DATOS_GOB_BASE_URL").rstrip("/"),
        datos_gob_series=tuple(_parse_list(_get_str("DATOS_GOB_SERIES"))),
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        request_timeout=float(os.getenv("REQUEST_TIMEOUT", "20")),
        max_retries=int(os.getenv("MAX_RETRIES", "3")),
        verify_ssl=os.getenv("VERIFY_SSL", "true").strip().lower() not in {"false", "0", "no"},
        output_dir=output_dir,
    )
