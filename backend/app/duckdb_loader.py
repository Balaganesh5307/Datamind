import re
from typing import Optional

import duckdb
import pandas as pd
from supabase import Client

from app.validation import parse_stored_bytes

MAX_IDENTIFIER_LEN = 63


def sanitize_identifier(name: str) -> str:
    """Sanitize an arbitrary string into a safe DuckDB SQL identifier."""
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", name.strip())
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    if not cleaned:
        cleaned = "dataset_table"
    if cleaned[0].isdigit():
        cleaned = f"t_{cleaned}"
    return cleaned[:MAX_IDENTIFIER_LEN].lower()


def build_dataset_table_name(user_id: str, dataset_id: str, version_no: int) -> str:
    """Build a deterministic, sanitized table name for a dataset version."""
    raw = f"ds_{user_id[:8]}_{dataset_id[:8]}_v{version_no}"
    return sanitize_identifier(raw)


def load_dataframe_into_duckdb(
    conn: duckdb.DuckDBPyConnection,
    table_name: str,
    df: pd.DataFrame,
) -> str:
    """Load a Pandas DataFrame into an in-memory DuckDB table with a sanitized name."""
    safe_name = sanitize_identifier(table_name)
    temp_view = "_datamind_tmp_df"
    conn.register(temp_view, df)
    try:
        conn.execute(f'CREATE OR REPLACE TABLE "{safe_name}" AS SELECT * FROM {temp_view}')
    finally:
        conn.unregister(temp_view)
    return safe_name


def load_bytes_into_duckdb(
    conn: duckdb.DuckDBPyConnection,
    table_name: str,
    file_bytes: bytes,
    filename: str,
) -> str:
    """Parse CSV/XLSX bytes and load them into a DuckDB table."""
    df = parse_stored_bytes(filename, file_bytes)
    return load_dataframe_into_duckdb(conn, table_name, df)


def load_dataset_version_from_storage(
    supabase_client: Client,
    bucket: str,
    storage_path: str,
    table_name: str,
    conn: Optional[duckdb.DuckDBPyConnection] = None,
) -> tuple[duckdb.DuckDBPyConnection, str]:
    """Download a dataset version from Supabase Storage and load it into in-memory DuckDB."""
    file_bytes = supabase_client.storage.from_(bucket).download(storage_path)
    target_conn = conn if conn is not None else duckdb.connect(":memory:")
    safe_name = load_bytes_into_duckdb(target_conn, table_name, file_bytes, storage_path)
    return target_conn, safe_name
