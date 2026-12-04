import pytest
from sqlalchemy.engine import URL

from content_creater_backend.persistence import url as url_module
from content_creater_backend.persistence.url import to_sqlalchemy_url

JDBC = (
    "jdbc:sqlserver://localhost:1433;databaseName=CONTENT_CREATOR;"
    "user=admin;password=secret;trustServerCertificate=true;"
)


@pytest.fixture(autouse=True)
def fixed_driver(monkeypatch):
    monkeypatch.setattr(url_module, "pick_odbc_driver", lambda: "ODBC Driver 18 for SQL Server")


def test_jdbc_sqlserver_string_is_converted():
    result = to_sqlalchemy_url(JDBC)
    assert isinstance(result, URL)
    assert result.drivername == "mssql+pyodbc"
    assert (result.username, result.password) == ("admin", "secret")
    assert (result.host, result.port, result.database) == ("localhost", 1433, "CONTENT_CREATOR")
    assert result.query == {
        "driver": "ODBC Driver 18 for SQL Server",
        "TrustServerCertificate": "yes",
    }


def test_jdbc_options_and_defaults():
    result = to_sqlalchemy_url(
        "jdbc:sqlserver://db.internal;database=Jobs;integratedSecurity=true;encrypt=false"
    )
    assert result.host == "db.internal" and result.port is None and result.database == "Jobs"
    assert result.username is None
    assert result.query["Trusted_Connection"] == "yes" and result.query["Encrypt"] == "no"


def test_password_with_special_characters_survives():
    result = to_sqlalchemy_url("jdbc:sqlserver://h:1;databaseName=d;user=u;password=p@ss/w:rd!")
    assert result.password == "p@ss/w:rd!"
    assert "p@ss/w:rd!" not in result.render_as_string(hide_password=True)


def test_sqlalchemy_urls_pass_through_unchanged():
    assert to_sqlalchemy_url("sqlite:///x.db") == "sqlite:///x.db"
    assert to_sqlalchemy_url("  mssql+pyodbc://u:p@h/d  ") == "mssql+pyodbc://u:p@h/d"


def test_other_jdbc_databases_are_rejected():
    with pytest.raises(ValueError, match="jdbc:sqlserver"):
        to_sqlalchemy_url("jdbc:postgresql://localhost/db")
