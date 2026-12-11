from contextlib import contextmanager
from datetime import date, datetime, time, timezone
import threading
import time as time_mod
from typing import Any
import httpx
import jwt


FIRESTORE_SCOPE = "https://www.googleapis.com/auth/datastore"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"

_TOKEN_LOCK = threading.Lock()
_TOKEN_CACHE: dict[tuple[str, str], tuple[str, float]] = {}

_COLL_LOCK = threading.Lock()
_COLL_CACHE: dict[tuple[str, str, str], tuple[dict[str, dict[str, Any]], float]] = {}
_COLL_CACHE_TTL_SECONDS = 120.0

_ORIGINAL_HTTPX_CLIENT = httpx.Client
_CLIENT_LOCK = threading.Lock()
_SHARED_HTTP_CLIENT: httpx.Client | None = None


def _can_use_live_cache() -> bool:
    return httpx.Client is _ORIGINAL_HTTPX_CLIENT


@contextmanager
def _firestore_http_client():
    """Reuse a keep-alive httpx.Client in production while honoring test monkeypatches."""
    global _SHARED_HTTP_CLIENT
    if httpx.Client is _ORIGINAL_HTTPX_CLIENT:
        if _SHARED_HTTP_CLIENT is None or _SHARED_HTTP_CLIENT.is_closed:
            with _CLIENT_LOCK:
                if _SHARED_HTTP_CLIENT is None or _SHARED_HTTP_CLIENT.is_closed:
                    _SHARED_HTTP_CLIENT = _ORIGINAL_HTTPX_CLIENT(
                        timeout=20.0,
                        limits=httpx.Limits(
                            max_keepalive_connections=10,
                            max_connections=20,
                        ),
                    )
        yield _SHARED_HTTP_CLIENT
        return

    with httpx.Client(timeout=20.0) as patched_client:
        yield patched_client


def _encode_value(value: Any) -> dict[str, Any]:
    if value is None:
        return {"nullValue": None}
    if isinstance(value, bool):
        return {"booleanValue": value}
    if isinstance(value, int):
        return {"integerValue": str(value)}
    if isinstance(value, float):
        return {"doubleValue": value}
    if isinstance(value, (datetime, date, time)):
        return {"stringValue": value.isoformat()}
    if isinstance(value, (list, tuple)):
        return {"arrayValue": {"values": [_encode_value(item) for item in value]}}
    if isinstance(value, dict):
        return {
            "mapValue": {
                "fields": {str(k): _encode_value(v) for k, v in value.items()}
            }
        }
    return {"stringValue": str(value)}


def _decode_value(raw: dict[str, Any]) -> Any:
    if "nullValue" in raw:
        return None
    if "booleanValue" in raw:
        return bool(raw["booleanValue"])
    if "integerValue" in raw:
        return int(raw["integerValue"])
    if "doubleValue" in raw:
        return float(raw["doubleValue"])
    if "stringValue" in raw:
        return raw["stringValue"]
    if "timestampValue" in raw:
        return raw["timestampValue"]
    if "arrayValue" in raw:
        values = raw["arrayValue"].get("values", [])
        return [_decode_value(v) for v in values]
    if "mapValue" in raw:
        fields = raw["mapValue"].get("fields", {})
        return {k: _decode_value(v) for k, v in fields.items()}
    return None


def _encode_fields(data: dict[str, Any]) -> dict[str, Any]:
    return {str(k): _encode_value(v) for k, v in data.items()}


def _decode_document(doc: dict[str, Any]) -> dict[str, Any]:
    fields = doc.get("fields", {})
    decoded = {k: _decode_value(v) for k, v in fields.items()}
    if "id" not in decoded and "name" in doc:
        raw_id = doc["name"].rsplit("/", 1)[-1]
        decoded["id"] = int(raw_id) if raw_id.isdigit() else raw_id
    return decoded


