"""Small HTTP helper for repeatable local acceptance scenarios."""

import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def request(
    base, path, token=None, *, method="GET", body=None, expected=200, headers=None
):
    values = {"Accept": "application/json", **(headers or {})}
    if token:
        values["Authorization"] = f"Bearer {token}"
    if body is not None:
        values["Content-Type"] = "application/json"
    req = Request(
        base + path,
        None if body is None else json.dumps(body).encode(),
        values,
        method=method,
    )
    try:
        with urlopen(req, timeout=5) as response:
            status, data = response.status, response.read()
    except HTTPError as error:
        status, data = error.code, error.read()
    if status not in ((expected,) if isinstance(expected, int) else expected):
        raise RuntimeError(
            f"{method} {path}: expected {expected}, got {status}: {data[:240]!r}"
        )
    return json.loads(data) if data else None
