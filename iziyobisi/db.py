from contextlib import contextmanager

import pymysql

from .config import DISEASES

REFRESH_LOCK = "iziyobisi_refresh"


class DrugRepository:
    def __init__(self, cfg: dict):
        self._cfg = cfg

    def _connect(self):
        return pymysql.connect(
            host=self._cfg["MYSQL_HOST"],
            port=self._cfg["MYSQL_PORT"],
            user=self._cfg["MYSQL_USER"],
            password=self._cfg["MYSQL_PASSWORD"],
            database=self._cfg["MYSQL_DB"],
            connect_timeout=self._cfg["EXTERNAL_TIMEOUT"],
            charset="utf8mb4",
        )

    def drugs(self, disease: str) -> list[tuple[str, str]]:
        if disease not in DISEASES:
            raise ValueError(f"unknown disease {disease!r}")
        conn = self._connect()
        try:
            with conn.cursor() as cur:
                cur.execute(f"SELECT name, price FROM `{disease}`")
                return [(str(name), str(price)) for name, price in cur.fetchall()]
        finally:
            conn.close()

    @contextmanager
    def refresh_lock(self):
        """Yields True if this caller holds the cluster-wide refresh lock, False if another refresh runs."""
        conn = self._connect()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT GET_LOCK(%s, 0)", (REFRESH_LOCK,))
                acquired = cur.fetchone()[0] == 1
            try:
                yield acquired
            finally:
                if acquired:
                    with conn.cursor() as cur:
                        cur.execute("SELECT RELEASE_LOCK(%s)", (REFRESH_LOCK,))
        finally:
            conn.close()
