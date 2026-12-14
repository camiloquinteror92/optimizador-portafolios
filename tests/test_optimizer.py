import numpy as np
import pandas as pd
import pytest
from scipy.optimize import minimize

from app.errors import Infeasible
from app.optimizer import TRADING_DAYS, optimize


@pytest.fixture(scope="module")
def returns():
    return pd.read_csv("examples/returns.csv", index_col=0).dropna().to_numpy()


def stats(returns):
    return returns.mean(axis=0) * TRADING_DAYS, np.cov(returns, rowvar=False) * TRADING_DAYS


@pytest.mark.parametrize("risk,cap", [(0.02, 1), (0.05, 0.6), (0.10, 0.25), (0.15, 0.25), (0.2, 0.4), (1, 0.15)])
def test_respects_every_constraint(returns, risk, cap):
    w = optimize(returns, risk, cap).weights
    _, cov = stats(returns)
    assert w.sum() == pytest.approx(1, abs=1e-9)
    assert w.min() >= 0
    assert w.max() <= cap + 1e-9
    assert np.sqrt(w @ cov @ w) <= risk + 1e-5


@pytest.mark.parametrize("risk,cap", [(0.05, 0.6), (0.10, 0.25), (0.15, 0.25), (0.2, 0.4)])
def test_matches_an_independent_solver(returns, risk, cap):
    """SLSQP trabaja con la covarianza explícita: otro algoritmo y otra formulación."""
    mean, cov = stats(returns)
    n = len(mean)
    other = minimize(
        lambda w: -mean @ w,
        np.full(n, 1 / n),
        jac=lambda w: -mean,
        bounds=[(0, cap)] * n,
        constraints=[
            {"type": "eq", "fun": lambda w: w.sum() - 1},
            {"type": "ineq", "fun": lambda w: risk**2 - w @ cov @ w},
        ],
        options={"maxiter": 1000, "ftol": 1e-12},
    )
    assert other.success
    assert optimize(returns, risk, cap).expected_return == pytest.approx(-other.fun, abs=1e-4)


def test_without_binding_risk_it_fills_the_best_assets(returns):
    """El curl del enunciado (1.0 y 0.15): seis activos al tope y el séptimo con el resto."""
    mean, _ = stats(returns)
    w = optimize(returns, 1.0, 0.15).weights
    best = np.argsort(-mean)
    assert w[best[:6]] == pytest.approx(0.15, abs=1e-5)
    assert w[best[6]] == pytest.approx(0.10, abs=1e-5)


def test_more_risk_never_gives_less_return(returns):
    values = [optimize(returns, risk, 0.3).expected_return for risk in (0.06, 0.1, 0.14, 0.18, 0.3)]
    assert all(b >= a - 1e-6 for a, b in zip(values, values[1:]))


def test_the_minimum_risk_it_reports_is_attainable(returns):
    with pytest.raises(Infeasible) as error:
        optimize(returns, 0.001, 0.25)
    floor = float(error.value.message.split()[-1].rstrip("."))
    assert optimize(returns, floor, 0.25).volatility <= floor + 1e-5


def test_weights_cannot_add_up_to_one(returns):
    with pytest.raises(Infeasible) as error:
        optimize(returns, 0.2, 0.05)
    assert error.value.code == "max_weight_too_low"


def test_equal_weights_when_the_cap_leaves_no_choice(returns):
    assert optimize(returns, 1, 1 / 12).weights == pytest.approx(np.full(12, 1 / 12), abs=1e-6)


def test_the_minimum_cap_it_reports_works(returns):
    with pytest.raises(Infeasible) as error:
        optimize(returns, 1, 0.0833)
    cap = float(error.value.message.split("al menos ")[1].split()[0])
    assert optimize(returns, 1, cap).weights.sum() == pytest.approx(1)
