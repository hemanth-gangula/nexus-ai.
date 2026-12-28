"""Importing a dataset from a PostgreSQL query or a web API.

No real network: address lookups, the HTTP server and the database
connection are fakes, so these tests check what the server sends, what it
refuses and what dataset comes out. A real PostgreSQL import is checked by
hand against Neon (see TEST_EVIDENCE.md).
"""

import json
import socket
from decimal import Decimal
from types import SimpleNamespace

import httpx
import psycopg
import pytest

from app.core.config import get_settings
from app.ingestion import remote_sources
from app.ingestion.remote_sources import (
    RemoteImportError,
    check_read_only_query,
    postgres_target,
    resolve_host,
)
from tests.org_helpers import add_member, auth, register

PUBLIC_IP = "93.184.216.34"


def _lookup(mapping: dict[str, str]):
    def fake(host, port, type=0):
        if host not in mapping:
            raise socket.gaierror("not found")
        family = socket.AF_INET6 if ":" in mapping[host] else socket.AF_INET
        return [(family, socket.SOCK_STREAM, 6, "", (mapping[host], port))]

    return fake


@pytest.fixture
def public_dns(monkeypatch):
    monkeypatch.setattr(remote_sources, "_getaddrinfo", _lookup({"api.example.com": PUBLIC_IP, "db.example.com": PUBLIC_IP}))


@pytest.fixture
def private_blocked(monkeypatch):
    monkeypatch.setattr(get_settings(), "import_allow_private_hosts", False)


def _serve(monkeypatch, handler):
    seen: list[httpx.Request] = []

    def record(request):
        seen.append(request)
        return handler(request)

    monkeypatch.setattr(remote_sources, "_http_transport", httpx.MockTransport(record))
    return seen


# ---------- rules ----------


@pytest.mark.parametrize(
    "query",
    [
        "SELECT * FROM orders",
        "select id, total from orders where total > 10;",
        "WITH recent AS (SELECT * FROM orders) SELECT count(*) FROM recent",
        "SELECT 1 AS a UNION ALL SELECT 2",
    ],
)
def test_select_queries_pass(query):
    assert check_read_only_query(query) == query.strip().rstrip(";").strip()


@pytest.mark.parametrize(
    "query, message",
    [
        ("", "Write the SELECT query"),
        ("DELETE FROM orders", "Only SELECT"),
        ("UPDATE orders SET total = 0", "Only SELECT"),
        ("DROP TABLE orders", "Only SELECT"),
        ("SELECT 1; DROP TABLE orders", "one query only"),
        ("WITH gone AS (DELETE FROM orders RETURNING *) SELECT * FROM gone", "Only SELECT"),
        ("SELECT * INTO copy_of_orders FROM orders", "Only SELECT"),
    ],
)
def test_other_statements_are_refused(query, message):
    with pytest.raises(RemoteImportError, match=message):
        check_read_only_query(query)


def test_connection_string_keeps_only_safe_options():
    target = postgres_target(
        "postgresql://reader:s3cret@ep-cool-1.eu.aws.neon.tech/shop"
        "?sslmode=require&channel_binding=require&sslrootcert=/etc/passwd&hostaddr=10.0.0.1&options=-c%20x%3D1"
    )
    assert (target.host, target.port, target.dbname, target.user, target.password) == (
        "ep-cool-1.eu.aws.neon.tech", 5432, "shop", "reader", "s3cret"
    )
    assert target.sslmode == "require" and target.channel_binding == "require"
    assert target.label == "PostgreSQL ep-cool-1.eu.aws.neon.tech/shop"
    assert not hasattr(target, "hostaddr") and "sslrootcert" not in repr(target)

    # Separate fields fill in what the string leaves out; verify-full needs a
    # certificate file this server doesn't have, so it becomes require.
    target = postgres_target("postgresql://db.example.com:6543/", database="shop", username="r", sslmode="verify-full")
    assert (target.port, target.dbname, target.user, target.sslmode) == (6543, "shop", "r", "require")


@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({"connection_url": "not a url ===="}, "couldn't be read"),
        ({"host": "/var/run/postgresql", "database": "d", "username": "u"}, "one server address"),
        ({"host": "a.com,b.com", "database": "d", "username": "u"}, "one server address"),
        ({"host": "db.example.com", "username": "u"}, "database name"),
        ({"host": "db.example.com", "database": "d"}, "user name"),
        ({"host": "db.example.com", "database": "d", "username": "u", "port": 70000}, "between 1 and 65535"),
    ],
)
def test_incomplete_connections_say_what_is_missing(kwargs, message):
    with pytest.raises(RemoteImportError, match=message):
        postgres_target(**kwargs)


