"""Fetching a table from somewhere other than an uploaded file: a PostgreSQL
query or a web API (JSON or CSV). The result becomes a dataset through the
same pipeline as an upload (`IngestionService.import_frame`).

Both make the server connect where a user says, so:
- the address is resolved once and refused if it is on a private network
  (unless `IMPORT_ALLOW_PRIVATE_HOSTS`, the default outside production),
  and the connection goes to that resolved address, so a name can't point
  somewhere else between the check and the connection;
- connection options that read files on the server (certificates, service
  files) or pick another address are dropped;
- the SQL must be one SELECT, and it runs in a read-only transaction with a
  time limit, through a server-side cursor so a huge result stops at the
  row limit instead of filling memory;
- API answers are capped at the upload size limit, redirects aren't followed,
  and proxies from the environment aren't used.

Passwords, connection strings and API headers are used for the one request
and never stored or logged. Every error here is a `RemoteImportError` with a
message meant for the person importing.
"""

import ipaddress
import json
import re
import socket
import uuid
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

import httpx
import pandas as pd
import psycopg
import sqlglot
from psycopg.conninfo import conninfo_to_dict
from sqlglot import exp

from app.core.config import get_settings
from app.ingestion.parsers import FileParseError, parse_csv

CONNECT_TIMEOUT_SECONDS = 10
QUERY_TIMEOUT_SECONDS = 60
API_TIMEOUT_SECONDS = 20
FETCH_BATCH = 5000
PREVIEW_ROWS = 20

_SSL_MODES = {"disable", "allow", "prefer", "require"}
_FORBIDDEN_HEADERS = {"host", "content-length", "transfer-encoding", "connection", "upgrade"}
_HEADER_NAME = re.compile(r"^[A-Za-z0-9-]{1,100}$")
_WRITE_EXPRESSIONS = tuple(
    getattr(exp, name)
    for name in ("Insert", "Update", "Delete", "Merge", "Create", "Drop", "Alter", "AlterTable", "Command", "Into")
    if hasattr(exp, name)
)


# Swapped in tests: the address lookup and the HTTP transport (None = real network).
_getaddrinfo = socket.getaddrinfo
_http_transport: httpx.BaseTransport | None = None


class RemoteImportError(Exception):
    """A problem the person importing can fix; the message says how."""


# ---------- addresses ----------


def _is_public(ip_text: str) -> bool:
    ip = ipaddress.ip_address(ip_text.split("%", 1)[0])
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def resolve_host(host: str, port: int) -> str:
    """The address to connect to, refused if it's on a private network."""
    try:
        infos = _getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        raise RemoteImportError(f"Couldn't find the server '{host}'. Check the address.") from None
    addresses = [info[4][0] for info in infos]
    if not addresses:
        raise RemoteImportError(f"Couldn't find the server '{host}'. Check the address.")
    if not get_settings().private_hosts_allowed and not all(_is_public(a) for a in addresses):
        raise RemoteImportError(
            f"'{host}' is on a private network. This server only imports from public addresses."
        )
    return addresses[0]


# ---------- PostgreSQL ----------


@dataclass(frozen=True)
class PostgresTarget:
    host: str
    port: int
    dbname: str
    user: str
    password: str | None
    sslmode: str
    channel_binding: str | None = None

    @property
    def label(self) -> str:
        return f"PostgreSQL {self.host}/{self.dbname}"


def postgres_target(
    connection_url: str | None = None,
    host: str | None = None,
    port: int | None = None,
    database: str | None = None,
    username: str | None = None,
    password: str | None = None,
    sslmode: str | None = None,
) -> PostgresTarget:
    """From a connection string (as Neon, Supabase or RDS give it) or from
    separate fields; separate fields fill in what the string leaves out."""
    params: dict = {}
    if connection_url and connection_url.strip():
        try:
            params = conninfo_to_dict(connection_url.strip())
        except psycopg.ProgrammingError:
            raise RemoteImportError(
                "The connection string couldn't be read. It should look like "
                "postgresql://user:password@host:5432/database"
            ) from None
    host = (params.get("host") or host or "").strip()
    database = (params.get("dbname") or database or "").strip()
    username = (params.get("user") or username or "").strip()
    password = params.get("password") or password or None
    if not host:
        raise RemoteImportError("Give the database server's address (host).")
    if host.startswith("/") or "," in host:
        raise RemoteImportError("Give one server address, like db.example.com.")
    if not database:
        raise RemoteImportError("Give the database name.")
    if not username:
        raise RemoteImportError("Give the user name to connect as.")
    try:
        port_number = int(params.get("port") or port or 5432)
    except ValueError:
        raise RemoteImportError("The port must be a number, like 5432.") from None
    if not 1 <= port_number <= 65535:
        raise RemoteImportError("The port must be between 1 and 65535.")
    mode = (params.get("sslmode") or sslmode or "prefer").lower()
    # verify-ca / verify-full need a certificate file on this server, which
    # a user can't provide; they still get an encrypted connection.
    if mode not in _SSL_MODES:
        mode = "require"
    channel_binding = params.get("channel_binding")
    if channel_binding not in (None, "disable", "prefer", "require"):
        channel_binding = None
    return PostgresTarget(host, port_number, database, username, password, mode, channel_binding)


