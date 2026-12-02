import io
import math
import re
import zipfile
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from fastapi import HTTPException, status
from openpyxl.utils.exceptions import InvalidFileException
from pandas.errors import EmptyDataError, ParserError

ALLOWED_EXTENSIONS = {".csv", ".xlsx"}

BINARY_MAGIC_PREFIXES = (
    b"MZ",        # Windows PE / EXE / DLL
    b"\x7fELF",   # Linux ELF
    b"%PDF-",     # PDF
    b"\x89PNG",   # PNG
    b"\xff\xd8\xff",  # JPEG
    b"GIF8",      # GIF
    b"Rar!",      # RAR
    b"\x1f\x8b",  # GZIP
)


@dataclass(frozen=True)
class ParsedDataset:
    """Validated and parsed dataset with metadata and 100-row preview."""

    dataframe: pd.DataFrame
    extension: str
    row_count: int
    column_count: int
    schema_json: list[dict[str, str]]


def sanitize_filename(filename: str) -> str:
    """Sanitize an uploaded filename for safe object storage paths."""
    base = Path(filename or "dataset").name
    stem = re.sub(r"[^a-zA-Z0-9._-]+", "_", Path(base).stem).strip("._") or "dataset"
    ext = Path(base).suffix.lower()
    return f"{stem}{ext}"


def _validate_csv_bytes(raw_bytes: bytes) -> pd.DataFrame:
    if raw_bytes.startswith(BINARY_MAGIC_PREFIXES) or raw_bytes.startswith(b"PK\x03\x04"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File content does not match a valid CSV file (binary signature detected).",
        )

    if b"\x00" in raw_bytes[:65536]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File content appears to be binary (null bytes detected), not a valid CSV.",
        )

    decoded: str | None = None
    for encoding in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            decoded = raw_bytes.decode(encoding)
            break
        except UnicodeDecodeError:
            continue

    if decoded is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV file is not valid UTF-8 or Windows-1252 text.",
        )

    # Reject files with non-printable control characters in sample (excluding \t, \n, \r)
    sample = decoded[:8192]
    control_chars = sum(1 for ch in sample if ord(ch) < 32 and ch not in ("\t", "\n", "\r"))
    if control_chars > 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File contains binary control characters and cannot be parsed as CSV.",
        )

    try:
        df = pd.read_csv(io.BytesIO(raw_bytes))
    except EmptyDataError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The uploaded CSV file is empty or has no columns.",
        ) from exc
    except (ParserError, UnicodeDecodeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File could not be parsed as a valid CSV: {exc}",
        ) from exc

    return df


def _validate_xlsx_bytes(raw_bytes: bytes) -> pd.DataFrame:
    if raw_bytes.startswith(BINARY_MAGIC_PREFIXES) or not raw_bytes.startswith(b"PK\x03\x04"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File content does not match a valid XLSX workbook.",
        )

    try:
        df = pd.read_excel(io.BytesIO(raw_bytes), engine="openpyxl")
    except (zipfile.BadZipFile, InvalidFileException, ValueError, KeyError, OSError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File could not be parsed as a valid XLSX workbook: {exc}",
        ) from exc

    return df


def parse_and_validate_upload(
    filename: str,
    raw_bytes: bytes,
    max_upload_bytes: int,
) -> ParsedDataset:
    """Validate extension, size, non-emptiness, and actual CSV/XLSX content."""
    if not filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A filename is required.",
        )

    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file type. Only .csv and .xlsx files are allowed.",
        )

    if len(raw_bytes) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    if len(raw_bytes) > max_upload_bytes:
        max_mb = max_upload_bytes // (1024 * 1024)
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds the maximum allowed size of {max_mb} MB.",
        )

    if ext == ".csv":
        df = _validate_csv_bytes(raw_bytes)
    else:
        df = _validate_xlsx_bytes(raw_bytes)

    if len(df.columns) == 0 or df.empty:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The uploaded file contains no data rows.",
        )

    # Normalize column names to strings
    df.columns = [str(col) for col in df.columns]

    schema_json = [
        {"name": str(col), "dtype": str(df[col].dtype)}
        for col in df.columns
    ]

    return ParsedDataset(
        dataframe=df,
        extension=ext,
        row_count=int(len(df)),
        column_count=int(len(df.columns)),
        schema_json=schema_json,
    )


def _to_json_safe(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, (float, np.floating)):
        if math.isnan(float(val)) or math.isinf(float(val)):
            return None
        return float(val)
    if isinstance(val, (int, np.integer)):
        return int(val)
    if isinstance(val, (bool, np.bool_)):
        return bool(val)
    if isinstance(val, (pd.Timestamp, datetime, date)):
        if pd.isna(val):
            return None
        return val.isoformat()
    try:
        if pd.isna(val):
            return None
    except (TypeError, ValueError):
        pass
    return str(val) if not isinstance(val, str) else val


def extract_preview_rows(df: pd.DataFrame, limit: int = 100) -> list[dict[str, Any]]:
    """Return the first `limit` rows as JSON-serializable dictionaries."""
    head_df = df.head(limit)
    records = head_df.to_dict(orient="records")
    return [
        {str(k): _to_json_safe(v) for k, v in row.items()}
        for row in records
    ]


def parse_stored_bytes(filename: str, raw_bytes: bytes) -> pd.DataFrame:
    """Parse stored CSV/XLSX bytes back into a DataFrame for preview or DuckDB loading."""
    ext = Path(filename).suffix.lower()
    if ext == ".csv":
        return pd.read_csv(io.BytesIO(raw_bytes))
    if ext == ".xlsx":
        return pd.read_excel(io.BytesIO(raw_bytes), engine="openpyxl")
    raise ValueError(f"Unsupported stored file extension: {ext}")
