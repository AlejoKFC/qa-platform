"""Reads the CSV export into rows. Only the format is checked here; the rules live in service.py
so a future Zendesk connector produces the same rows and goes through the same checks."""

import csv
import io
from dataclasses import dataclass

REQUIRED_COLUMNS = ("external_id", "channel", "agent_name", "occurred_at", "transcript")
OPTIONAL_COLUMNS = ("agent_id",)
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000


class FileError(Exception):
    """The whole file is unusable (vs. a bad row, which is reported and skipped)."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


@dataclass
class IncomingRow:
    row: int  # as a spreadsheet shows it: the header is row 1, the first record row 2
    external_id: str
    channel: str
    agent_name: str
    agent_external_id: str
    occurred_at: str
    transcript: str


def _column_name(raw: str) -> str:
    return raw.strip().lower().replace(" ", "_")


def parse_csv(data: bytes) -> list[IncomingRow]:
    if len(data) > MAX_FILE_BYTES:
        raise FileError(413, f"The file is too large (max {MAX_FILE_BYTES // (1024 * 1024)} MB)")
    try:
        text = data.decode("utf-8-sig")  # tolerates the BOM Excel adds
    except UnicodeDecodeError as error:
        raise FileError(422, "The file is not UTF-8 text. Export it as 'CSV UTF-8'.") from error
    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        header = [_column_name(name) for name in next(reader, [])]
    except csv.Error as error:
        raise FileError(422, f"The header row could not be read: {error}") from error
    if not any(header):
        raise FileError(422, "The file is empty")
    missing = [name for name in REQUIRED_COLUMNS if name not in header]
    if missing:
        raise FileError(422, f"Missing columns: {', '.join(missing)}")
    position = {
        name: header.index(name)
        for name in (*REQUIRED_COLUMNS, *OPTIONAL_COLUMNS)
        if name in header
    }

    rows: list[IncomingRow] = []
    row_number = 1
    try:
        for record in reader:
            row_number += 1
            if not any(cell.strip() for cell in record):
                continue  # blank line
            if len(rows) == MAX_ROWS:
                raise FileError(413, f"Too many rows (max {MAX_ROWS} per file). Split the file.")

            def cell(name: str, record: list[str] = record) -> str:
                index = position.get(name)
                return record[index] if index is not None and index < len(record) else ""

            rows.append(
                IncomingRow(
                    row=row_number,
                    external_id=cell("external_id"),
                    channel=cell("channel"),
                    agent_name=cell("agent_name"),
                    agent_external_id=cell("agent_id"),
                    occurred_at=cell("occurred_at"),
                    transcript=cell("transcript"),
                )
            )
    except csv.Error as error:
        raise FileError(422, f"Row {row_number} could not be read: {error}") from error
    if not rows:
        raise FileError(422, "The file has a header but no rows")
    return rows
