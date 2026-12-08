"""Compatibility re-export pointing to the direct PostgreSQL client."""

from db.postgres_client import Config, Database, db

__all__ = ["Config", "Database", "db"]
