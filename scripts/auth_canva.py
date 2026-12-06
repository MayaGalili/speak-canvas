import base64
import hashlib
import os
import secrets
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
import httpx
from dotenv import load_dotenv, set_key

load_dotenv()

CLIENT_ID = os.getenv("CANVA_CLIENT_ID")
CLIENT_SECRET = os.getenv("CANVA_CLIENT_SECRET")
REDIRECT_URI = os.getenv("CANVA_REDIRECT_URI", "http://127.0.0.1:8080/oauth/callback")

SCOPES = "asset:read asset:write design:content:read design:content:write design:meta:read"

code_verifier = secrets.token_urlsafe(64)
code_challenge = base64.urlsafe_b64encode(
    hashlib.sha256(code_verifier.encode("ascii")).digest()
).decode("ascii").rstrip("=")
state = secrets.token_urlsafe(32)

auth_code_holder = {}

class OAuthCallbackHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != urllib.parse.urlparse(REDIRECT_URI).path:
            self.send_response(404)
            self.end_headers()
            return

        params = urllib.parse.parse_qs(parsed.query)
        if params.get("state", [None])[0] != state:
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b"State mismatch!")
            return

        if "code" in params:
            auth_code_holder["code"] = params["code"][0]
            self.send_response(200)
            self.send_header("Content-type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("<h1>connection succeeded! close the window and get back to the terminal</h1>".encode("utf-8"))
        else:
            self.send_response(400)
            self.end_headers()
            self.wfile.write(f"Error: {params}".encode("utf-8"))

    def log_message(self, format, *args):
        pass

def main():
    if not CLIENT_ID or not CLIENT_SECRET:
        raise ValueError("missing CANVA_CLIENT_ID or CANVA_CLIENT_SECRET in the .env file")

    auth_params = {
        "response_type": "code",
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "scope": SCOPES,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "state": state,
    }
    auth_url = f"https://www.canva.com/api/oauth/authorize?{urllib.parse.urlencode(auth_params)}"

    parsed_redirect = urllib.parse.urlparse(REDIRECT_URI)
    server = HTTPServer((parsed_redirect.hostname, parsed_redirect.port), OAuthCallbackHandler)

    webbrowser.open(auth_url)

    while "code" not in auth_code_holder:
        server.handle_request()

    print("Autentication code was recived. Replacing it with-Access Token...")
    basic_auth = base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode("utf-8")).decode("utf-8")

    response = httpx.post(
        "https://api.canva.com/rest/v1/oauth/token",
        headers={
            "Authorization": f"Basic {basic_auth}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        data={
            "grant_type": "authorization_code",
            "code_verifier": code_verifier,
            "code": auth_code_holder["code"],
            "redirect_uri": REDIRECT_URI,
        },
    )
    response.raise_for_status()
    tokens = response.json()

    env_path = ".env"
    set_key(env_path, "CANVA_ACCESS_TOKEN", tokens["access_token"])
    if "refresh_token" in tokens:
        set_key(env_path, "CANVA_REFRESH_TOKEN", tokens["refresh_token"])

    print("tokens have been succesfully saved to .env! you can run test_canva_mcp.py.")

if __name__ == "__main__":
    main()