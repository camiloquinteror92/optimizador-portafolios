import io
from pathlib import Path

import pytest

from app.main import app

EXAMPLE = Path("examples/returns.csv").read_bytes()


@pytest.fixture
def client():
    return app.test_client()


def post(client, content=EXAMPLE, query="", **form):
    data = {"risk_level": "1.0", "max_weight": "0.15", **form}
    data = {key: value for key, value in data.items() if value is not None}
    if content is not None:
        data["file"] = (io.BytesIO(content), "returns.csv")
    return client.post(f"/optimize-portfolio{query}", data=data, content_type="multipart/form-data")


def test_example_request_returns_exactly_the_requested_format(client):
    response = post(client)
    assert response.status_code == 200
    assert list(response.json) == ["optimal_portfolio"]
    weights = response.json["optimal_portfolio"]
    assert len(weights) == 12 and "SPY US Equity" in weights
    assert sum(weights.values()) == pytest.approx(1, abs=1e-6)
    assert max(weights.values()) <= 0.15


def test_details_are_optional(client):
    details = post(client, query="?details=true", risk_level="0.1", max_weight="0.25").json["details"]
    assert details["annual_volatility"] == pytest.approx(0.1, abs=1e-4)
    assert details["risk_limit_reached"] is True
    assert details["observations"] == 501
    assert details["warnings"] == []


@pytest.mark.parametrize(
    "change,status,code",
    [
        ({"content": None}, 400, "missing_file"),
        ({"risk_level": None}, 400, "missing_risk_level"),
        ({"risk_level": "alto"}, 400, "invalid_risk_level"),
        ({"risk_level": "nan"}, 400, "invalid_risk_level"),
        ({"risk_level": "-1"}, 400, "invalid_risk_level"),
        ({"max_weight": "15"}, 400, "invalid_max_weight"),
        ({"max_weight": "0.05"}, 422, "max_weight_too_low"),
        ({"risk_level": "0.0001"}, 422, "risk_level_too_low"),
        ({"content": b""}, 400, "invalid_csv"),
        ({"content": b"\xff\xfe\x00\x01"}, 400, "invalid_csv"),
        ({"content": b"d,A,A\n2025-01-01,0.1,0.1\n2025-01-02,0.1,0.2\n"}, 400, "invalid_tickers"),
        ({"content": b"d,A,B\n2025-01-01,0.1,x\n2025-01-02,0.1,0.2\n"}, 400, "invalid_number"),
        ({"content": b"d,A,B\n2025-01-01,0.1,inf\n2025-01-02,0.1,0.2\n"}, 400, "invalid_return"),
        ({"content": b"A,B\n0.01,0.02\n0.02,0.01\n"}, 400, "invalid_date"),
        ({"content": b"d," + b",".join(b"A%d" % i for i in range(400_000))}, 400, "too_many_assets"),
        ({"content": b"d,A,B\n2025-01-01,1.5,0.5\n2025-01-02,0.1,0.2\n"}, 400, "invalid_return"),
        ({"content": b"d,A,B\n2025-01-01,-1.2,0.5\n2025-01-02,0.1,0.2\n"}, 400, "invalid_return"),
        ({"content": b"d,A,B\n2025-01-01,0.1,0.2\n2025-01-01,0.1,0.2\n"}, 400, "duplicated_dates"),
        ({"content": b"d,A,B\n2025-01-01,0.1,\n2025-01-02,0.1,\n"}, 400, "empty_asset"),
        ({"content": b"d,A,B\n2025-01-01,0.1,0.2\n"}, 400, "too_few_rows"),
        ({"content": b"d,A,B\n2025-01-01,0.1,0.2,0.3\n2025-01-02,0.1,0.2,0.3\n"}, 400, "invalid_csv"),
        ({"content": b"x" * (6 * 1024 * 1024)}, 413, "request_entity_too_large"),
    ],
)
def test_clear_errors(client, change, status, code):
    response = post(client, **change)
    assert (response.status_code, response.json["error"]["code"]) == (status, code)


def test_incomplete_dates_are_dropped_and_reported(client):
    content = b"d,A,B\n2025-01-01,0.01,0.02\n2025-01-02,,0.01\n2025-01-03,-0.01,0.01\n2025-01-04,0.02,-0.01\n2025-01-05,0.01,0.03\n"
    details = post(client, content, "?details=true", risk_level="9", max_weight="1").json["details"]
    assert details["observations"] == 4
    assert len(details["warnings"]) == 2


def test_page_example_and_health(client):
    assert client.get("/").status_code == 200
    assert client.get("/returns.csv").data == EXAMPLE
    assert client.get("/health").json == {"status": "ok"}
