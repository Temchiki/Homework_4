"""Private ALB target forwarding the demo API to its IAM-protected Cloud Function."""
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

TOKEN_URL = "http://169.254.169.254/computeMetadata/v1/instance/service-accounts/default/token"
MAX_BODY_BYTES = 16 * 1024


def function_token():
    with urlopen(Request(TOKEN_URL, headers={"Metadata-Flavor": "Google"}), timeout=3) as response:
        return json.load(response)["access_token"]


class Proxy(BaseHTTPRequestHandler):
    def send_body(self, status, body, content_type="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def serve_api(self):
        path = urlsplit(self.path).path
        if self.command == "GET" and path == "/health":
            self.send_body(200, b'{"status":"ok"}')
            return
        expected = os.environ["DEMO_TOKEN"]
        supplied = self.headers.get("X-Demo-Token", "")
        if not hmac.compare_digest(supplied.encode(), expected.encode()):
            self.send_body(403, b'{"error":"forbidden"}')
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_body(400, b'{"error":"invalid_length"}')
            return
        if length < 0 or length > MAX_BODY_BYTES:
            self.send_body(413, b'{"error":"request_too_large"}')
            return
        data = self.rfile.read(length) if self.command == "POST" else None
        try:
            request = Request(
                f'{os.environ["FUNCTION_URL"]}?{urlencode({"route": path})}',
                data=data,
                method=self.command,
                headers={"Authorization": f"Bearer {function_token()}", "Content-Type": "application/json"},
            )
            try:
                response = urlopen(request, timeout=35)
            except HTTPError as error:
                response = error
            with response:
                self.send_body(response.code, response.read(), response.headers.get("Content-Type", "application/json"))
        except (URLError, TimeoutError, ValueError, KeyError):
            self.send_body(502, b'{"error":"function_unavailable"}')

    do_GET = serve_api
    do_POST = serve_api


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Proxy).serve_forever()