@pytest.mark.parametrize(
    "address", ["127.0.0.1", "10.0.0.5", "192.168.1.20", "169.254.169.254", "100.64.0.1", "::1", "::ffff:127.0.0.1", "fd00::1"]
)
def test_private_addresses_are_refused_in_production(monkeypatch, private_blocked, address):
    monkeypatch.setattr(remote_sources, "_getaddrinfo", _lookup({"inside.example.com": address}))
    with pytest.raises(RemoteImportError, match="private network"):
        resolve_host("inside.example.com", 443)


def test_public_addresses_pass_and_private_ones_are_allowed_when_configured(monkeypatch):
    monkeypatch.setattr(remote_sources, "_getaddrinfo", _lookup({"api.example.com": PUBLIC_IP, "localhost": "127.0.0.1"}))
    monkeypatch.setattr(get_settings(), "import_allow_private_hosts", False)
    assert resolve_host("api.example.com", 443) == PUBLIC_IP
    monkeypatch.setattr(get_settings(), "import_allow_private_hosts", True)
    assert resolve_host("localhost", 5432) == "127.0.0.1"
    with pytest.raises(RemoteImportError, match="Couldn't find the server 'nowhere.example.com'"):
        resolve_host("nowhere.example.com", 443)


def test_private_hosts_default_to_allowed_only_outside_production(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "import_allow_private_hosts", None)
    monkeypatch.setattr(settings, "app_env", "production")
    assert settings.private_hosts_allowed is False
    monkeypatch.setattr(settings, "app_env", "development")
    assert settings.private_hosts_allowed is True


# ---------- web API ----------

ORDERS = {
    "meta": {"page": 1},
    "data": [
        {"id": 1, "customer": {"name": "Ada", "country": "UK"}, "total": 120.5, "tags": ["new"]},
        {"id": 2, "customer": {"name": "Lin", "country": "SG"}, "total": 80.0, "tags": []},
        {"id": 3, "customer": {"name": "Sam", "country": "US"}, "total": 42.25, "tags": ["vip", "repeat"]},
    ],
}


async def test_api_import_makes_a_dataset_from_nested_json(async_client, db_session, monkeypatch, tmp_path, public_dns, private_blocked):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    seen = _serve(monkeypatch, lambda request: httpx.Response(200, json=ORDERS))
    token, org = await register(async_client, "api-import@example.com")
    body = {
        "organization_id": org, "url": "https://api.example.com/v1/orders?page=1&key=abc",
        "header_name": "Authorization", "header_value": "Bearer top-secret",
    }

    preview = await async_client.post("/api/v1/ingestion/import/api/preview", headers=auth(token), json=body)
    assert preview.status_code == 200, preview.text
    assert preview.json()["columns"] == ["id", "total", "tags", "customer.name", "customer.country"]
    assert preview.json()["total_rows"] == 3 and preview.json()["source"] == "api.example.com/v1/orders"
    assert preview.json()["rows"][2]["tags"] == '["vip", "repeat"]'

    # The connection went to the checked address, with the real name for
    # the Host header and TLS, and the header the user gave.
    request = seen[0]
    assert request.url.host == PUBLIC_IP and request.url.path == "/v1/orders" and request.url.params["key"] == "abc"
    assert request.headers["Host"] == "api.example.com"
    assert request.extensions["sni_hostname"] == "api.example.com"
    assert request.headers["Authorization"] == "Bearer top-secret"

    r = await async_client.post("/api/v1/ingestion/import/api", headers=auth(token), json=body)
    assert r.status_code == 201, r.text
    dataset = r.json()["dataset"]
    assert dataset["name"] == "orders" and dataset["source_type"] == "api" and dataset["row_count"] == 3
    assert r.json()["import_record"]["message"] == "3/3 rows imported successfully from api.example.com/v1/orders"

    # Every feature reads it like an uploaded CSV.
    rows = await async_client.get(f"/api/v1/ingestion/datasets/{dataset['id']}/preview", headers=auth(token),
                                  params={"organization_id": org})
    assert rows.status_code == 200, rows.text
    assert rows.json()["rows"][0]["customer.name"] == "Ada"
    profile = await async_client.get(f"/api/v1/profiling/datasets/{dataset['id']}", headers=auth(token),
                                     params={"organization_id": org})
    assert profile.status_code == 200, profile.text

    # The audit log says where it came from, without the key or the query string.
    log = (await async_client.get(f"/api/v1/organizations/{org}/audit-logs", headers=auth(token))).json()["items"]
    entry = next(e for e in log if e["action"] == "dataset.imported")
    assert entry["details"]["address"] == "api.example.com/v1/orders"
    assert "top-secret" not in json.dumps(log) and "key=abc" not in json.dumps(log)


