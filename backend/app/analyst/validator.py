from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

FORBIDDEN_FUNCTIONS = {
    "read_csv",
    "read_csv_auto",
    "read_parquet",
    "parquet_scan",
    "read_json",
    "read_json_auto",
    "read_ndjson",
    "read_ndjson_auto",
    "read_xlsx",
    "read_text",
    "read_blob",
    "glob",
    "csv_scan",
    "iceberg_scan",
    "delta_scan",
    "sqlite_scan",
    "sqlite_attach",
    "postgres_scan",
    "postgres_attach",
    "mysql_scan",
    "duckdb_secrets",
    "duckdb_extensions",
    "duckdb_settings",
    "current_setting",
    "getenv",
    "query_table",
    "pragma_version",
}

FORBIDDEN_EXPRESSION_TYPES = tuple(
    t
    for t in (
        getattr(exp, "Copy", None),
        getattr(exp, "Attach", None),
        getattr(exp, "Detach", None),
        getattr(exp, "Pragma", None),
        getattr(exp, "Set", None),
        getattr(exp, "Install", None),
        getattr(exp, "LoadData", None),
        getattr(exp, "Command", None),
        getattr(exp, "Drop", None),
        getattr(exp, "Delete", None),
        getattr(exp, "Insert", None),
        getattr(exp, "Update", None),
        getattr(exp, "Create", None),
        getattr(exp, "Alter", None),
        getattr(exp, "Merge", None),
        getattr(exp, "TruncateTable", None),
        getattr(exp, "ReadCSV", None),
        getattr(exp, "TableFromRows", None),
    )
    if t is not None
)


class SQLValidationError(ValueError):
    """Raised when generated SQL fails AST safety validation."""


@dataclass(frozen=True)
class ValidationResult:
    valid: bool
    sql: str | None = None
    error: str | None = None


def validate_sql(sql: str, allowed_table: str) -> str:
    """Validate SQL using sqlglot (DuckDB dialect). Returns normalized SQL or raises SQLValidationError."""
    if not sql or not sql.strip():
        raise SQLValidationError("Generated SQL is empty.")

    try:
        statements = sqlglot.parse(sql, read="duckdb")
    except ParseError as exc:
        raise SQLValidationError(f"SQL syntax error: {exc}") from exc

    statements = [s for s in statements if s is not None]
    if len(statements) == 0:
        raise SQLValidationError("Generated SQL is empty.")
    if len(statements) > 1:
        raise SQLValidationError(
            "Multiple SQL statements are not allowed; only a single SELECT query is permitted."
        )

    stmt = statements[0]

    if not isinstance(stmt, exp.Select):
        stmt_name = type(stmt).__name__.upper()
        raise SQLValidationError(
            f"Statement type '{stmt_name}' is not allowed; only a single SELECT query is permitted."
        )

    cte_names = {
        cte.alias_or_name.lower()
        for cte in stmt.find_all(exp.CTE)
        if cte.alias_or_name
    }
    allowed_lower = allowed_table.lower()

    for node in stmt.walk():
        if FORBIDDEN_EXPRESSION_TYPES and isinstance(node, FORBIDDEN_EXPRESSION_TYPES):
            raise SQLValidationError(
                f"Forbidden SQL operation '{type(node).__name__}' is not allowed."
            )

        if isinstance(node, exp.Func):
            func_name = (node.sql_name() or "").lower()
            if not func_name and isinstance(node, exp.Anonymous):
                func_name = (node.name or "").lower()
            if func_name in FORBIDDEN_FUNCTIONS:
                raise SQLValidationError(
                    f"Function '{func_name}' is not allowed."
                )

        if isinstance(node, exp.Anonymous):
            anon_name = (node.name or "").lower()
            if anon_name in FORBIDDEN_FUNCTIONS:
                raise SQLValidationError(
                    f"Function '{anon_name}' is not allowed."
                )

        if isinstance(node, exp.Table):
            # Reject table-valued function calls inside FROM/JOIN (e.g. read_csv('...'))
            if isinstance(node.this, exp.Func):
                fn = (node.this.sql_name() or getattr(node.this, "name", "") or "function").lower()
                raise SQLValidationError(
                    f"Table function '{fn}' is not allowed."
                )

            if node.catalog or (node.db and node.db.lower() != "main"):
                raise SQLValidationError(
                    "External schemas or catalogs are not allowed."
                )

            table_name = (node.name or "").lower()
            if not table_name:
                raise SQLValidationError("Invalid table reference in query.")
            if table_name not in cte_names and table_name != allowed_lower:
                raise SQLValidationError(
                    f"Table '{node.name}' is not allowed; only '{allowed_table}' may be queried."
                )

    return stmt.sql(dialect="duckdb")
