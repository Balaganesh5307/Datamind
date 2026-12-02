import io
import pandas as pd
import pytest
from fastapi import HTTPException

from app.validation import (
    extract_preview_rows,
    parse_and_validate_upload,
    sanitize_filename,
)

MAX_50_MB = 50 * 1024 * 1024


def test_valid_csv_upload():
    csv_bytes = b"id,name,amount\n1,Alice,10.5\n2,Bob,20.0\n"
    parsed = parse_and_validate_upload("sales.csv", csv_bytes, MAX_50_MB)
    assert parsed.extension == ".csv"
    assert parsed.row_count == 2
    assert parsed.column_count == 3
    assert [c["name"] for c in parsed.schema_json] == ["id", "name", "amount"]


def test_valid_xlsx_upload():
    df = pd.DataFrame({"product": ["A", "B"], "price": [12.5, 99.0]})
    buf = io.BytesIO()
    df.to_excel(buf, index=False, engine="openpyxl")
    parsed = parse_and_validate_upload("products.xlsx", buf.getvalue(), MAX_50_MB)
    assert parsed.extension == ".xlsx"
    assert parsed.row_count == 2
    assert parsed.column_count == 2
    assert [c["name"] for c in parsed.schema_json] == ["product", "price"]


def test_reject_unsupported_extension():
    with pytest.raises(HTTPException) as exc:
        parse_and_validate_upload("malware.exe", b"hello", MAX_50_MB)
    assert exc.value.status_code == 400
    assert "Only .csv and .xlsx" in exc.value.detail


def test_reject_empty_file():
    with pytest.raises(HTTPException) as exc:
        parse_and_validate_upload("empty.csv", b"", MAX_50_MB)
    assert exc.value.status_code == 400
    assert "empty" in exc.value.detail.lower()


def test_reject_file_over_50mb():
    with pytest.raises(HTTPException) as exc:
        parse_and_validate_upload("huge.csv", b"a,b\n1,2\n", max_upload_bytes=5)
    assert exc.value.status_code == 413
    assert "maximum allowed size" in exc.value.detail.lower()


def test_reject_fake_csv_exe_renamed():
    fake_exe = b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00\xff\xff\x00\x00This program cannot be run in DOS mode"
    with pytest.raises(HTTPException) as exc:
        parse_and_validate_upload("fake.csv", fake_exe, MAX_50_MB)
    assert exc.value.status_code == 400
    assert "binary" in exc.value.detail.lower() or "valid csv" in exc.value.detail.lower()


def test_reject_fake_xlsx_renamed():
    with pytest.raises(HTTPException) as exc:
        parse_and_validate_upload("fake.xlsx", b"not a zip workbook", MAX_50_MB)
    assert exc.value.status_code == 400
    assert "valid xlsx" in exc.value.detail.lower()


def test_preview_rows_limit_100():
    df = pd.DataFrame({"x": list(range(150))})
    preview = extract_preview_rows(df, limit=100)
    assert len(preview) == 100
    assert preview[0]["x"] == 0
    assert preview[99]["x"] == 99


def test_sanitize_filename():
    assert sanitize_filename("../../my file (1).CSV") == "my_file_1.csv"