@pytest.mark.parametrize(
    "answer, records_path, expected",
    [
        ([{"a": 1}, {"a": 2}], None, 2),  # a plain list
        ({"results": {"items": [{"a": 1}]}}, None, 1),  # one level down
        ({"page": {"rows": [{"a": 1}, {"a": 2}, {"a": 3}]}}, "page.rows", 3),
        ({"name": "only one"}, None, 1),  # one object, one row
        ([1, 2, 3], None, 3),  # plain values become a "value" column
    ],
)
async def test_api_records_are_found(async_client, monkeypatch, public_dns, answer, records_path, expected):
    _serve(monkeypatch, lambda request: httpx.Response(200, json=answer))
    token, org = await register(async_client, "api-shapes@example.com")
    r = await async_client.post(
        "/api/v1/ingestion/import/api/preview", headers=auth(token),
        json={"organization_id": org, "url": "https://api.example.com/x", "records_path": records_path},
    )
    assert r.status_code == 200, r.text
    assert r.json()["total_rows"] == expected


async def test_api_csv_answers_are_read_as_csv(async_client, monkeypatch, public_dns):
    _serve(monkeypatch, lambda request: httpx.Response(
        200, content=b"region,revenue\nEast,10\nWest,20\n", headers={"content-type": "text/csv; charset=utf-8"}
    ))
    token, org = await register(async_client, "api-csv@example.com")
    r = await async_client.post("/api/v1/ingestion/import/api/preview", headers=auth(token),
                                json={"organization_id": org, "url": "https://api.example.com/export"})
    assert r.status_code == 200, r.text
    assert r.json()["columns"] == ["region", "revenue"] and r.json()["total_rows"] == 2


@pytest.mark.parametrize(
    "response, body_extra, message",
    [
        (httpx.Response(401), {}, "answered 401 Unauthorized. Check the header"),
        (httpx.Response(404), {}, "answered 404 Not Found. Check the address"),
        (httpx.Response(302, headers={"location": "https://other.example.com/"}), {},
         "redirected to https://other.example.com/"),
        (httpx.Response(200, content=b"<html>hello</html>", headers={"content-type": "text/html"}), {},
         "isn't JSON or CSV"),
        (httpx.Response(200, json={"a": [{"x": 1}], "b": [{"y": 2}]}), {}, r"several lists \(a, b\)"),
        (httpx.Response(200, json={"data": []}), {"records_path": "data"}, "empty"),
        (httpx.Response(200, json={"data": [{"x": 1}]}), {"records_path": "rows"}, "nothing at 'rows'. Its top level has: data"),
    ],
)
async def test_api_problems_are_explained(async_client, monkeypatch, public_dns, response, body_extra, message):
    _serve(monkeypatch, lambda request: response)
    token, org = await register(async_client, "api-problems@example.com")
    r = await async_client.post("/api/v1/ingestion/import/api/preview", headers=auth(token),
                                json={"organization_id": org, "url": "https://api.example.com/x", **body_extra})
    assert r.status_code == 422, r.text
    assert __import__("re").search(message, r.json()["detail"]), r.json()["detail"]


@pytest.mark.parametrize(
    "body, message",
    [
        ({"url": "ftp://api.example.com/file"}, "must start with https://"),
        ({"url": "https://user:pw@api.example.com/x"}, "in the header, not in the address"),
        ({"url": "https://api.example.com/x", "header_name": "Host", "header_value": "x"}, "can't be used as a header name"),
        ({"url": "https://api.example.com/x", "header_name": "X-Key", "header_value": "a\r\nInjected: 1"}, "header's value"),
        ({"url": "https://inside.example.com/x"}, "private network"),
    ],
)
async def test_unsafe_api_requests_are_refused_before_connecting(async_client, monkeypatch, private_blocked, body, message):
    monkeypatch.setattr(remote_sources, "_getaddrinfo", _lookup({"api.example.com": PUBLIC_IP, "inside.example.com": "10.1.2.3"}))
    seen = _serve(monkeypatch, lambda request: httpx.Response(200, json=[{"a": 1}]))
    token, org = await register(async_client, "api-unsafe@example.com")
    r = await async_client.post("/api/v1/ingestion/import/api/preview", headers=auth(token),
                                json={"organization_id": org, **body})
    assert r.status_code == 422, r.text
    assert message in r.json()["detail"]
    assert seen == []


