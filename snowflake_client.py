import logging

import snowflake.connector
from cryptography.hazmat.primitives import serialization

from config import Settings

logger = logging.getLogger(__name__)


def _load_private_key(path: str, passphrase: str | None) -> bytes:
    with open(path, "rb") as f:
        pem = f.read()
    key = serialization.load_pem_private_key(
        pem,
        password=passphrase.encode() if passphrase else None,
    )
    return key.private_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )


class SnowflakeClient:
    """Thin wrapper around snowflake-connector-python with key-pair auth and one
    automatic reconnect if the session token has expired (sessions idle ~4h)."""

    def __init__(self, settings: Settings):
        self._settings = settings
        self._conn: snowflake.connector.SnowflakeConnection | None = None

    def _connect(self) -> snowflake.connector.SnowflakeConnection:
        private_key = _load_private_key(
            self._settings.snowflake_private_key_path,
            self._settings.snowflake_private_key_passphrase,
        )
        return snowflake.connector.connect(
            account=self._settings.snowflake_account,
            user=self._settings.snowflake_user,
            role=self._settings.snowflake_role,
            warehouse=self._settings.snowflake_warehouse,
            database=self._settings.snowflake_database,
            schema=self._settings.snowflake_schema,
            private_key=private_key,
            client_session_keep_alive=True,
            session_parameters={"STATEMENT_TIMEOUT_IN_SECONDS": 60},
        )

    def _get_connection(self) -> snowflake.connector.SnowflakeConnection:
        if self._conn is None or self._conn.is_closed():
            self._conn = self._connect()
        return self._conn

    def set_query_tag(self, tag: str) -> None:
        """tag must be built internally (e.g. f"anka-mcp:{uuid4().hex}"), never from
        user input: Snowflake's ALTER SESSION SET does not support bind parameters."""
        conn = self._get_connection()
        conn.cursor().execute(f"ALTER SESSION SET QUERY_TAG = '{tag}'")

    def execute(self, sql: str, params: dict | None = None):
        """Run a single SQL statement, reconnecting once if the token expired."""
        conn = self._get_connection()
        cur = conn.cursor(snowflake.connector.DictCursor)
        try:
            cur.execute(sql, params)
        except snowflake.connector.errors.ProgrammingError as e:
            if e.errno == 390114:  # token expired
                logger.info("Snowflake token expired, reconnecting once")
                self._conn = self._connect()
                cur = self._conn.cursor(snowflake.connector.DictCursor)
                cur.execute(sql, params)
            else:
                raise
        return cur