def check_read_only_query(query: str) -> str:
    """The query without a trailing semicolon, if it is one SELECT."""
    sql = (query or "").strip().rstrip(";").strip()
    if not sql:
        raise RemoteImportError("Write the SELECT query that gives the rows to import.")
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except sqlglot.errors.SqlglotError:
        raise RemoteImportError("The query couldn't be read as SQL. Check it for typos.") from None
    if len(statements) != 1:
        raise RemoteImportError("Write one query only.")
    statement = statements[0]
    if not isinstance(statement, exp.Query) or any(statement.find_all(*_WRITE_EXPRESSIONS)):
        raise RemoteImportError("Only SELECT queries can import data. This import never changes the database.")
    return sql


def _first_line(exc: Exception) -> str:
    text = str(exc).strip()
    return text.splitlines()[0] if text else exc.__class__.__name__


def _plain(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (dict, list)):
        return json.dumps(value, default=str)
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, timedelta):
        return str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return "(binary)"
    return value


def _frame(columns: list[str], rows: list) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=columns)
    for column in df.columns[df.dtypes.eq(object)]:
        df[column] = df[column].map(_plain)
    return df


def run_postgres_query(target: PostgresTarget, query: str, max_rows: int, preview: bool = False) -> pd.DataFrame:
    sql = check_read_only_query(query)
    if preview:
        sql = f"SELECT * FROM ({sql}) AS nexus_preview LIMIT {PREVIEW_ROWS}"
    address = resolve_host(target.host, target.port)
    options = {"channel_binding": target.channel_binding} if target.channel_binding else {}
    try:
        conn = psycopg.connect(
            host=target.host,  # kept for TLS (server name and certificate check)
            hostaddr=address,  # the address that was checked
            port=target.port,
            dbname=target.dbname,
            user=target.user,
            password=target.password or "",
            sslmode=target.sslmode,
            connect_timeout=CONNECT_TIMEOUT_SECONDS,
            application_name="nexus-ai-import",
            **options,
        )
    except psycopg.Error as exc:
        raise RemoteImportError(f"Couldn't connect to {target.host}: {_first_line(exc)}") from None

    try:
        conn.read_only = True
        with conn.cursor(name="nexus_import") as cursor:
            # SET LOCAL lasts for this transaction only, which also works
            # through connection poolers that refuse startup options.
            conn.execute(f"SET LOCAL statement_timeout = '{QUERY_TIMEOUT_SECONDS}s'")
            cursor.execute(sql)
            columns = [str(c.name) for c in cursor.description or []]
            rows: list = []
            while True:
                batch = cursor.fetchmany(FETCH_BATCH)
                if not batch:
                    break
                rows.extend(batch)
                if len(rows) > max_rows:
                    raise RemoteImportError(
                        f"The query returns more than {max_rows:,} rows, the most one import can bring in. "
                        "Add a WHERE or LIMIT to bring in fewer."
                    )
        return _frame(columns, rows)
    except psycopg.errors.ReadOnlySqlTransaction:
        raise RemoteImportError("Only SELECT queries can import data. This import never changes the database.") from None
    except psycopg.errors.QueryCanceled:
        raise RemoteImportError(
            f"The query took longer than {QUERY_TIMEOUT_SECONDS} seconds. Bring in fewer rows, or ask for a summary."
        ) from None
    except psycopg.Error as exc:
        raise RemoteImportError(f"The database refused the query: {_first_line(exc)}") from None
    finally:
        try:
            conn.rollback()
        finally:
            conn.close()


# ---------- web API ----------


