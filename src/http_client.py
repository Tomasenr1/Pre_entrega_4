"""Cliente HTTP reutilizable con reintentos y manejo explícito de errores.

Centraliza en un solo lugar todo lo que puede salir mal al hablar con una API:
timeouts, caídas de red, códigos 4xx/5xx y respuestas que no son JSON. Cada
fuente de datos usa `get_json()` y sólo tiene que preocuparse por su lógica.
"""

from __future__ import annotations

import logging
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)

# Errores transitorios: vale la pena reintentar (rate limit o servidor caído).
RETRYABLE_STATUS = (429, 500, 502, 503, 504)


class APIError(Exception):
    """Error al consumir una API, con un mensaje claro para el usuario."""

    def __init__(self, message: str, status_code: int | None = None, url: str | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.url = url


def build_session(max_retries: int = 3, backoff_factor: float = 1.0) -> requests.Session:
    """Crea una sesión con reintentos exponenciales (1s, 2s, 4s...) sólo para GET."""
    retry = Retry(
        total=max_retries,
        backoff_factor=backoff_factor,
        status_forcelist=RETRYABLE_STATUS,
        allowed_methods=frozenset({"GET"}),
        raise_on_status=False,  # Dejamos que get_json() interprete el status final.
    )
    session = requests.Session()
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update({"Accept": "application/json", "User-Agent": "coderhouse-ds2-etl/1.0"})
    return session


def get_json(
    session: requests.Session,
    url: str,
    params: dict[str, Any] | None = None,
    timeout: float = 20,
    verify: bool = True,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Hace un GET y devuelve el JSON, o levanta APIError con un mensaje claro."""
    try:
        response = session.get(url, params=params, timeout=timeout, verify=verify, headers=headers)
    except requests.exceptions.SSLError as exc:
        raise APIError(
            f"Error de certificado SSL con {url}. Si la API tiene la cadena de certificados "
            "incompleta podés usar VERIFY_SSL=false en el .env (sólo para desarrollo).",
            url=url,
        ) from exc
    except requests.exceptions.Timeout as exc:
        raise APIError(f"La API no respondió en {timeout}s: {url}", url=url) from exc
    except requests.exceptions.ConnectionError as exc:
        raise APIError(f"No se pudo conectar con {url}. ¿Hay internet o la API está caída?", url=url) from exc
    except requests.exceptions.RetryError as exc:
        raise APIError(f"Se agotaron los reintentos contra {url}.", url=url) from exc
    except requests.exceptions.RequestException as exc:
        raise APIError(f"Error inesperado en la petición a {url}: {exc}", url=url) from exc

    status = response.status_code
    if status == 404:
        raise APIError(f"Recurso no encontrado (404): {response.url}", status, response.url)
    if 400 <= status < 500:
        raise APIError(
            f"Petición inválida ({status}): {response.url} -> {response.text[:200]}", status, response.url
        )
    if status >= 500:
        raise APIError(f"La API devolvió un error de servidor ({status}): {response.url}", status, response.url)

    try:
        return response.json()
    except ValueError as exc:
        raise APIError(f"La respuesta de {response.url} no es un JSON válido.", status, response.url) from exc
