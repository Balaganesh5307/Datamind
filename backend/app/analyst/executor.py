import math
import os
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import duckdb

from app.duckdb_loader import load_bytes_into_duckdb

DEFAULT_TIMEOUT_SECONDS = 10.0
MAX_RESULT_ROWS = 10000


class QueryTimeoutError(TimeoutError):
    """Raised when a DuckDB query exceeds the execution timeout and is cancelled."""


class QueryExecutionError(RuntimeError):
    """Raised when a DuckDB query fails during execution."""


@dataclass(frozen=True)
class ExecutionResult:
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    truncated: bool
    duration_ms: int


def _json_safe_cell(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, bool):
        return val
    if isinstance(val, int):
        return val
    if isinstance(val, float):
        if math.isnan(val) or math.isinf(val):
            return None
        return val
    if isinstance(val, Decimal):
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else f
    if isinstance(val, (datetime, date)):
        return val.isoformat()
    if isinstance(val, bytes):
        return val.decode("utf-8", errors="replace")
    return str(val) if not isinstance(val, str) else val


def execute_read_only_query(
    ro_conn: duckdb.DuckDBPyConnection,
    sql: str,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    max_rows: int = MAX_RESULT_ROWS,
) -> ExecutionResult:
    """Execute a validated SELECT query on a read-only DuckDB connection with active cancellation."""
    start = time.perf_counter()
    timed_out = threading.Event()

    def _cancel_query() -> None:
        timed_out.set()
        try:
            ro_conn.interrupt()
        except Exception:
            pass

    timer = threading.Timer(timeout_seconds, _cancel_query)
    timer.daemon = True
    timer.start()

    try:
        cursor = ro_conn.execute(sql)
        description = cursor.description or []
        columns = [str(col[0]) for col in description]
        fetched = cursor.fetchmany(max_rows + 1)
    except duckdb.InterruptException as exc:
        raise QueryTimeoutError(
            f"Query exceeded the {timeout_seconds:g}s execution timeout and was cancelled."
        ) from exc
    except duckdb.Error as exc:
        if timed_out.is_set():
            raise QueryTimeoutError(
                f"Query exceeded the {timeout_seconds:g}s execution timeout and was cancelled."
            ) from exc
        raise QueryExecutionError(str(exc)) from exc
    finally:
        timer.cancel()

    if timed_out.is_set():
        raise QueryTimeoutError(
            f"Query exceeded the {timeout_seconds:g}s execution timeout and was cancelled."
        )

    truncated = len(fetched) > max_rows
    if truncated:
        fetched = fetched[:max_rows]

    rows = [
        {col: _json_safe_cell(val) for col, val in zip(columns, row)}
        for row in fetched
    ]
    duration_ms = int((time.perf_counter() - start) * 1000)

    return ExecutionResult(
        columns=columns,
        rows=rows,
        row_count=len(rows),
        truncated=truncated,
        duration_ms=duration_ms,
    )


def run_sql_on_dataset_bytes(
    file_bytes: bytes,
    filename: str,
    table_name: str,
    sql: str,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    max_rows: int = MAX_RESULT_ROWS,
) -> ExecutionResult:
    """Load dataset bytes via duckdb_loader into a temp DB, open read-only, and execute SQL."""
    fd, db_path = tempfile.mkstemp(suffix=".duckdb")
    os.close(fd)
    # Remove empty file created by mkstemp so DuckDB can initialize a fresh database file
    if os.path.exists(db_path):
        os.remove(db_path)

    try:
        setup_conn = duckdb.connect(db_path)
        try:
            load_bytes_into_duckdb(setup_conn, table_name, file_bytes, filename)
        finally:
            setup_conn.close()

        ro_conn = duckdb.connect(db_path, read_only=True)
        try:
            return execute_read_only_query(
                ro_conn,
                sql,
                timeout_seconds=timeout_seconds,
                max_rows=max_rows,
            )
        finally:
            ro_conn.close()
    finally:
        for path in (db_path, f"{db_path}.wal"):
            if os.path.exists(path):
                try:
                    os.remove(path)
                except OSError:
                    pass
