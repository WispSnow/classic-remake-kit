"""Tiny urllib helpers so the package needs nothing beyond the standard library."""

from __future__ import annotations

import json
import mimetypes
import os
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any

from .base import BackendError

DEFAULT_TIMEOUT = 120.0
USER_AGENT = "classic-remake-genai/0.1"
# Headers that may follow a redirect to another origin; everything else (API keys, tokens, cookies) is dropped.
CROSS_ORIGIN_SAFE_HEADERS = {"user-agent", "accept"}


def origin(url: str) -> tuple[str, str, int | None]:
    parts = urllib.parse.urlsplit(url)
    scheme = parts.scheme.lower()
    port = parts.port or {"http": 80, "https": 443}.get(scheme)
    return scheme, (parts.hostname or "").lower(), port


def same_origin(first: str, second: str) -> bool:
    return origin(first) == origin(second)


class CredentialSafeRedirect(urllib.request.HTTPRedirectHandler):
    """Follow redirects, but never carry credentials to another origin.

    urllib's default handler copies every request header to the redirect target, so a ComfyUI host that
    answers /view with a 302 to signed storage would otherwise receive the host's API key.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and not same_origin(req.full_url, newurl):
            for name in list(new.headers):
                if name.lower() not in CROSS_ORIGIN_SAFE_HEADERS:
                    new.remove_header(name)
        return new


_OPENER = urllib.request.build_opener(CredentialSafeRedirect)


def _open(request: urllib.request.Request, timeout: float) -> bytes:
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        body = error.read()[:2000].decode("utf-8", "replace")
        failure = BackendError(f"HTTP {error.code} from {request.full_url}: {body}")
        failure.http_status = error.code
        raise failure from error
    except urllib.error.URLError as error:
        raise BackendError(f"cannot reach {request.full_url}: {error.reason}") from error


def request_json(
    method: str,
    url: str,
    headers: dict[str, str] | None = None,
    body: Any = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> Any:
    data = None
    merged = {"User-Agent": USER_AGENT, "Accept": "application/json", **(headers or {})}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        merged["Content-Type"] = "application/json"
    raw = _open(urllib.request.Request(url, data=data, headers=merged, method=method), timeout)
    if not raw:
        return {}
    try:
        return json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError as error:
        raise BackendError(f"non-JSON response from {url}: {raw[:200]!r}") from error


def request_bytes(url: str, headers: dict[str, str] | None = None, timeout: float = DEFAULT_TIMEOUT) -> bytes:
    merged = {"User-Agent": USER_AGENT, **(headers or {})}
    return _open(urllib.request.Request(url, headers=merged, method="GET"), timeout)


def download(url: str, path: str, headers: dict[str, str] | None = None, timeout: float = DEFAULT_TIMEOUT) -> str:
    data = request_bytes(url, headers=headers, timeout=timeout)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    temp = path + ".part"
    with open(temp, "wb") as handle:
        handle.write(data)
    os.replace(temp, path)
    return path


def multipart_post(
    url: str,
    fields: dict[str, str],
    files: dict[str, str | tuple[str, str]],
    headers: dict[str, str] | None = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> Any:
    """POST multipart/form-data; `files` maps form field -> path or (path, upload filename)."""
    boundary = uuid.uuid4().hex
    chunks: list[bytes] = []
    for name, value in fields.items():
        chunks.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode("utf-8")
        )
    for name, spec in files.items():
        path, filename = spec if isinstance(spec, tuple) else (spec, os.path.basename(spec))
        content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        with open(path, "rb") as handle:
            payload = handle.read()
        chunks.append(
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
                f"Content-Type: {content_type}\r\n\r\n"
            ).encode("utf-8")
            + payload
            + b"\r\n"
        )
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    merged = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        **(headers or {}),
    }
    raw = _open(urllib.request.Request(url, data=b"".join(chunks), headers=merged, method="POST"), timeout)
    return json.loads(raw.decode("utf-8")) if raw else {}
