"""Lee y valida el CSV: una fila por fecha, una columna por ticker."""

import csv
import io

import pandas as pd

from .errors import InvalidInput

MAX_ASSETS = 500


def read_returns(raw: bytes) -> tuple[pd.DataFrame, list[str]]:
    """Devuelve los retornos limpios y los avisos sobre lo que hubo que descartar."""
    try:
        text = raw.decode("utf-8-sig")
        header = next(csv.reader(io.StringIO(text)), [])
    except (UnicodeDecodeError, csv.Error) as exc:
        raise InvalidInput("invalid_csv", "El archivo no es un CSV válido en UTF-8.") from exc

    # El encabezado se revisa antes de cargar la tabla: leer miles de columnas es muy lento.
    tickers = [name.strip() for name in header[1:]]
    if not tickers:
        raise InvalidInput("invalid_csv", "El CSV necesita una columna de fecha y al menos un ticker.")
    if len(tickers) > MAX_ASSETS:
        raise InvalidInput("too_many_assets", f"El máximo es de {MAX_ASSETS} activos.")
    if "" in tickers or len(set(tickers)) != len(tickers):
        raise InvalidInput("invalid_tickers", "Hay tickers vacíos o repetidos en el encabezado.")

    try:
        table = pd.read_csv(io.StringIO(text), index_col=0, dtype=str, keep_default_na=False)
    except ValueError as exc:
        raise InvalidInput("invalid_csv", "El archivo no es un CSV válido.") from exc
    if len(table.columns) != len(tickers):
        raise InvalidInput("invalid_csv", "Las filas no tienen el mismo número de columnas que el encabezado.")
    table.columns = tickers

    # Sin esta revisión, un CSV sin fechas perdería su primer activo en silencio.
    dates = pd.to_datetime(table.index.astype(str), format="ISO8601", errors="coerce")
    if dates.isna().any():
        raise InvalidInput("invalid_date", "La primera columna debe tener fechas como 2025-05-14.")
    if dates.duplicated().any():
        raise InvalidInput("duplicated_dates", "Hay fechas repetidas.")

    cells = table.apply(lambda column: column.str.strip())
    cells = cells.mask(cells.apply(lambda column: column.str.lower()).isin(["", "nan", "na", "null"]))
    try:
        returns = cells.astype(float)
    except ValueError as exc:
        raise InvalidInput("invalid_number", "Todos los retornos deben ser números, con punto decimal.") from exc
    if (returns.abs() > 1).to_numpy().any():
        raise InvalidInput(
            "invalid_return", "Hay retornos diarios de más de 100 %. Deben venir en decimales: 0.01 es 1 %."
        )

    # La primera fila suele venir vacía: es el día base, sin retorno. No se avisa por ella.
    returns = returns.dropna(how="all")
    without_data = [ticker for ticker in tickers if returns[ticker].isna().all()]
    if without_data:
        raise InvalidInput("empty_asset", f"Sin ningún retorno: {', '.join(without_data)}.")

    warnings = []
    complete = returns.dropna()
    dropped = len(returns) - len(complete)
    if dropped:
        warnings.append(f"Se descartaron {dropped} fechas porque a algún activo le faltaba el retorno.")
    # Con tan pocas fechas siempre existe una combinación que parece no tener riesgo.
    if len(complete) <= len(tickers) + 1:
        raise InvalidInput(
            "too_few_rows",
            f"Hay {len(complete)} fechas completas para {len(tickers)} activos: "
            f"se necesitan al menos {len(tickers) + 2} para medir el riesgo.",
        )
    if len(complete) < 60:
        warnings.append(f"Solo hay {len(complete)} fechas útiles: la estimación de riesgo es poco confiable.")
    return complete, warnings
