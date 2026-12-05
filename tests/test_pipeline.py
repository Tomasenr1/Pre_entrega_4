"""Tests offline: no llaman a internet, simulan las respuestas de la API."""

from unittest.mock import MagicMock

import pytest
import requests

from src.extract import _bcra_is_last_page
from src.http_client import APIError, get_json
from src.transform import to_clean_dataframe, validate


def _session_returning(status: int, json_data=None, json_error: bool = False) -> MagicMock:
    response = MagicMock(status_code=status, url="https://api.test/x", text="detalle")
    if json_error:
        response.json.side_effect = ValueError("no es json")
    else:
        response.json.return_value = json_data
    session = MagicMock()
    session.get.return_value = response
    return session


def test_get_json_ok():
    assert get_json(_session_returning(200, {"ok": True}), "https://api.test/x") == {"ok": True}


@pytest.mark.parametrize("status", [404, 400, 500, 503])
def test_get_json_http_errors_raise_api_error(status):
    with pytest.raises(APIError) as exc:
        get_json(_session_returning(status), "https://api.test/x")
    assert exc.value.status_code == status


def test_get_json_invalid_json():
    with pytest.raises(APIError, match="JSON"):
        get_json(_session_returning(200, json_error=True), "https://api.test/x")


def test_get_json_connection_error():
    session = MagicMock()
    session.get.side_effect = requests.exceptions.ConnectionError()
    with pytest.raises(APIError, match="conectar"):
        get_json(session, "https://api.test/x")


def test_get_json_timeout():
    session = MagicMock()
    session.get.side_effect = requests.exceptions.Timeout()
    with pytest.raises(APIError, match="no respondió"):
        get_json(session, "https://api.test/x", timeout=1)


def test_transform_cleans_types_nulls_and_duplicates():
    base = {"fuente": "BCRA", "serie_id": "27", "descripcion": " Inflación mensual. ", "unidad": "%", "frecuencia": "M"}
    records = [
        {**base, "fecha": "2024-02-29", "valor": "13.2"},
        {**base, "fecha": "2024-01-31", "valor": 20.6},
        {**base, "fecha": "2024-01-31", "valor": 20.6},  # duplicado
        {**base, "fecha": None, "valor": 1.0},  # sin fecha
        {**base, "fecha": "2024-03-31", "valor": "n/d"},  # valor inválido
    ]
    df = to_clean_dataframe(records)
    validate(df)
    assert len(df) == 2
    assert df["descripcion"].iloc[0] == "Inflación mensual"
    assert df["fecha"].is_monotonic_increasing
    assert df["valor"].tolist() == [20.6, 13.2]


def test_bcra_pagination_uses_remaining_count():
    # En la API v4.0 'count' son los registros restantes desde el offset.
    page = lambda remaining: {"metadata": {"resultset": {"count": remaining}}}
    assert not _bcra_is_last_page(page(4037), 1000)
    assert not _bcra_is_last_page(page(1037), 1000)
    assert _bcra_is_last_page(page(37), 37)
    assert _bcra_is_last_page(page(1000), 1000)
    assert _bcra_is_last_page(page(0), 0)


def test_transform_empty():
    assert to_clean_dataframe([]).empty
