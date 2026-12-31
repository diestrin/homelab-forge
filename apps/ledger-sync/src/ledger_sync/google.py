"""Minimal Gmail (read-only) and Google Sheets clients."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from email.utils import parseaddr
from urllib.parse import quote

import requests

TOKEN_URL = "https://oauth2.googleapis.com/token"
GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
SHEETS = "https://sheets.googleapis.com/v4/spreadsheets"
SCOPES = (
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/spreadsheets",
)
_TIMEOUT = 30


class GoogleError(RuntimeError):
    """A failed call. Carries no URL or body: both can hold private data."""


class Session:
    def __init__(self, client_id: str, client_secret: str, refresh_token: str) -> None:
        self._http = requests.Session()
        reply = self._http.post(
            TOKEN_URL,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
            timeout=_TIMEOUT,
        )
        if not reply.ok:
            raise GoogleError(
                f"Google refused the refresh token (HTTP {reply.status_code}); "
                "run the authorize command again and update Vault"
            )
        self._http.headers["Authorization"] = f"Bearer {reply.json()['access_token']}"

    def call(self, method: str, url: str, what: str, **kwargs) -> dict:
        # No automatic retry: a write that timed out may have landed. The next
        # scheduled run reads the sheet again and only adds what is missing.
        try:
            reply = self._http.request(method, url, timeout=_TIMEOUT, **kwargs)
        except requests.RequestException as exc:
            raise GoogleError(f"{what}: {type(exc).__name__}") from None
        if not reply.ok:
            raise GoogleError(f"{what}: HTTP {reply.status_code}")
        return reply.json()


@dataclass(frozen=True)
class Email:
    id: str
    sender: str
    subject: str
    html: str
    pdfs: list[str]
    """Attachment ids of the PDFs."""


def _decode(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


class Gmail:
    def __init__(self, session: Session) -> None:
        self._session = session

    def search(self, query: str) -> list[str]:
        ids: list[str] = []
        page = None
        while True:
            params = {"q": query, "maxResults": 500}
            if page:
                params["pageToken"] = page
            reply = self._session.call("GET", f"{GMAIL}/messages", "gmail search", params=params)
            ids += [m["id"] for m in reply.get("messages", [])]
            page = reply.get("nextPageToken")
            if not page:
                return ids[::-1]  # oldest first

    def get(self, message_id: str) -> Email:
        payload = self._session.call(
            "GET", f"{GMAIL}/messages/{message_id}", "gmail read", params={"format": "full"}
        )["payload"]
        headers = {h["name"].lower(): h["value"] for h in payload.get("headers", [])}
        html, plain, pdfs = "", "", []
        pending = [payload]
        while pending:
            part = pending.pop(0)
            pending += part.get("parts", [])
            body = part.get("body", {})
            name = part.get("filename", "").lower()
            if body.get("attachmentId") and name.endswith(".pdf"):
                pdfs.append(body["attachmentId"])
            elif body.get("data") and part.get("mimeType") in {"text/html", "text/plain"}:
                text = _decode(body["data"]).decode("utf-8", "replace")
                if part["mimeType"] == "text/html":
                    html += text
                else:
                    plain += text
        return Email(
            id=message_id,
            sender=parseaddr(headers.get("from", ""))[1].lower(),
            subject=headers.get("subject", ""),
            html=html or plain,
            pdfs=pdfs,
        )

    def attachment(self, message_id: str, attachment_id: str) -> bytes:
        url = f"{GMAIL}/messages/{message_id}/attachments/{attachment_id}"
        return _decode(self._session.call("GET", url, "gmail attachment")["data"])


class Sheet:
    def __init__(self, session: Session, spreadsheet_id: str) -> None:
        self._session = session
        self._url = f"{SHEETS}/{spreadsheet_id}"

    def read(self, cells: str) -> list[list]:
        return self._session.call(
            "GET",
            f"{self._url}/values/{quote(cells, safe='')}",
            "sheet read",
            params={"valueRenderOption": "UNFORMATTED_VALUE"},
        ).get("values", [])

    def write(self, blocks: dict[str, list[list]]) -> None:
        self._session.call(
            "POST",
            f"{self._url}/values:batchUpdate",
            "sheet write",
            json={
                "valueInputOption": "USER_ENTERED",
                "data": [{"range": cells, "values": rows} for cells, rows in blocks.items()],
            },
        )

    def row_count(self, tab: str) -> int:
        return self._properties(tab)["gridProperties"]["rowCount"]

    def insert_rows(self, tab: str, after: int, count: int) -> None:
        """Insert rows below row ``after``, inside the table so it grows."""
        self._session.call(
            "POST",
            f"{self._url}:batchUpdate",
            "sheet insert",
            json={"requests": [{"insertDimension": {
                "range": {
                    "sheetId": self._properties(tab)["sheetId"],
                    "dimension": "ROWS",
                    "startIndex": after,
                    "endIndex": after + count,
                },
                "inheritFromBefore": True,
            }}]},
        )  # fmt: skip

    def _properties(self, tab: str) -> dict:
        reply = self._session.call(
            "GET", self._url, "sheet properties", params={"fields": "sheets.properties"}
        )
        for sheet in reply["sheets"]:
            if sheet["properties"]["title"] == tab:
                return sheet["properties"]
        raise GoogleError("sheet properties: the ledger tab does not exist")
