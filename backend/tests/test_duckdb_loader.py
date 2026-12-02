import io
import duckdb
import pandas as pd

from app.duckdb_loader import (
    build_dataset_table_name,
    load_bytes_into_duckdb,
    load_dataframe_into_duckdb,
    load_dataset_version_from_storage,
    sanitize_identifier,
)


def test_sanitize_identifier():
    assert sanitize_identifier("123-my table!; DROP TABLE users") == "t_123_my_table_drop_table_users"
    assert sanitize_identifier("   ") == "dataset_table"
    assert sanitize_identifier("Sales_2025.csv") == "sales_2025_csv"


def test_build_dataset_table_name():
    name = build_dataset_table_name(
        "550e8400-e29b-41d4-a716-446655440000",
        "123e4567-e89b-12d3-a456-426614174000",
        2,
    )
    assert name == "ds_550e8400_123e4567_v2"


def test_load_dataframe_and_bytes_into_duckdb():
    conn = duckdb.connect(":memory:")
    csv_bytes = b"city,revenue\nNYC,100\nSF,250\n"
    table_name = load_bytes_into_duckdb(conn, "My Revenue! Table", csv_bytes, "rev.csv")
    assert table_name == "my_revenue_table"

    rows = conn.execute(f'SELECT city, revenue FROM "{table_name}" ORDER BY revenue').fetchall()
    assert rows == [("NYC", 100), ("SF", 250)]

    df_xlsx = pd.DataFrame({"k": ["a", "b"], "v": [1, 2]})
    buf = io.BytesIO()
    df_xlsx.to_excel(buf, index=False, engine="openpyxl")
    xlsx_table = load_bytes_into_duckdb(conn, "99_xlsx", buf.getvalue(), "data.xlsx")
    assert xlsx_table == "t_99_xlsx"
    assert conn.execute(f'SELECT COUNT(*) FROM "{xlsx_table}"').fetchone()[0] == 2


def test_load_dataset_version_from_storage():
    class FakeBucket:
        def download(self, path: str) -> bytes:
            assert path == "u1/d1/1/data.csv"
            return b"a,b\n10,20\n30,40\n"

    class FakeStorage:
        def from_(self, bucket: str):
            assert bucket == "datasets"
            return FakeBucket()

    class FakeSupabase:
        storage = FakeStorage()

    conn, safe_table = load_dataset_version_from_storage(
        supabase_client=FakeSupabase(),
        bucket="datasets",
        storage_path="u1/d1/1/data.csv",
        table_name="user-1/ds-1",
    )
    assert safe_table == "user_1_ds_1"
    result = conn.execute(f'SELECT SUM(a), SUM(b) FROM "{safe_table}"').fetchone()
    assert result == (40, 60)
