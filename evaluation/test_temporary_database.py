"""Integration checks for test database isolation and cleanup."""

import unittest
from traceback import format_exception
from unittest.mock import patch

from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

from db_config import database_url
from temporary_database import temporary_database


class TemporaryDatabaseTests(unittest.TestCase):
    def test_connection_failure_does_not_expose_credentials(self):
        with patch("temporary_database.create_engine") as create_admin_engine:
            admin = create_admin_engine.return_value
            admin.connect.side_effect = OperationalError(None, None, RuntimeError("password=fixture-secret"))
            with self.assertRaisesRegex(RuntimeError, "Could not create an isolated test database") as error:
                with temporary_database():
                    self.fail("An unreachable database should fail before the test runs")
            self.assertNotIn("fixture-secret", "".join(format_exception(error.exception)))
            admin.dispose.assert_called_once()

    def assert_database_removed(self, name):
        engine = create_engine(database_url().set(database="postgres"), poolclass=NullPool)
        self.addCleanup(engine.dispose)
        with engine.connect() as connection:
            self.assertIsNone(connection.scalar(
                text("SELECT datname FROM pg_database WHERE datname = :name"), {"name": name}
            ))

    def test_creates_empty_migrated_database_and_drops_it(self):
        regular_database = database_url().database
        with temporary_database() as url:
            self.assertNotEqual(url.database, regular_database)
            engine = create_engine(url, poolclass=NullPool)
            self.addCleanup(engine.dispose)
            with engine.connect() as connection:
                self.assertEqual(connection.scalar(text("SELECT count(*) FROM documents")), 0)
                self.assertEqual(connection.scalar(text("SELECT count(*) FROM passages")), 0)
                self.assertEqual(connection.scalar(text("SELECT count(*) FROM audit_log")), 0)
                self.assertEqual(connection.scalar(text("SELECT count(*) FROM login_throttle")), 0)
                self.assertEqual(connection.scalar(text("SELECT count(*) FROM assistant_turns")), 0)
                self.assertEqual(connection.scalar(text("SELECT version_num FROM alembic_version")),
                                 "0013_session_idle_deadline")
        self.assert_database_removed(url.database)
        self.assertEqual(database_url().database, regular_database)

    def test_drops_database_on_failure(self):
        with self.assertRaisesRegex(RuntimeError, "intentional failure"):
            with temporary_database() as url:
                raise RuntimeError("intentional failure")
        self.assert_database_removed(url.database)
