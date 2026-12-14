"""Markowitz: el mayor retorno esperado sin pasar de un nivel de riesgo.

    max  mu' w
    s.a. sqrt(w' S w) <= risk_level   volatilidad anual (S = covarianza anual)
         sum(w) = 1
         0 <= w_i <= max_weight
"""

import math
from dataclasses import dataclass

import cvxpy as cp
import numpy as np

from .errors import Infeasible

TRADING_DAYS = 252
ZERO = 1e-6  # por debajo de esto, un peso es ruido del solver


@dataclass(frozen=True)
class Portfolio:
    weights: np.ndarray
    expected_return: float
    volatility: float


def optimize(returns: np.ndarray, risk_level: float, max_weight: float) -> Portfolio:
    """`returns`: matriz fechas x activos, en decimales."""
    days, assets = returns.shape
    if assets * max_weight < 1 - 1e-9:
        raise Infeasible(
            "max_weight_too_low",
            f"Con {assets} activos, max_weight debe ser al menos {math.ceil(1e4 / assets) / 1e4:.4f} para poder invertir el 100 %.",
        )

    mean = returns.mean(axis=0) * TRADING_DAYS
    # vol(w) = ||X w||, con X los retornos centrados y anualizados. Es lo mismo que
    # sqrt(w' S w), y así el solver recibe directamente una norma.
    deviations = (returns - returns.mean(axis=0)) * np.sqrt(TRADING_DAYS / (days - 1))

    w = cp.Variable(assets)
    volatility = cp.norm(deviations @ w, 2)
    base = [cp.sum(w) == 1, w >= 0, w <= max_weight]

    weights = _solve(cp.Problem(cp.Maximize(mean @ w), [*base, volatility <= risk_level]), w)
    if weights is None:
        safest = _solve(cp.Problem(cp.Minimize(volatility), base), w)
        if safest is None:
            raise RuntimeError("El solver no encontró el portafolio de mínimo riesgo")
        # Hacia arriba: si el cliente repite la petición con este valor, tiene que servirle.
        floor = math.ceil(np.linalg.norm(deviations @ safest) * 1e4) / 1e4
        raise Infeasible(
            "risk_level_too_low",
            f"Ningún portafolio llega a ese riesgo: el mínimo posible con estos datos es {floor:.4f}.",
        )

    weights = _clean(weights, max_weight)
    return Portfolio(weights, float(mean @ weights), float(np.linalg.norm(deviations @ weights)))


def _solve(problem: cp.Problem, w: cp.Variable) -> np.ndarray | None:
    """Pesos óptimos, o None si no existe solución."""
    problem.solve(solver=cp.CLARABEL)
    if problem.status in (cp.OPTIMAL, cp.OPTIMAL_INACCURATE):
        return np.asarray(w.value)
    if problem.status in (cp.INFEASIBLE, cp.INFEASIBLE_INACCURATE):
        return None
    raise RuntimeError(f"El solver terminó en estado {problem.status}")


def _clean(weights: np.ndarray, max_weight: float) -> np.ndarray:
    """Quita el ruido numérico sin romper la suma ni el tope por activo."""
    weights = np.clip(weights, 0, max_weight)
    weights[weights < ZERO] = 0
    missing = 1 - weights.sum()
    if missing <= 0:
        return weights / weights.sum()
    # Lo que falta se reparte entre los activos elegidos, según lo que le queda a cada uno para el tope.
    room = np.where(weights > 0, max_weight - weights, 0)
    return weights + room * (missing / room.sum()) if room.sum() > missing else weights
