"""One-off, on a laptop: get the refresh token that goes into Vault.

Runs Google's loopback flow for a "Desktop app" OAuth client. The token is
printed once to the terminal and stored nowhere.
"""

from __future__ import annotations

import base64
import hashlib
import os
import secrets
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import requests

from .google import SCOPES, TOKEN_URL

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"


def authorize() -> int:
    client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        print("Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET first.")
        return 2

    state = secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
    answer: dict[str, list[str]] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            answer.update(parse_qs(urlparse(self.path).query))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Done. You can close this tab.")

        def log_message(self, *args):
            pass  # the request line holds the authorization code

    server = HTTPServer(("127.0.0.1", 0), Handler)
    redirect = f"http://127.0.0.1:{server.server_port}"
    print("Open this address and allow access:\n")
    print(AUTH_URL + "?" + urlencode({
        "client_id": client_id, "redirect_uri": redirect, "response_type": "code",
        "scope": " ".join(SCOPES), "access_type": "offline", "prompt": "consent",
        "state": state, "code_challenge": challenge.decode().rstrip("="),
        "code_challenge_method": "S256",
    }))  # fmt: skip
    while not {"code", "error"} & answer.keys():
        server.handle_request()
    server.server_close()

    if answer.get("state") != [state] or "code" not in answer:
        print("\nAccess was not granted.")
        return 1
    reply = requests.post(
        TOKEN_URL,
        data={
            "client_id": client_id, "client_secret": client_secret, "code": answer["code"][0],
            "code_verifier": verifier, "redirect_uri": redirect,
            "grant_type": "authorization_code",
        },
        timeout=30,
    )  # fmt: skip
    if not reply.ok or "refresh_token" not in reply.json():
        print(f"\nGoogle did not return a refresh token (HTTP {reply.status_code}).")
        return 1
    print("\nRefresh token, for Vault only:\n")
    print(reply.json()["refresh_token"])
    return 0
