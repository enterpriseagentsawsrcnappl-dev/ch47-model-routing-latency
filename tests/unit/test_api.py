PLATFORM = {"X-Principal": "platform-01"}
CUSTOMER = {"X-Principal": "customer-demo"}
PRODUCT = {"X-Principal": "product-01"}


def test_health_live(client):
    assert client.get("/health/live").json() == {"status": "ok"}


def test_answer_returns_route_and_quality(client):
    r = client.post("/v1/answers", json={"question": "Can I bring a carry-on bag?"}, headers=CUSTOMER)
    body = r.json()
    assert r.status_code == 200 and body["route"] == "small" and body["quality"] == 100.0


def test_missing_principal_is_unauthenticated(client):
    r = client.post("/v1/answers", json={"question": "Can I bring a carry-on bag?"})
    assert r.status_code == 401 and r.json()["code"] == "unauthenticated"


def test_empty_question_is_a_validation_error(client):
    assert client.post("/v1/answers", json={"question": ""}, headers=CUSTOMER).status_code == 422


def test_customer_cannot_publish_a_rule(client):
    r = client.post("/v1/routing-rules", json={}, headers=CUSTOMER)
    assert r.status_code == 403 and r.json()["code"] == "forbidden"


def test_platform_publishes_rolls_out_and_rolls_back(client):
    assert client.post("/v1/routing-rules", json={"complexity_threshold": 3}, headers=PLATFORM).status_code == 201
    assert client.post("/v1/routing-rules/rollout", json={"percent": 100}, headers=PLATFORM).json()["active_version"] == 2
    r = client.post("/v1/routing-rules/rollback", headers=PLATFORM)
    assert r.status_code == 200 and r.json()["active_version"] == 1 and r.json()["elapsed_ms"] < 120000


def test_rollout_without_candidate_is_a_conflict(client):
    assert client.post("/v1/routing-rules/rollout", json={"percent": 50}, headers=PLATFORM).status_code == 409


def test_benchmark_and_report_for_product_owner(client):
    client.post("/v1/answers", json={"question": "Can I bring a carry-on bag?"}, headers=CUSTOMER)
    bench = client.post("/v1/benchmarks/run", headers=PRODUCT).json()
    assert bench["items"] == 10 and bench["p50_reduction_pct"] >= 40
    assert "small" in client.get("/v1/routes/report", headers=PRODUCT).json()


def test_fault_injection_is_platform_only(client):
    assert client.post("/v1/faults/small-model", json={"fail_rate": 1.0}, headers=CUSTOMER).status_code == 403
    assert client.post("/v1/faults/small-model", json={"fail_rate": 0.0}, headers=PLATFORM).status_code == 200


def test_openapi_documents_every_route(client):
    spec = client.get("/openapi.json").json()
    for path in ("/v1/answers", "/v1/routes/report", "/v1/benchmarks/run", "/v1/routing-rules", "/v1/routing-rules/rollback"):
        assert path in spec["paths"]
        assert "summary" in next(iter(spec["paths"][path].values()))