class FirestoreRestClient:
    """Lightweight Google Cloud Firestore REST v1 client using Service Account OAuth2."""

    def __init__(
        self,
        *,
        project_id: str,
        client_email: str,
        private_key: str,
        database_id: str = "(default)",
    ) -> None:
        self.project_id = project_id
        self.client_email = client_email
        self.private_key = private_key
        self.database_id = database_id or "(default)"
        self.docs_base = (
            f"https://firestore.googleapis.com/v1/projects/{self.project_id}"
            f"/databases/{self.database_id}/documents"
        )
        self.doc_name_prefix = (
            f"projects/{self.project_id}/databases/{self.database_id}/documents"
        )

    def _get_access_token(self, client: httpx.Client) -> str:
        cache_key = (self.project_id, self.client_email)
        now = time_mod.time()
        with _TOKEN_LOCK:
            cached = _TOKEN_CACHE.get(cache_key)
            if cached and cached[1] - 60 > now:
                return cached[0]

        iat = int(now)
        assertion_payload = {
            "iss": self.client_email,
            "sub": self.client_email,
            "aud": GOOGLE_TOKEN_URL,
            "scope": FIRESTORE_SCOPE,
            "iat": iat,
            "exp": iat + 3600,
        }
        assertion = jwt.encode(assertion_payload, self.private_key, algorithm="RS256")
        res = client.post(
            GOOGLE_TOKEN_URL,
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": assertion,
            },
        )
        res.raise_for_status()
        body = res.json()
        token = body["access_token"]
        expires_in = int(body.get("expires_in", 3600))
        with _TOKEN_LOCK:
            _TOKEN_CACHE[cache_key] = (token, now + expires_in)
        return token

    def _headers(self, client: httpx.Client) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._get_access_token(client)}"}

    def next_sequence(self, counter_name: str) -> int:
        return self.next_sequences_batch([counter_name])[0]

    def next_sequences_batch(self, counter_names: list[str]) -> list[int]:
        if not counter_names:
            return []
        writes = [
            {
                "transform": {
                    "document": f"{self.doc_name_prefix}/counters/{counter_name}",
                    "fieldTransforms": [
                        {
                            "fieldPath": "seq",
                            "increment": {"integerValue": "1"},
                        }
                    ],
                }
            }
            for counter_name in counter_names
        ]
        with _firestore_http_client() as client:
            res = client.post(
                f"{self.docs_base}:commit",
                headers=self._headers(client),
                json={"writes": writes},
            )
            res.raise_for_status()
            data = res.json()
            return [
                int(result["transformResults"][0]["integerValue"])
                for result in data["writeResults"]
            ]

    def get_doc(self, collection: str, doc_id: str | int) -> dict[str, Any] | None:
        doc_key = str(doc_id)
        if _can_use_live_cache():
            cache_key = (self.project_id, self.database_id, collection)
            now = time_mod.time()
            with _COLL_LOCK:
                cached = _COLL_CACHE.get(cache_key)
                if cached and cached[1] > now:
                    found = cached[0].get(doc_key)
                    return dict(found) if found is not None else None

        with _firestore_http_client() as client:
            res = client.get(
                f"{self.docs_base}/{collection}/{doc_id}",
                headers=self._headers(client),
            )
            if res.status_code == 404:
                return None
            res.raise_for_status()
            decoded = _decode_document(res.json())
            if _can_use_live_cache():
                cache_key = (self.project_id, self.database_id, collection)
                now = time_mod.time()
                with _COLL_LOCK:
                    cached = _COLL_CACHE.get(cache_key)
                    if cached and cached[1] > now:
                        cached[0][doc_key] = dict(decoded)
            return decoded

    def list_docs(self, collection: str) -> list[dict[str, Any]]:
        if _can_use_live_cache():
            cache_key = (self.project_id, self.database_id, collection)
            now = time_mod.time()
            with _COLL_LOCK:
                cached = _COLL_CACHE.get(cache_key)
                if cached and cached[1] > now:
                    return [dict(item) for item in cached[0].values()]

        docs: list[dict[str, Any]] = []
        page_token: str | None = None
        with _firestore_http_client() as client:
            headers = self._headers(client)
            while True:
                params: dict[str, Any] = {"pageSize": 300}
                if page_token:
                    params["pageToken"] = page_token
                res = client.get(
                    f"{self.docs_base}/{collection}",
                    params=params,
                    headers=headers,
                )
                if res.status_code == 404:
                    docs = []
                    break
                res.raise_for_status()
                body = res.json()
                for item in body.get("documents", []):
                    docs.append(_decode_document(item))
                page_token = body.get("nextPageToken")
                if not page_token:
                    break
        if _can_use_live_cache():
            cache_key = (self.project_id, self.database_id, collection)
            by_id = {
                str(d.get("id")): dict(d)
                for d in docs
                if d.get("id") is not None
            }
            if len(by_id) == len(docs):
                with _COLL_LOCK:
                    _COLL_CACHE[cache_key] = (
                        by_id,
                        time_mod.time() + _COLL_CACHE_TTL_SECONDS,
                    )
        return docs

    def set_doc(
        self, collection: str, doc_id: str | int, data: dict[str, Any]
    ) -> dict[str, Any]:
        with _firestore_http_client() as client:
            res = client.patch(
                f"{self.docs_base}/{collection}/{doc_id}",
                headers=self._headers(client),
                json={"fields": _encode_fields(data)},
            )
            res.raise_for_status()
            result = _decode_document(res.json()) if res.text else dict(data)
        if _can_use_live_cache():
            cache_key = (self.project_id, self.database_id, collection)
            doc_key = str(doc_id)
            now = time_mod.time()
            with _COLL_LOCK:
                cached = _COLL_CACHE.get(cache_key)
                if cached and cached[1] > now:
                    cached[0][doc_key] = dict(result)
        return result

    def delete_doc(self, collection: str, doc_id: str | int) -> None:
        with _firestore_http_client() as client:
            res = client.delete(
                f"{self.docs_base}/{collection}/{doc_id}",
                headers=self._headers(client),
            )
            if res.status_code != 404:
                res.raise_for_status()
        if _can_use_live_cache():
            cache_key = (self.project_id, self.database_id, collection)
            doc_key = str(doc_id)
            with _COLL_LOCK:
                cached = _COLL_CACHE.get(cache_key)
                if cached:
                    cached[0].pop(doc_key, None)
