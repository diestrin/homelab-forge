"""Habitica API v3 client.

Only v3 is used: v4 is incomplete, unsuitable for third-party tools, and may
change or be blocked without notice.

Two rules from Habitica's API guidelines are enforced here rather than left to
callers: every request carries an X-Client header, and background scripts pace
themselves between calls.

This client never calls /api/v3/cron. Running cron on a user's behalf applies
damage for every incomplete Daily, which would penalise children for our
scheduling rather than their behaviour.
"""

from __future__ import annotations

import logging
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any

import requests

log = logging.getLogger(__name__)

BASE_URL = "https://habitica.com/api/v3"
MAX_RETRIES = 4

#: Every mirror the sync creates carries this in its ``notes``. It is the only
#: thing that tells a Family Agile mirror apart from a task a child made for
#: themselves, so the prune pass will never touch a task without it.
MIRROR_NOTE = "Family Agile — no editar manualmente"


class HabiticaError(RuntimeError):
    pass


class HabiticaClient:
    def __init__(
        self,
        user_id: str,
        api_key: str,
        client_header: str,
        delay_seconds: int = 30,
        session: requests.Session | None = None,
    ) -> None:
        self._user_id = user_id
        self._headers = {
            "x-api-user": user_id,
            "x-api-key": api_key,
            "x-client": client_header,
            "content-type": "application/json",
        }
        self._delay = delay_seconds
        self._session = session or requests.Session()
        self._last_call: float | None = None

    # -- plumbing ---------------------------------------------------------

    def _pace(self) -> None:
        if self._last_call is None:
            return
        elapsed = time.monotonic() - self._last_call
        remaining = self._delay - elapsed
        if remaining > 0:
            time.sleep(remaining)

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        url = f"{BASE_URL}{path}"
        for attempt in range(1, MAX_RETRIES + 1):
            self._pace()
            try:
                response = self._session.request(
                    method, url, headers=self._headers, timeout=30, **kwargs
                )
            except requests.exceptions.RequestException as exc:
                # A dropped connection or timeout never reaches Habitica's
                # status codes below -- treat it the same as a 5xx: worth a
                # retry, not worth killing a run that still has other members
                # or routines left to process.
                self._last_call = time.monotonic()
                if attempt < MAX_RETRIES:
                    backoff = 2**attempt
                    log.warning("habitica connection error on %s (%s), retrying in %ss",
                                path, exc, backoff)
                    time.sleep(backoff)
                    continue
                raise HabiticaError(
                    f"{method} {path} failed after {MAX_RETRIES} attempts: {exc}"
                ) from exc
            self._last_call = time.monotonic()

            if response.status_code == 429:
                wait = int(response.headers.get("Retry-After", self._delay))
                log.warning("rate limited on %s, waiting %ss", path, wait)
                time.sleep(wait)
                continue

            if response.status_code >= 500 and attempt < MAX_RETRIES:
                backoff = 2**attempt
                log.warning("habitica %s on %s, retrying in %ss",
                            response.status_code, path, backoff)
                time.sleep(backoff)
                continue

            if not response.ok:
                raise HabiticaError(
                    f"{method} {path} -> {response.status_code}: {response.text[:300]}"
                )

            payload = response.json()
            return payload.get("data")

        raise HabiticaError(f"{method} {path} failed after {MAX_RETRIES} attempts")

    # -- reads ------------------------------------------------------------

    def list_tasks(self, task_type: str | None = None) -> list[dict]:
        params = {"type": task_type} if task_type else None
        return self._request("GET", "/tasks/user", params=params) or []

    def user_stats(self) -> dict:
        return self._request("GET", "/user?userFields=stats,preferences") or {}

    def cron_state(self) -> dict:
        """lastCron, needsCron and the day-start preferences: enough for
        :func:`dailies_are_current` to tell whether Daily checkmarks are today's."""
        return self._request("GET", "/user?userFields=lastCron,needsCron,preferences") or {}

    # -- writes -----------------------------------------------------------

    def create_task(self, payload: dict) -> dict:
        return self._request("POST", "/tasks/user", json=payload)

    def update_task(self, task_id: str, payload: dict) -> dict:
        return self._request("PUT", f"/tasks/{task_id}", json=payload)

    def delete_task(self, task_id: str) -> None:
        self._request("DELETE", f"/tasks/{task_id}")


def build_task_payload(
    *,
    title: str,
    habitica_type: str,
    difficulty: str,
    days: list[str] | None = None,
    notes: str = "",
    applies_damage: bool = True,
    due_date: date | None = None,
) -> dict:
    """Translate a Family Agile routine or tarea into a Habitica task.

    ``applies_damage`` maps to Habitica's per-task damage confirmation. It is
    switched off for everything except mandatory dailies: optional work must
    never be able to cost a child money for simply not happening.

    ``due_date`` only applies to ``habitica_type == "todo"``: a Tareas To-Do
    uses it for ``Fecha límite``, and a non-weekly or weekly_todo Rutina
    (ADR-26; see push_definitions.run) uses it for the occurrence date the
    sync itself computed.
    """
    priority = {"Fácil": 1, "Intermedia": 1.5, "Compleja": 2}.get(difficulty, 1)
    payload: dict[str, Any] = {
        "text": title,
        "type": habitica_type,
        "priority": priority,
        "notes": notes,
    }
    if habitica_type == "daily":
        payload["frequency"] = "weekly"
        payload["repeat"] = _repeat_map(days or [])
        payload["everyX"] = 1
        # Yesterdailies: allow marking yesterday's work before cron judges it.
        payload["yesterDaily"] = applies_damage
    if habitica_type == "habit":
        payload["up"] = True
        payload["down"] = False  # optional work only ever adds
    if habitica_type == "todo" and due_date is not None:
        payload["date"] = due_date.isoformat()
    return payload


