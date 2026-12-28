"""Operator-only scenario console. Keep on a private, single-user machine."""

from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import json, secrets, sys, html, urllib.parse
from string import Template

host = "127.0.0.1:8765"
token = secrets.token_urlsafe(28)
live = "--live" in sys.argv
remaining = 10
if live:
    import lab

    lab.name = lab.state.read_text()
    lab.o = lab.outputs()
    passwords = json.loads(Path(".passwords").read_text())
sample = json.loads(Path("sample.json").read_text())
template = Template(
    """<!doctype html><html lang="en"><meta charset="utf-8"><title>AccessDesk · Scenario console</title>
<style>
body{margin:0;color:#15304a;background:#f5f8fc;font:19px/1.5 system-ui}
header{background:#10293e;color:white;padding:22px 6%;font-size:25px}main{max-width:1100px;margin:4% auto}section{background:white;border:1px solid #d9e2ee;padding:30px;border-radius:14px;margin-top:25px}
form{display:flex;align-items:center;gap:24px;flex-wrap:wrap}select,button{font:inherit;padding:10px;border-radius:6px;border:1px solid #a7bcc8}select{display:block;margin-top:5px}button{background:#086d60;color:white;padding:14px 22px}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:16px}h1{margin-bottom:8px}
</style><header>AccessDesk &nbsp; / &nbsp; $mode</header><main><h1>Test a policy summary</h1>
Use a fictional account to request a summary of one department’s document.
<section><form method="post"><input type="hidden" name="nonce" value="$token">
<label>Test user<select name="user">$users</select></label>
<label>Collection<select name="scope">$scopes</select></label>
<label>Nova model<select name="model">$models</select></label>
<label><input type="checkbox" name="guard" $checked> Guardrail v1</label>
<button>Run scenario</button></form></section>
<section><b>Decision and response</b><pre>$result</pre></section></main></html>"""
)


def render(data, result):
    def choices(key, values):
        return "".join(
            "<option "
            + ("selected" if data.get(key) == v else "")
            + ">"
            + v
            + "</option>"
            for v in values
        )

    return template.substitute(
        mode=(
            f"Live AWS · {remaining} requests left · billable"
            if live
            else "Offline · saved cases only"
        ),
        token=token,
        users=choices("user", ["carlos", "ana", "lia"]),
        scopes=choices("scope", ["Support", "HR"]),
        models=choices("model", ["micro", "pro"]),
        checked="checked" if data.get("guard", True) else "",
        result=html.escape(result),
    ).encode()


def scenario(user, body):
    global remaining
    if (
        user not in ("carlos", "ana", "lia")
        or body["model"] not in ("micro", "pro")
        or body["scope"] not in ("Support", "HR")
    ):
        raise ValueError
    if live:
        if remaining <= 0:
            return "Session limit reached. Stop the server."
        remaining -= 1
        _, credentials = lab.login(user, passwords[user])
        row = lab.invoke(credentials, body)
    else:
        row = next(
            (r for r in sample if r["user"] == user and r["payload"] == body), None
        )
        if not row:
            return "No recorded case for this selection. Try carlos / HR / micro with the guardrail enabled."
    return json.dumps(row, indent=2)


class Handler(BaseHTTPRequestHandler):
    def page(self, data, result):
        if self.headers.get("Host") != host or self.path != "/":
            return self.send_error(403)
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'",
        )
        self.end_headers()
        self.wfile.write(render(data, result))

    def do_GET(self):
        self.page({}, "Choose a scenario above.")

    def do_POST(self):
        if (
            self.headers.get("Host") != host
            or self.headers.get("Origin") != "http://" + host
            or self.path != "/"
        ):
            return self.send_error(403)
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 < n < 1024:
                raise ValueError
            data = dict(urllib.parse.parse_qsl(self.rfile.read(n).decode()))
            if not secrets.compare_digest(data["nonce"], token):
                return self.send_error(403)
            body = dict(scope=data["scope"], model=data["model"], guard="guard" in data)
            self.page(dict(user=data["user"], **body), scenario(data["user"], body))
        except Exception:
            self.send_error(400, "Check your local lab configuration.")


if __name__ == "__main__":
    print("Open http://" + host + " on this machine. Ctrl+C to stop.")
    HTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
