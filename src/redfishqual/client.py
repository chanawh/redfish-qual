"""Read-only Redfish HTTP client.

Design rules (spec section 15):
- GET only. This client exposes no write verb and refuses non-GET.
- TLS verification on by default; --insecure is an explicit opt-in.
- Credentials come from the caller (env/prompt); never logged or stored.
- Every raw response body is captured for evidence.
- Timeouts, auth failures, TLS errors and malformed JSON are explicit.
"""

from __future__ import annotations

import requests
from requests.exceptions import RequestException, SSLError, Timeout


class ToolError(Exception):
    """A tool/connection error (exit code 3), distinct from a check FAIL."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind  # connection | auth | tls | timeout | malformed | http
        self.message = message


class RedfishClient:
    def __init__(
        self,
        base_url: str,
        username: str | None = None,
        password: str | None = None,
        verify_tls: bool = True,
        timeout: float = 15.0,
        retries: int = 2,
        use_expand: bool = True,
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.retries = retries
        self.session = requests.Session()
        self.session.verify = verify_tls
        if username:
            self.session.auth = (username, password or "")
        self.raw: dict[str, dict] = {}  # uri -> parsed JSON body (evidence)
        self.http_status: dict[str, int] = {}
        self.request_count = 0
        # $expand state: set from the service root by the collector.
        self.use_expand = use_expand
        self.expand_supported = False
        self.expand_levels = False
        self.expand_max_levels: int | None = None
        self.expand_failed = False  # stop trying for this host
        self.expand_queries = 0

    def set_expand_support(self, root: dict) -> None:
        """Record ProtocolFeaturesSupported.ExpandQuery from the root."""
        eq = (root.get("ProtocolFeaturesSupported") or {}).get(
            "ExpandQuery") or {}
        self.expand_supported = bool(eq.get("ExpandAll"))
        self.expand_levels = bool(eq.get("Levels"))
        max_levels = eq.get("MaxLevels")
        self.expand_max_levels = max_levels if isinstance(
            max_levels, int) else None

    @property
    def uses_https(self) -> bool:
        return self.base_url.lower().startswith("https://")

    def get(self, uri: str) -> dict | None:
        """GET a Redfish URI. Returns parsed JSON, or None on 404.

        Raises ToolError for connection/auth/TLS/timeout/malformed cases.
        """
        if not uri.startswith("/"):
            uri = "/" + uri
        url = self.base_url + uri
        last_exc: Exception | None = None
        for _ in range(self.retries + 1):
            try:
                resp = self.session.get(url, timeout=self.timeout)
                self.request_count += 1
                break
            except SSLError as exc:
                raise ToolError("tls", f"TLS error fetching {uri}: {exc}") from exc
            except Timeout as exc:
                last_exc = exc
                continue
            except RequestException as exc:
                last_exc = exc
                continue
        else:
            raise ToolError(
                "connection", f"Could not reach {uri} after retries: {last_exc}"
            )
        self.http_status[uri] = resp.status_code
        if resp.status_code == 404:
            return None
        if resp.status_code in (401, 403):
            raise ToolError(
                "auth",
                f"HTTP {resp.status_code} on {uri}: credentials rejected or "
                "insufficient privilege",
            )
        if resp.status_code >= 400:
            raise ToolError("http", f"HTTP {resp.status_code} on {uri}")
        try:
            body = resp.json()
        except ValueError as exc:
            raise ToolError("malformed", f"Malformed JSON from {uri}") from exc
        if not isinstance(body, dict):
            raise ToolError("malformed", f"Non-object JSON from {uri}")
        self.raw[uri] = body
        return body

    @staticmethod
    def _fully_expanded(members: list) -> bool:
        return bool(members) and all(
            isinstance(m, dict) and "@odata.type" in m for m in members)

    def get_collection_members(self, uri: str) -> list[dict]:
        """Fetch a collection's members.

        When the service root advertised ExpandAll (and --no-expand
        was not given), the collection is requested once with
        ?$expand=.($levels=1) and fully expanded members are used
        as-is. If that request errors or returns unexpanded links,
        expansion is disabled for this host and the fallback is a
        plain collection GET plus per-member GETs. Returns [] when
        the collection itself is absent (404) so callers can SKIP
        with a reason.
        """
        if self.use_expand and self.expand_supported \
                and not self.expand_failed:
            self.expand_queries += 1
            try:
                coll = self.get(uri + "?$expand=.($levels=1)")
            except ToolError:
                coll = None
                self.expand_failed = True
            if coll is not None:
                members = coll.get("Members", [])
                if self._fully_expanded(members) or not members:
                    self.raw[uri] = coll
                    self.raw.pop(uri + "?$expand=.($levels=1)", None)
                    return members
                self.expand_failed = True  # links only: stop trying
        coll = self.get(uri)
        if coll is None:
            return []
        members = coll.get("Members", [])
        if self._fully_expanded(members):
            return members  # server already expanded members inline
        out: list[dict] = []
        for m in members:
            mid = m.get("@odata.id") if isinstance(m, dict) else None
            if not mid:
                continue
            body = self.get(mid)
            if body is not None:
                out.append(body)
        return out
