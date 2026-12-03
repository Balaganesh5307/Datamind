import duckdb
import pytest

from app.analyst.chart import suggest_chart
from app.analyst.executor import QueryTimeoutError, execute_read_only_query
from app.analyst.prompt import strip_sql_fences
from app.analyst.service import run_analysis_question
from app.analyst.validator import SQLValidationError, validate_sql
from app.llm.client import FakeLLMClient


# --- Validator Tests ---


def test_validator_accepts_select_and_cte():
    sql1 = validate_sql("SELECT region, SUM(sales) FROM my_table GROUP BY region", "my_table")
    assert "SELECT" in sql1.upper()

    sql2 = validate_sql(
        "WITH cte AS (SELECT region, sales FROM my_table) SELECT * FROM cte LIMIT 5",
        "my_table",
    )
    assert "WITH" in sql2.upper()


@pytest.mark.parametrize(
    "bad_sql",
    [
        "DROP TABLE my_table",
        "DELETE FROM my_table WHERE id = 1",
        "SELECT * FROM my_table; SELECT * FROM my_table",
        "COPY my_table TO 'out.csv'",
        "SELECT * FROM read_csv('/etc/passwd')",
        "SELECT * FROM read_parquet('secret.parquet')",
        "SELECT * FROM glob('*')",
        "ATTACH 'other.db' AS other",
        "PRAGMA version",
        "INSTALL httpfs",
        "LOAD httpfs",
        "SET memory_limit = '1GB'",
        "SELECT * FROM other_table",
    ],
)
def test_validator_rejects_unsafe_sql(bad_sql: str):
    with pytest.raises(SQLValidationError):
        validate_sql(bad_sql, "my_table")


def test_strip_sql_fences():
    fenced = "```sql\nSELECT COUNT(*) FROM my_table;\n```"
    assert strip_sql_fences(fenced) == "SELECT COUNT(*) FROM my_table"


# --- Executor Timeout Test ---


def test_executor_cancels_slow_query_on_timeout():
    conn = duckdb.connect(":memory:")
    conn.execute("CREATE TABLE t AS SELECT 1 AS id")
    # Cross-join large ranges to force a multi-second query that gets interrupted
    slow_sql = "SELECT COUNT(*) FROM range(10000000) a, range(1000) b"
    with pytest.raises(QueryTimeoutError):
        execute_read_only_query(conn, slow_sql, timeout_seconds=0.2, max_rows=100)
    conn.close()


# --- Service Tests (FakeLLMClient) ---


CSV_BYTES = b"region,order_date,sales\nNorth,2026-01-01,100\nSouth,2026-01-02,250\n"
SCHEMA = [
    {"name": "region", "dtype": "object"},
    {"name": "order_date", "dtype": "object"},
    {"name": "sales", "dtype": "int64"},
]
SAMPLES = [
    {"region": "North", "order_date": "2026-01-01", "sales": 100},
    {"region": "South", "order_date": "2026-01-02", "sales": 250},
]


def test_service_happy_path():
    fake = FakeLLMClient(
        responses=[
            "```sql\nSELECT region, SUM(sales) AS total_sales FROM ds_test GROUP BY region ORDER BY total_sales DESC\n```",
            "South had total sales of 250 and North had 100.",
            '{"supported": true, "operation": "sum", "column": "sales", "group_by": "region"}',
        ]
    )
    res = run_analysis_question(
        llm_client=fake,
        file_bytes=CSV_BYTES,
        filename="sales.csv",
        table_name="ds_test",
        schema_json=SCHEMA,
        sample_rows=SAMPLES,
        question="What are total sales by region?",
    )
    assert res["error"] is None
    assert res["result_json"]["row_count"] == 2
    assert res["result_json"]["chart"]["type"] == "bar"
    assert "250" in res["answer_text"]
    assert len(fake.calls) == 3


def test_service_retry_path_recovers_after_error():
    fake = FakeLLMClient(
        responses=[
            "SELECT * FROM wrong_table",  # Fails validator
            "SELECT SUM(nonexistent_col) FROM ds_test",  # Fails execution
            "SELECT SUM(sales) AS total_sales FROM ds_test",  # Succeeds on 3rd attempt
            "The total sales across all regions is 350.",
            '{"supported": true, "operation": "sum", "column": "sales"}',
        ]
    )
    res = run_analysis_question(
        llm_client=fake,
        file_bytes=CSV_BYTES,
        filename="sales.csv",
        table_name="ds_test",
        schema_json=SCHEMA,
        sample_rows=SAMPLES,
        question="What is total sales?",
        max_retries=2,
    )
    assert res["error"] is None
    assert res["result_json"]["rows"] == [{"total_sales": 350}]
    assert "350" in res["answer_text"]
    assert len(fake.calls) == 5


def test_service_failure_path_after_max_retries():
    fake = FakeLLMClient(
        responses=[
            "DROP TABLE ds_test",
            "DELETE FROM ds_test",
            "SELECT * FROM another_table",
        ]
    )
    res = run_analysis_question(
        llm_client=fake,
        file_bytes=CSV_BYTES,
        filename="sales.csv",
        table_name="ds_test",
        schema_json=SCHEMA,
        sample_rows=SAMPLES,
        question="What is the meaning of life?",
        max_retries=2,
    )
    assert res["error"] is not None
    assert res["result_json"] is None
    assert "could not answer" in res["answer_text"].lower()
    assert len(fake.calls) == 3


# --- Chart Suggestion Tests ---


def test_chart_suggestion_bar_line_none():
    bar = suggest_chart(
        ["region", "total"],
        [{"region": "North", "total": 100}, {"region": "South", "total": 200}],
    )
    assert bar == {"type": "bar", "x_key": "region", "y_key": "total"}

    line = suggest_chart(
        ["order_date", "total"],
        [{"order_date": "2026-01-01", "total": 100}, {"order_date": "2026-01-02", "total": 200}],
    )
    assert line == {"type": "line", "x_key": "order_date", "y_key": "total"}

    none_3cols = suggest_chart(
        ["a", "b", "c"],
        [{"a": "x", "b": 1, "c": 2}],
    )
    assert none_3cols == {"type": "none"}

    none_2nums = suggest_chart(
        ["a", "b"],
        [{"a": 1, "b": 2}],
    )
    assert none_2nums == {"type": "none"}