async def test_api_answers_over_the_size_limit_are_refused(async_client, monkeypatch, public_dns):
    monkeypatch.setattr(get_settings(), "max_upload_size_mb", 1)
    _serve(monkeypatch, lambda request: httpx.Response(200, content=b"[" + b'{"a": 1},' * 200_000 + b'{"a": 1}]'))
    token, org = await register(async_client, "api-big@example.com")
    r = await async_client.post("/api/v1/ingestion/import/api/preview", headers=auth(token),
                                json={"organization_id": org, "url": "https://api.example.com/x"})
    assert r.status_code == 422 and "bigger than the 1MB import limit" in r.json()["detail"]


# ---------- PostgreSQL ----------


class _FakeCursor:
    def __init__(self, conn):
        self.conn = conn
        self.position = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql):
        self.conn.queries.append(sql)
        if self.conn.fail_with:
            raise self.conn.fail_with

    @property
    def description(self):
        return [SimpleNamespace(name=c) for c in self.conn.columns]

    def fetchmany(self, size):
        batch = self.conn.rows[self.position:self.position + size]
        self.position += size
        return batch


class _FakeConnection:
    def __init__(self, columns, rows, fail_with=None):
        self.columns, self.rows, self.fail_with = columns, rows, fail_with
        self.read_only = False
        self.statements: list[str] = []
        self.queries: list[str] = []
        self.cursor_names: list[str | None] = []
        self.closed = False

    def execute(self, sql):
        assert self.read_only, "read-only must be on before the first statement"
        self.statements.append(sql)

    def cursor(self, name=None):
        self.cursor_names.append(name)
        return _FakeCursor(self)

    def rollback(self):
        pass

    def close(self):
        self.closed = True


def _database(monkeypatch, connection=None, error=None):
    calls: list[dict] = []

    def connect(**kwargs):
        calls.append(kwargs)
        if error:
            raise error
        return connection

    monkeypatch.setattr(remote_sources.psycopg, "connect", connect)
    return calls


def _db_body(org, **extra):
    return {
        "organization_id": org,
        "connection": {"host": "db.example.com", "database": "shop", "username": "reader", "password": "pw-123"},
        "query": "SELECT region, revenue FROM sales",
        **extra,
    }


async def test_database_import_runs_read_only_and_makes_a_dataset(async_client, monkeypatch, tmp_path, public_dns, private_blocked):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    conn = _FakeConnection(["region", "revenue"], [("East", Decimal("10.50")), ("West", Decimal("20.25")), ("North", None)])
    calls = _database(monkeypatch, conn)
    token, org = await register(async_client, "db-import@example.com")

    r = await async_client.post("/api/v1/ingestion/import/database", headers=auth(token),
                                json=_db_body(org, dataset_name="Sales by region"))
    assert r.status_code == 201, r.text
    dataset = r.json()["dataset"]
    assert dataset["name"] == "Sales by region" and dataset["source_type"] == "postgres" and dataset["row_count"] == 3
    assert r.json()["import_record"]["message"] == "3/3 rows imported successfully from PostgreSQL db.example.com/shop"
    assert {c["name"]: c["inferred_type"] for c in dataset["columns"]}["revenue"] in ("float", "integer")

    # Connected to the checked address, keeping the name for TLS, with a time limit.
    assert calls[0]["hostaddr"] == PUBLIC_IP and calls[0]["host"] == "db.example.com"
    assert calls[0]["password"] == "pw-123" and calls[0]["connect_timeout"] == 10
    assert calls[0]["sslmode"] == "prefer"
    # Read-only transaction, statement time limit, server-side cursor, the query as written.
    assert conn.read_only is True and conn.statements == ["SET LOCAL statement_timeout = '60s'"]
    assert conn.cursor_names == ["nexus_import"] and conn.queries == ["SELECT region, revenue FROM sales"]
    assert conn.closed

    log = (await async_client.get(f"/api/v1/organizations/{org}/audit-logs", headers=auth(token))).json()["items"]
    entry = next(e for e in log if e["action"] == "dataset.imported")
    assert entry["details"]["host"] == "db.example.com" and entry["details"]["query"] == "SELECT region, revenue FROM sales"
    assert "pw-123" not in json.dumps(log)


