# Pre-Entrega 4: extracción de datos desde APIs públicas

Proyecto del curso **Data Science II (Coderhouse)**. Script en Python que consume dos **APIs REST públicas
argentinas**, limpia las respuestas JSON y guarda el resultado en `data/data_extracted.csv` y
`data/data_extracted.json`.

Las series elegidas son variables **macroeconómicas y de crédito** (tasas, inflación, tipo de cambio,
préstamos, actividad y desempleo). La idea es reutilizarlas en el proyecto final de **predicción de default
crediticio** como variables de contexto económico.

| Fuente | API | Autenticación | Series extraídas |
|---|---|---|---|
| Banco Central (BCRA) | [Estadísticas Monetarias v4.0](https://www.bcra.gob.ar/apis-banco-central/) | No requiere | Tipo de cambio minorista, tasa BADLAR, tasa de préstamos personales, préstamos al sector privado, inflación mensual e interanual |
| datos.gob.ar | [Series de Tiempo](https://datosgobar.github.io/series-tiempo-ar-api/) | No requiere | IPC nivel general, EMAE (actividad) y tasa de desempleo |

## Estructura del repositorio

```
.
├── main.py                 # Punto de entrada: orquesta extracción, limpieza y exportación
├── src/
│   ├── config.py           # Lee y valida el .env (python-dotenv)
│   ├── http_client.py      # Sesión requests con reintentos + manejo de errores HTTP
│   ├── extract.py          # Extracción paginada de BCRA y datos.gob.ar
│   ├── transform.py        # Limpieza: campos útiles, tipos, nulos y duplicados
│   └── load.py             # Exportación a CSV y JSON
├── tests/
│   └── test_pipeline.py    # Tests offline (simulan errores 404/500, timeouts, JSON inválido)
├── data/
│   ├── data_extracted.csv  # Salida final (formato tidy)
│   └── data_extracted.json # Misma salida en JSON
├── .env.example            # Plantilla de configuración (el .env real NO se sube)
├── .gitignore
├── requirements.txt
└── README.md
```

## Instalación

Requiere **Python 3.10 o superior**.

```bash
git clone https://github.com/Tomasenr1/Pre_entrega_4.git
cd Pre_entrega_4

python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

## Configuración (.env)

Toda la configuración se lee desde variables de entorno con `python-dotenv`. No hay URLs, IDs ni fechas
hardcodeados en el código.

```bash
# Windows
copy .env.example .env
# macOS / Linux
cp .env.example .env
```

| Variable | Descripción | Ejemplo |
|---|---|---|
| `BCRA_BASE_URL` | URL base de la API del BCRA | `https://api.bcra.gob.ar/estadisticas/v4.0` |
| `BCRA_VARIABLES` | IDs de variables del BCRA, separados por coma | `4,7,14,26,27,28` |
| `DATOS_GOB_BASE_URL` | URL base de la API de Series de Tiempo | `https://apis.datos.gob.ar/series/api` |
| `DATOS_GOB_SERIES` | IDs de series de datos.gob.ar | `148.3_INIVELNAL_DICI_M_26,...` |
| `FECHA_DESDE` / `FECHA_HASTA` | Período a extraer (vacía = hoy) | `2020-01-01` |
| `REQUEST_TIMEOUT` | Segundos máximos de espera por petición | `20` |
| `MAX_RETRIES` | Reintentos ante errores 429/5xx | `3` |
| `VERIFY_SSL` | Verificación del certificado SSL | `true` |
| `OUTPUT_DIR` | Carpeta de salida | `data` |

Ninguna de las dos APIs pide token hoy. Si en el futuro se agrega una API con clave, la clave va en el
`.env` y se lee con `os.getenv()`, igual que el resto de la configuración.

## Ejecución

```bash
python main.py
```

Salida esperada (resumida):

```
INFO    | Período: 2020-01-01 a 2026-12-05
INFO    | Catálogo BCRA: ... variables disponibles.
INFO    | BCRA 7   Tasa de interés BADLAR de bancos privados  -> ... obs.
INFO    | datos.gob.ar 143.3_NO_PR_2004_A_21 EMAE. Base 2004 -> ... obs.
INFO    | Exportado: data/data_extracted.csv
```

Tests (no necesitan internet):

```bash
python -m pytest -q
```

## Formato de la salida

`data/data_extracted.csv` está en formato **long (tidy)**: una fila por observación.

| Columna | Tipo | Descripción |
|---|---|---|
| `fuente` | texto | `BCRA` o `datos.gob.ar` |
| `serie_id` | texto | ID de la variable en la API de origen |
| `descripcion` | texto | Nombre de la serie |
| `unidad` | texto | Unidad de medida |
| `frecuencia` | texto | `D` diaria, `M` mensual, `T` trimestral |
| `fecha` | fecha ISO | `AAAA-MM-DD` |
| `valor` | número | Valor de la serie |

## Manejo de errores

- **Errores HTTP**: un 404 o 4xx corta la petición con un mensaje que indica la URL; los 429 y 5xx se
  **reintentan** con backoff exponencial (1s, 2s, 4s) antes de informar el error.
- **Excepciones de red**: timeouts, caídas de conexión, errores SSL y JSON inválido se convierten en un
  `APIError` con un mensaje claro. El script no se rompe con un traceback.
- **Aislamiento**: si una serie o una API entera falla, se registra el error y se sigue con el resto.
  Sólo si no se obtuvo ningún dato el script termina con código de salida `2` y no pisa los archivos previos.
- **Configuración**: un `.env` incompleto o con fechas inválidas termina con código `1` y explica qué falta.

## Decisiones técnicas

- **Código modular** (config, cliente HTTP, extract, transform, load): cada módulo tiene una sola
  responsabilidad, se puede testear por separado y se reutiliza para sumar nuevas APIs.
- **Paginación**: ambas APIs devuelven a lo sumo 1000 registros por página, así que se recorre con
  `limit`/`offset` (BCRA) y `limit`/`start` (datos.gob.ar) hasta completar el `count` informado.
- **Una petición por serie en datos.gob.ar**: si se piden juntas, la API lleva todas a la frecuencia más baja
  (trimestral) y se pierde detalle.
- **Formato tidy**: admite series de distinta frecuencia sin llenar la tabla de nulos, y se pivotea a formato
  ancho en una línea (`df.pivot_table(index="fecha", columns="serie_id", values="valor")`).
- **Limpieza**: se descartan los campos del JSON que no aportan (metadatos de catálogo, URLs de descarga),
  se tipan fecha y valor, se eliminan filas sin dato y duplicados por la clave `(fuente, serie_id, fecha)`.

## Autor

Tomás Enrique Rotllant ([@Tomasenr1](https://github.com/Tomasenr1)), Data Science II, Coderhouse.
