"""Turn a DATABASE_URL into something SQLAlchemy understands.

Accepts a SQLAlchemy URL (returned unchanged) or a Spring-style JDBC SQL Server string:

    jdbc:sqlserver://localhost:1433;databaseName=CONTENT_CREATOR;user=admin;password=...;trustServerCertificate=true;
"""

import os
import re

from sqlalchemy.engine import URL

_TRUE = {"true", "yes", "1"}


def pick_odbc_driver() -> str:
    """The newest installed 'ODBC Driver N for SQL Server', or ODBC_DRIVER if set."""
    if os.getenv("ODBC_DRIVER"):
        return os.environ["ODBC_DRIVER"]
    try:
        import pyodbc

        versions = []
        for name in pyodbc.drivers():
            match = re.fullmatch(r"ODBC Driver (\d+) for SQL Server", name)
            if match:
                versions.append((int(match.group(1)), name))
        if versions:
            return max(versions)[1]
    except ImportError:
        pass
    return "SQL Server"


def to_sqlalchemy_url(value: str) -> str | URL:
    value = value.strip()
    if not value.lower().startswith("jdbc:"):
        return value

    scheme, _, body = value[len("jdbc:"):].partition("://")
    if scheme.lower() != "sqlserver":
        raise ValueError(f"Unsupported JDBC URL (only jdbc:sqlserver is supported): {scheme}")

    host_port, _, raw_props = body.partition(";")
    host, _, port = host_port.partition(":")
    props = {}
    for part in raw_props.split(";"):
        key, sep, val = part.partition("=")
        if sep:
            props[key.strip().lower()] = val.strip()

    query = {"driver": pick_odbc_driver()}
    if "trustservercertificate" in props:
        query["TrustServerCertificate"] = "yes" if props["trustservercertificate"].lower() in _TRUE else "no"
    if "encrypt" in props:
        query["Encrypt"] = "yes" if props["encrypt"].lower() in _TRUE else "no"
    if props.get("integratedsecurity", "").lower() in _TRUE:
        query["Trusted_Connection"] = "yes"

    return URL.create(
        "mssql+pyodbc",
        username=props.get("user") or props.get("username"),
        password=props.get("password"),
        host=host or "localhost",
        port=int(port) if port else None,
        database=props.get("databasename") or props.get("database"),
        query=query,
    )
