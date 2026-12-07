"""The database.

engine.py       the connection, created once from DATABASE_URL (SQLite when none is set)
url.py          turns DATABASE_URL (a SQLAlchemy URL or a JDBC SQL Server string) into a SQLAlchemy URL
schema.py       the tables
repositories/   every read and write, one module per group of tables
"""
