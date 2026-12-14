"""Elige el portafolio con la primera mitad de los datos y lo mide en la segunda.

Uso: python -m scripts.out_of_sample
"""

from pathlib import Path

import numpy as np

from app.optimizer import TRADING_DAYS, optimize
from app.returns_csv import read_returns

MAX_WEIGHT = 0.25

returns, _ = read_returns(Path("examples/returns.csv").read_bytes())
data = returns.to_numpy()
past, future = data[:250], data[250:]


def realized(weights: np.ndarray) -> str:
    daily = future @ weights
    return f"volatilidad {daily.std(ddof=1) * TRADING_DAYS**0.5:.1%}, retorno {daily.mean() * TRADING_DAYS:.1%}"


for risk in (0.08, 0.10, 0.15):
    chosen = optimize(past, risk, MAX_WEIGHT)
    print(f"risk_level {risk:.2f}: retorno estimado {chosen.expected_return:.1%} -> {realized(chosen.weights)}")
print(f"pesos iguales -> {realized(np.full(data.shape[1], 1 / data.shape[1]))}")
