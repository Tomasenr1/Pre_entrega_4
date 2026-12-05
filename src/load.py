"""Persistencia (la "L" del ETL): exporta a CSV y JSON."""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)


def export(df: pd.DataFrame, output_dir: Path, basename: str = "data_extracted") -> dict[str, Path]:
    """Guarda el DataFrame como CSV (UTF-8) y JSON (lista de registros)."""
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / f"{basename}.csv"
    json_path = output_dir / f"{basename}.json"

    out = df.copy()
    out["fecha"] = out["fecha"].dt.strftime("%Y-%m-%d")  # ISO 8601, sin hora.

    out.to_csv(csv_path, index=False, encoding="utf-8")
    out.to_json(json_path, orient="records", force_ascii=False, indent=2)

    logger.info("Exportado: %s (%d filas)", csv_path, len(out))
    logger.info("Exportado: %s", json_path)
    return {"csv": csv_path, "json": json_path}
