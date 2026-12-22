"""Tests for live.py with a fake Grafana on this machine. Run: python3 improvements/metrics-review/tests/run.py"""
import http.server, json, os, subprocess, sys, threading, urllib.parse
SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skill", "live.py")
SECRET = "secret-token-value"
class Fake(http.server.BaseHTTPRequestHandler):
    routes, methods = {}, set()
    def do_GET(self):
        Fake.methods.add("GET")
        code, body = self.routes.get(urllib.parse.urlparse(self.path).path, (404, {}))
        self.send_response(code); self.end_headers(); self.wfile.write(json.dumps(body).encode())
    def do_POST(self): Fake.methods.add("POST")
    def log_message(self, *a): pass
server = http.server.HTTPServer(("127.0.0.1", 0), Fake); threading.Thread(target=server.serve_forever, daemon=True).start()
def run(routes, *args):
    Fake.routes = routes
    r = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True,
        env={**os.environ, "GRAFANA_URL": f"http://127.0.0.1:{server.server_port}", "GRAFANA_TOKEN": SECRET, "PYTHONDONTWRITEBYTECODE": "1"})
    assert SECRET not in r.stdout + r.stderr, "token printed"
    assert not r.stderr, r.stderr
    return r.stdout
P = "/api/datasources/proxy/uid/p"
def grafana(names=(), meta=None, rules=(), **over):
    r = {"/api/frontend/settings": (200, {"datasources": {"Prom": {"type": "prometheus", "uid": "p"}}}),
         P + "/api/v1/label/__name__/values": (200, {"data": list(names)}), P + "/api/v1/metadata": (200, {"data": meta or {}}),
         P + "/api/v1/query": (200, {"data": {"resultType": "vector", "result": [{"metric": {"__name__": n, "job": "shop"}, "value": [0, "1"]} for n in names]}}),
         P + "/api/v1/rules": (200, {"data": {"groups": []}}), "/api/v1/provisioning/alert-rules": (200, []),
         "/api/prometheus/grafana/api/v1/rules": (200, {"data": {"groups": [{"rules": list(rules)}]}})}
    r.update(over.get("extra", {})); return r
hist = ["x_seconds_bucket", "x_seconds_sum", "x_seconds_count"]
out = run(grafana(hist, {"x_seconds": [{"type": "histogram", "help": "Time taken to fetch the JWKS signing keys"}]}), "find", "jwks", "signing")
assert "metric x_seconds  histogram  job: shop" in out and "1 of 1 metrics" in out, out
out = run(grafana([f"a_token_{i:03}" for i in range(70)] + ["registry_auth_jwks_last_success_timestamp_seconds"]), "find", "token", "last success", "jwks")
assert out.splitlines()[1].startswith("  metric registry_auth_jwks_last_success") and "ONLY THE FIRST 40" in out, out[:400]
out = run(grafana(extra={"/api/frontend/settings": (200, {"datasources": {}})}), "find", "a")
assert out.startswith("COULD NOT READ metrics: no Prometheus data source") and "NO METRICS WERE CHECKED" in out, out
out = run(grafana(extra={P + "/api/v1/label/__name__/values": (200, {"data": None})}), "find", "a")
assert "COULD NOT READ metrics in Prom: the answer held no data" in out.splitlines()[0], out
out = run(grafana(extra={P + "/api/v1/rules": (403, {})}), "check")
assert out.startswith("COULD NOT READ alerts in Prom: HTTP 403"), out
rule = {"name": "KeysStale", "query": "time() - keys", "duration": 600, "state": "inactive", "health": "error", "annotations": {}}
limit = [{"title": "KeysStale", "data": [{"model": {"type": "threshold", "expression": "A", "conditions": [{"evaluator": {"type": "gt", "params": [10800]}}]}}]}]
out = run(grafana(rules=[rule], extra={"/api/v1/provisioning/alert-rules": (200, limit)}), "find", "keys")
assert "then: A gt [10800]" in out and "health error" in out and "waits 600 s" in out, out
out = run(grafana(extra={"/api/prometheus/grafana/api/v1/rules": (200, {})}), "find", "a")
assert "COULD NOT READ Grafana alerts: the answer held no data" in out.split("alerts match")[0], out
out = run(grafana(["jwks_age"], extra={P + "/api/v1/query": (403, {})}), "find", "jwks")
assert "job: unknown" in out and "COULD NOT READ jobs of the metrics" in out, out
out = run(grafana(rules=[{**rule, "name": f"Keys{i}"} for i in range(61)]), "find", "keys")
assert "61 of 61 alerts match" in out and "ONLY THE FIRST 40" in out.split("alerts match")[1], out[:300]
def titled(uid, n): return {"uid": uid, "title": "KeysStale", "data": [{"model": {"type": "threshold", "expression": "A", "conditions": [{"evaluator": {"type": "gt", "params": [n]}}]}}]}
two = {"/api/v1/provisioning/alert-rules": (200, [titled("u1", 5), titled("u2", 90)])}
out = run(grafana(rules=[{**rule, "uid": "u1"}, {**rule, "uid": "u2"}], extra=two), "find", "keys")
assert out.count("A gt [5]") == 1 and out.count("A gt [90]") == 1 and "ANOTHER" not in out, out
out = run(grafana(rules=[rule], extra=two), "find", "keys")
assert "A gt [5] OR, IN ANOTHER ALERT WITH THIS NAME: A gt [90]" in out, out
out = run(grafana([]), "find", "a")
assert out.startswith("COULD NOT READ metrics in Prom: the data source holds no metrics"), out
assert Fake.methods == {"GET"}
print("live.py: all tests pass (12 cases, only GET requests, token never printed)")
