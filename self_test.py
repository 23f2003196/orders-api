from fastapi.testclient import TestClient
from main import app, TOTAL_ORDERS, RATE_LIMIT

client = TestClient(app)

# ---- 1) Idempotency ----
r1 = client.post("/orders", headers={"Idempotency-Key": "abc-123", "X-Client-Id": "tester1"})
r2 = client.post("/orders", headers={"Idempotency-Key": "abc-123", "X-Client-Id": "tester1"})
assert r1.status_code == 201, r1.text
assert r2.status_code == 201, r2.text
assert r1.json()["id"] == r2.json()["id"], (r1.json(), r2.json())
print("PASS idempotency: same key -> same id", r1.json()["id"])

r3 = client.post("/orders", headers={"Idempotency-Key": "xyz-999", "X-Client-Id": "tester1"})
assert r3.json()["id"] != r1.json()["id"]
print("PASS idempotency: different key -> different id")

# ---- 2) Cursor pagination full scan ----
seen = []
cursor = None
pages = 0
client_id = "pager1"
while True:
    params = {"limit": 7}
    if cursor:
        params["cursor"] = cursor
    resp = client.get("/orders", params=params, headers={"X-Client-Id": client_id})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert len(data["items"]) <= 7
    seen.extend([o["id"] for o in data["items"]])
    cursor = data["next_cursor"]
    pages += 1
    if not cursor:
        break
    if pages > 20:
        raise AssertionError("too many pages, possible infinite loop")

assert seen == list(range(1, TOTAL_ORDERS + 1)), seen
print(f"PASS pagination: scanned {len(seen)} ids across {pages} pages, no gaps/repeats")

# ---- 3) Rate limiting ----
rl_client = "ratelimited-client"
statuses = []
for i in range(RATE_LIMIT + 1):
    resp = client.get("/orders", params={"limit": 1}, headers={"X-Client-Id": rl_client})
    statuses.append(resp.status_code)

assert statuses[:RATE_LIMIT] == [200] * RATE_LIMIT, statuses
assert statuses[RATE_LIMIT] == 429, statuses
last_resp = resp
assert "retry-after" in {h.lower() for h in last_resp.headers.keys()}
print(f"PASS rate limit: first {RATE_LIMIT} succeed, request {RATE_LIMIT+1} -> 429 with Retry-After")

# different client id must not share the bucket
other_resp = client.get("/orders", params={"limit": 1}, headers={"X-Client-Id": "a-different-client"})
assert other_resp.status_code == 200, other_resp.text
print("PASS rate limit: different client id is not blocked")

# ---- 4) CORS ----
preflight = client.options(
    "/orders",
    headers={
        "Origin": "https://example.com",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "Idempotency-Key",
    },
)
assert preflight.status_code in (200, 204), preflight.text
assert preflight.headers.get("access-control-allow-origin") in ("*", "https://example.com")
print("PASS CORS: preflight OPTIONS allowed")

print("\nALL CHECKS PASSED")