async def test_database_preview_reads_only_the_first_rows(async_client, monkeypatch, public_dns):
    conn = _FakeConnection(["n"], [(i,) for i in range(5)])
    _database(monkeypatch, conn)
    token, org = await register(async_client, "db-preview@example.com")
    r = await async_client.post("/api/v1/ingestion/import/database/preview", headers=auth(token),
                                json=_db_body(org, query="SELECT n FROM numbers;"))
    assert r.status_code == 200, r.text
    assert conn.queries == ["SELECT * FROM (SELECT n FROM numbers) AS nexus_preview LIMIT 20"]
    assert r.json()["columns"] == ["n"] and r.json()["total_rows"] is None
    assert r.json()["source"] == "PostgreSQL db.example.com/shop"


async def test_database_results_over_the_row_limit_are_refused(async_client, monkeypatch, public_dns):
    monkeypatch.setattr(get_settings(), "import_max_rows", 3)
    _database(monkeypatch, _FakeConnection(["n"], [(i,) for i in range(4)]))
    token, org = await register(async_client, "db-limit@example.com")
    r = await async_client.post("/api/v1/ingestion/import/database", headers=auth(token), json=_db_body(org))
    assert r.status_code == 422
    assert "more than 3 rows" in r.json()["detail"] and "WHERE or LIMIT" in r.json()["detail"]


@pytest.mark.parametrize(
    "error, message",
    [
        (psycopg.errors.ReadOnlySqlTransaction("cannot execute UPDATE in a read-only transaction"), "Only SELECT"),
        (psycopg.errors.QueryCanceled("canceling statement due to statement timeout"), "longer than 60 seconds"),
        (psycopg.errors.UndefinedTable('relation "sales" does not exist\nLINE 1: ...'), 'refused the query: relation "sales" does not exist'),
    ],
)
async def test_database_query_errors_are_explained(async_client, monkeypatch, public_dns, error, message):
    _database(monkeypatch, _FakeConnection(["n"], [], fail_with=error))
    token, org = await register(async_client, "db-errors@example.com")
    r = await async_client.post("/api/v1/ingestion/import/database", headers=auth(token), json=_db_body(org))
    assert r.status_code == 422 and message in r.json()["detail"], r.text


async def test_database_connection_failures_and_unsafe_targets(async_client, monkeypatch, private_blocked):
    monkeypatch.setattr(remote_sources, "_getaddrinfo", _lookup({"db.example.com": PUBLIC_IP, "inside.example.com": "10.0.0.9"}))
    calls = _database(monkeypatch, error=psycopg.OperationalError(
        'connection failed: FATAL:  password authentication failed for user "reader"\nmore detail'
    ))
    token, org = await register(async_client, "db-fail@example.com")
    r = await async_client.post("/api/v1/ingestion/import/database", headers=auth(token), json=_db_body(org))
    assert r.status_code == 422
    assert r.json()["detail"] == (
        'Couldn\'t connect to db.example.com: connection failed: FATAL:  password authentication failed for user "reader"'
    )

    calls.clear()
    body = _db_body(org)
    body["connection"]["host"] = "inside.example.com"
    r = await async_client.post("/api/v1/ingestion/import/database", headers=auth(token), json=body)
    assert r.status_code == 422 and "private network" in r.json()["detail"] and calls == []

    r = await async_client.post("/api/v1/ingestion/import/database", headers=auth(token),
                                json=_db_body(org, query="DELETE FROM sales"))
    assert r.status_code == 422 and "Only SELECT" in r.json()["detail"] and calls == []


async def test_viewers_cannot_import(async_client, monkeypatch, public_dns):
    seen = _serve(monkeypatch, lambda request: httpx.Response(200, json=[{"a": 1}]))
    calls = _database(monkeypatch, _FakeConnection(["n"], [(1,)]))
    owner, org = await register(async_client, "import-owner@example.com")
    viewer = await add_member(async_client, owner, org, "import-viewer@example.com", "viewer")
    for path, body in [
        ("/api/v1/ingestion/import/api/preview", {"organization_id": org, "url": "https://api.example.com/x"}),
        ("/api/v1/ingestion/import/api", {"organization_id": org, "url": "https://api.example.com/x"}),
        ("/api/v1/ingestion/import/database/preview", _db_body(org)),
        ("/api/v1/ingestion/import/database", _db_body(org)),
    ]:
        r = await async_client.post(path, headers=auth(viewer), json=body)
        assert r.status_code == 403, (path, r.text)
    assert seen == [] and calls == []