def payload_matches(live: dict, payload: dict) -> bool:
    """True when a live Habitica task already has the fields we would PUT.

    Extra live fields (streak, completed, value, ...) are ignored. Used by
    push-definitions to skip a no-op update instead of spending another
    HABITICA_REQUEST_DELAY rewriting an unchanged mirror.
    """
    if live.get("text") != payload.get("text"):
        return False
    if live.get("type") != payload.get("type"):
        return False
    if (live.get("notes") or "") != (payload.get("notes") or ""):
        return False
    if float(live.get("priority") or 0) != float(payload.get("priority") or 0):
        return False
    if payload.get("type") == "daily":
        if live.get("frequency") != payload.get("frequency"):
            return False
        if int(live.get("everyX") or 1) != int(payload.get("everyX") or 1):
            return False
        if bool(live.get("yesterDaily")) != bool(payload.get("yesterDaily")):
            return False
        live_repeat = live.get("repeat") or {}
        want_repeat = payload.get("repeat") or {}
        for day in _DAY_KEYS.values():
            if bool(live_repeat.get(day)) != bool(want_repeat.get(day)):
                return False
    if payload.get("type") == "habit":
        if bool(live.get("up")) != bool(payload.get("up")):
            return False
        if bool(live.get("down")) != bool(payload.get("down")):
            return False
    if payload.get("type") == "todo" and "date" in payload:
        live_date = str(live.get("date") or "")[:10]
        if live_date != payload["date"]:
            return False
    return True


def dailies_are_current(user: dict, now: datetime) -> bool:
    """True when this account's Daily checkmarks belong to its current day.

    Habitica only clears a Daily's ``completed`` flag when cron runs, and cron
    only runs when the user opens Habitica (this client never forces it). Until
    then, a box ticked on an earlier day still reads ``completed: true``, so
    trusting it would credit today's occurrence for work nobody did today.

    The current day starts at ``preferences.dayStart`` (an hour) in the
    account's timezone; ``preferences.timezoneOffset`` uses the JavaScript
    sign convention (UTC minus local, in minutes: Costa Rica is 360). Cron has
    run for today when ``lastCron`` falls at or after that start. Anything
    missing or unparseable counts as not current: better to leave a row
    Pendiente than to pay for work that may not have happened.
    """
    if user.get("needsCron"):
        return False
    raw = user.get("lastCron")
    if not raw:
        return False
    try:
        last_cron = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return False
    if last_cron.tzinfo is None:
        last_cron = last_cron.replace(tzinfo=timezone.utc)

    prefs = user.get("preferences") or {}
    try:
        offset_minutes = int(prefs.get("timezoneOffset") or 0)
        day_start_hour = int(prefs.get("dayStart") or 0)
    except (TypeError, ValueError):
        return False
    account_tz = timezone(-timedelta(minutes=offset_minutes))

    local_now = now.astimezone(account_tz)
    day_start = local_now.replace(hour=day_start_hour, minute=0, second=0, microsecond=0)
    if local_now < day_start:
        day_start -= timedelta(days=1)
    return last_cron >= day_start


def is_missing_task(exc: BaseException) -> bool:
    """True when Habitica says the stored mirror id is gone (HTTP 404).

    Other HabiticaError shapes -- exhausted retries, 4xx validation -- must
    not be treated as "recreate": a dropped response after a successful PUT
    would then duplicate the task.
    """
    msg = str(exc)
    return " -> 404:" in msg or '"error":"NotFound"' in msg


def stale_mirror_ids(
    tasks: list[dict], kept: set[str], note_marker: str = MIRROR_NOTE
) -> list[str]:
    """Which of this account's tasks are Family Agile mirrors the catalogue no
    longer points to.

    A task is stale when its ``notes`` start with ``note_marker`` (so it is one
    of ours, not something the child made) and its id is not in ``kept`` -- the
    set of mirror ids every active routine and approved tarea still references
    for this member. Tasks without the marker are never returned.
    """
    stale = []
    for task in tasks:
        tid = task.get("id")
        notes = task.get("notes") or ""
        if tid and tid not in kept and notes.startswith(note_marker):
            stale.append(tid)
    return stale


_DAY_KEYS = {"L": "m", "M": "t", "K": "w", "J": "th", "V": "f", "S": "s", "D": "su"}


def _repeat_map(days: list[str]) -> dict[str, bool]:
    active = {_DAY_KEYS[d] for d in days if d in _DAY_KEYS}
    return {key: key in active for key in _DAY_KEYS.values()}