def _find_records(data, records_path: str | None) -> list:
    if records_path and records_path.strip():
        node = data
        for part in records_path.strip().strip(".").split("."):
            if isinstance(node, dict) and part in node:
                node = node[part]
            elif isinstance(node, list) and part.isdigit() and int(part) < len(node):
                node = node[int(part)]
            else:
                keys = ", ".join(list(data)[:10]) if isinstance(data, dict) else ""
                hint = f" Its top level has: {keys}." if keys else ""
                raise RemoteImportError(f"The answer has nothing at '{records_path}'.{hint}")
        if isinstance(node, list):
            return node
        if isinstance(node, dict):
            return [node]
        raise RemoteImportError(f"'{records_path}' is a single value, not a list of records.")

    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for scope in [data] + [v for v in data.values() if isinstance(v, dict)]:
            lists = {
                key: value
                for key, value in scope.items()
                if isinstance(value, list) and value and all(isinstance(item, dict) for item in value[:50])
            }
            for key in ("data", "results", "items", "records", "rows", "value"):
                if key in lists:
                    return lists[key]
            if len(lists) == 1:
                return next(iter(lists.values()))
            if len(lists) > 1:
                raise RemoteImportError(
                    f"The answer has several lists ({', '.join(lists)}). "
                    "Say which one holds the records in 'Records are under'."
                )
        return [data]  # one object: one row
    raise RemoteImportError("The API's answer has no records to import.")


def _records_frame(records: list) -> pd.DataFrame:
    if not records:
        raise RemoteImportError("The list of records is empty, so there's nothing to import.")
    rows = [item if isinstance(item, dict) else {"value": item} for item in records]
    df = pd.json_normalize(rows, sep=".")
    for column in df.columns[df.dtypes.eq(object)]:
        df[column] = df[column].map(lambda v: json.dumps(v, default=str) if isinstance(v, (dict, list)) else v)
    return df


def fetch_api_frame(
    url: str,
    header_name: str | None,
    header_value: str | None,
    records_path: str | None,
    max_bytes: int,
    max_rows: int,
) -> tuple[pd.DataFrame, str]:
    """The API's records as a table, and a label for where they came from."""
    try:
        parsed = httpx.URL((url or "").strip())
    except (httpx.InvalidURL, TypeError):
        raise RemoteImportError("That isn't a web address. It should start with https://") from None
    if parsed.scheme not in ("http", "https") or not parsed.host:
        raise RemoteImportError("The address must start with https:// (or http://).")
    if parsed.userinfo:
        raise RemoteImportError("Put the password or key in the header, not in the address.")

    headers = {"Accept": "application/json, text/csv;q=0.9, */*;q=0.5", "User-Agent": "NEXUS-AI-import"}
    if header_name and header_name.strip():
        name = header_name.strip()
        if not _HEADER_NAME.match(name) or name.lower() in _FORBIDDEN_HEADERS:
            raise RemoteImportError(f"'{name}' can't be used as a header name. Use one like Authorization or X-API-Key.")
        if not header_value or "\n" in header_value or "\r" in header_value:
            raise RemoteImportError("Give the header's value (for example: Bearer your-key).")
        headers[name] = header_value.strip()

    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    address = resolve_host(parsed.host, port)
    pinned = parsed.copy_with(host=address)
    headers["Host"] = parsed.netloc.decode("ascii")
    extensions = {"sni_hostname": parsed.host} if parsed.scheme == "https" else {}
    label = f"{parsed.host}{parsed.path}"

    try:
        with httpx.Client(
            timeout=API_TIMEOUT_SECONDS, follow_redirects=False, trust_env=False, transport=_http_transport
        ) as client:
            with client.stream("GET", pinned, headers=headers, extensions=extensions) as response:
                if response.is_redirect:
                    location = response.headers.get("location", "another address")
                    raise RemoteImportError(f"The address redirected to {location}. Use that address instead.")
                if response.status_code >= 400:
                    hint = (
                        " Check the header (for example an API key)."
                        if response.status_code in (401, 403)
                        else " Check the address."
                    )
                    raise RemoteImportError(
                        f"The API answered {response.status_code} {response.reason_phrase}.{hint}"
                    )
                chunks, size = [], 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > max_bytes:
                        raise RemoteImportError(
                            f"The answer is bigger than the {max_bytes // (1024 * 1024)}MB import limit."
                        )
                    chunks.append(chunk)
                content_type = response.headers.get("content-type", "").lower()
    except httpx.TimeoutException:
        raise RemoteImportError(f"The API didn't answer within {API_TIMEOUT_SECONDS} seconds.") from None
    except httpx.HTTPError as exc:
        raise RemoteImportError(f"Couldn't reach {parsed.host}: {_first_line(exc)}") from None

    body = b"".join(chunks)
    if "csv" in content_type or (parsed.path.lower().endswith(".csv") and "json" not in content_type):
        try:
            df = parse_csv(body)
        except FileParseError as exc:
            raise RemoteImportError(str(exc)) from None
    else:
        try:
            data = json.loads(body.decode("utf-8-sig"))
        except (UnicodeDecodeError, ValueError):
            raise RemoteImportError("The API's answer isn't JSON or CSV, so it can't be imported.") from None
        df = _records_frame(_find_records(data, records_path))
    if len(df) > max_rows:
        raise RemoteImportError(f"The answer has more than {max_rows:,} rows, the most one import can bring in.")
    return df, label
