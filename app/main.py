"""API HTTP: valida la petición, llama al optimizador y arma la respuesta."""

import logging
import math

from flask import Flask, jsonify, render_template, request, send_from_directory
from werkzeug.exceptions import HTTPException

from .errors import InvalidInput, ServiceError
from .optimizer import optimize
from .returns_csv import read_returns

MAX_FILE_MB = 5

app = Flask(__name__)
app.json.sort_keys = False  # los tickers salen en el orden del archivo
app.json.ensure_ascii = False
app.config["MAX_CONTENT_LENGTH"] = MAX_FILE_MB * 1024 * 1024
log = logging.getLogger(__name__)


@app.post("/optimize-portfolio")
def optimize_portfolio():
    file = request.files.get("file")
    if file is None:
        raise InvalidInput("missing_file", "Falta el archivo CSV en el campo 'file'.")
    risk_level = _number("risk_level")
    max_weight = _number("max_weight")
    if max_weight > 1:
        raise InvalidInput("invalid_max_weight", "max_weight va en decimales, entre 0 y 1: 0.15 es 15 %.")

    returns, warnings = read_returns(file.read())
    portfolio = optimize(returns.to_numpy(), risk_level, max_weight)

    body = {
        "optimal_portfolio": {
            ticker: round(float(weight), 8) for ticker, weight in zip(returns.columns, portfolio.weights)
        }
    }
    # La respuesta por defecto es exactamente la del enunciado; el detalle es opcional.
    if request.args.get("details") == "true":
        body["details"] = {
            "expected_annual_return": round(portfolio.expected_return, 6),
            "annual_volatility": round(portfolio.volatility, 6),
            "risk_limit_reached": portfolio.volatility >= risk_level * (1 - 1e-4),
            "observations": len(returns),
            "warnings": warnings,
        }
    return jsonify(body)


def _number(name: str) -> float:
    raw = request.form.get(name)
    if raw is None:
        raise InvalidInput(f"missing_{name}", f"Falta el parámetro '{name}'.")
    try:
        value = float(raw)
    except ValueError:
        value = math.nan
    if not math.isfinite(value) or value <= 0:
        raise InvalidInput(f"invalid_{name}", f"'{name}' debe ser un número mayor que 0.")
    return value


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/returns.csv")
def example():
    return send_from_directory("../examples", "returns.csv")


@app.get("/health")
def health():
    return jsonify(status="ok")


@app.errorhandler(ServiceError)
def handle_service_error(error: ServiceError):
    return jsonify(error={"code": error.code, "message": error.message}), error.status


@app.errorhandler(HTTPException)
def handle_http_error(error: HTTPException):
    message = f"La petición pasa de {MAX_FILE_MB} MB." if error.code == 413 else error.description
    return jsonify(error={"code": error.name.lower().replace(" ", "_"), "message": message}), error.code


@app.errorhandler(Exception)
def handle_unexpected(error: Exception):
    log.exception("Error inesperado")
    return jsonify(error={"code": "internal_error", "message": "Error interno."}), 500
