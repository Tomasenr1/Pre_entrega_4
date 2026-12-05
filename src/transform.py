"""Transformación (la "T" del ETL): de JSON crudo a una tabla limpia y tipada.

Formato elegido: "long/tidy" (una fila = una observación de una serie en una
fecha). Es el formato que mejor tolera series con distinta frecuencia (diaria,
mensual, trimestral) sin llenar la tabla de nulos, y se pivotea fácil a "wide"
cuando haga falta armar features para un modelo.
"""

from __future__ import annotations

import logging
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)

COLUMNS = ["fuente", "serie_id", "descripcion", "unidad", "frecuencia", "fecha", "valor"]
KEY = ["fuente", "serie_id", "fecha"]


def to_clean_dataframe(records: list[dict[str, Any]]) -> pd.DataFrame:
    """Normaliza, tipa, deduplica y ordena los registros extraídos."""
    if not records:
        return pd.DataFrame(columns=COLUMNS)

    # Sólo nos quedamos con los campos útiles: descartamos todo lo demás del JSON.
    df = pd.DataFrame.from_records(records).reindex(columns=COLUMNS)
    n_inicial = len(df)

    # Texto: sin espacios sobrantes ni puntos finales sueltos ("Inflación mensual.").
    for col in ["fuente", "serie_id", "descripcion", "unidad", "frecuencia"]:
        df[col] = df[col].astype("string").str.strip().str.rstrip(".")

    # Tipos correctos: fecha como datetime y valor como float (lo inválido -> NaN).
    df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce", format="%Y-%m-%d")
    df["valor"] = pd.to_numeric(df["valor"], errors="coerce")

    # Filas inservibles: sin fecha o sin valor no aportan información.
    df = df.dropna(subset=["fecha", "valor"])
    n_nulos = n_inicial - len(df)

    # Duplicados por clave natural (puede pasar entre páginas de la API).
    df = df.drop_duplicates(subset=KEY, keep="last")
    n_dups = n_inicial - n_nulos - len(df)

    df = df.sort_values(KEY).reset_index(drop=True)
    logger.info(
        "Transformación: %d registros crudos -> %d limpios (%d sin fecha/valor, %d duplicados).",
        n_inicial, len(df), n_nulos, n_dups,
    )
    return df


def validate(df: pd.DataFrame) -> None:
    """Chequeos mínimos de calidad antes de persistir. Levanta AssertionError si fallan."""
    assert list(df.columns) == COLUMNS, f"Columnas inesperadas: {list(df.columns)}"
    assert not df.duplicated(subset=KEY).any(), "Hay claves duplicadas (fuente, serie_id, fecha)."
    assert df["valor"].notna().all(), "Hay valores nulos en 'valor'."
    assert pd.api.types.is_datetime64_any_dtype(df["fecha"]), "'fecha' no es datetime."
