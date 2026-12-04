"""Lee el archivo de rúbrica de la empresa y lo convierte en filas (tablas) o texto."""

import csv
import io
import json
from dataclasses import dataclass, field
from pathlib import Path

MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_ROWS = 500
MAX_PDF_PAGES = 30
ALLOWED_EXTENSIONS = (".csv", ".xlsx", ".json", ".txt", ".md", ".docx", ".pdf")


class RubricFileError(Exception):
    """Problema del archivo en sí. El mensaje se muestra al developer, en inglés."""

    def __init__(self, message: str, hints: list[str] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.hints = hints or []


@dataclass
class Extracted:
    # Tabla: lista de (n.º de fila, {encabezado: valor}). Texto: contenido libre.
    records: list[tuple[int, dict[str, str]]] = field(default_factory=list)
    text: str = ""


def _decode(content: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise RubricFileError("The file is not readable text.", ["Save it as UTF-8 and try again."])


def _records_from_rows(rows: list[list[str]]) -> list[tuple[int, dict[str, str]]]:
    rows = [[c.strip() for c in row] for row in rows]
    header_index = next((i for i, row in enumerate(rows) if any(row)), None)
    if header_index is None:
        raise RubricFileError("The file is empty.")
    headers = rows[header_index]
    records = []
    for index, row in enumerate(rows[header_index + 1 :], start=header_index + 2):
        if not any(row):
            continue
        records.append(
            (index, {h: row[i] if i < len(row) else "" for i, h in enumerate(headers) if h})
        )
    return records[:MAX_ROWS]


def _from_csv(content: bytes) -> Extracted:
    text = _decode(content)
    try:
        dialect = csv.Sniffer().sniff(text[:2048], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))[: MAX_ROWS + 5]
    return Extracted(records=_records_from_rows(rows))


def _from_xlsx(content: bytes) -> Extracted:
    from openpyxl import load_workbook

    try:
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        sheet = workbook.worksheets[0]
        rows = [
            ["" if c is None else str(c) for c in row]
            for row in sheet.iter_rows(max_row=MAX_ROWS + 5, values_only=True)
        ]
    except Exception as error:  # el formato es un zip: cualquier fallo es "archivo inválido"
        raise RubricFileError(
            "This is not a valid .xlsx file.", ["Re-save it from Excel."]
        ) from error
    return Extracted(records=_records_from_rows(rows))


def _from_json(content: bytes) -> Extracted:
    try:
        data = json.loads(_decode(content))
    except json.JSONDecodeError as error:
        raise RubricFileError(
            "The JSON file is not valid.", [f"Parser said: {error.msg}."]
        ) from error
    items = data.get("criteria") if isinstance(data, dict) else data
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        raise RubricFileError(
            'The JSON must be a list of criteria, or an object with a "criteria" list.'
        )
    return Extracted(
        records=[
            (n, {str(k): "" if v is None else str(v) for k, v in item.items()})
            for n, item in enumerate(items[:MAX_ROWS], 1)
        ]
    )


def _from_docx(content: bytes) -> Extracted:
    from docx import Document

    try:
        document = Document(io.BytesIO(content))
    except Exception as error:
        raise RubricFileError(
            "This is not a valid .docx file.", ["Re-save it from Word."]
        ) from error
    for table in document.tables:
        rows = [[cell.text for cell in row.cells] for row in table.rows]
        if len(rows) >= 3 and len(rows[0]) >= 2:
            return Extracted(records=_records_from_rows(rows))
    return Extracted(text="\n".join(p.text for p in document.paragraphs))


def _from_pdf(content: bytes) -> Extracted:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(content))
        text = "\n".join((page.extract_text() or "") for page in reader.pages[:MAX_PDF_PAGES])
    except Exception as error:
        raise RubricFileError("This is not a readable PDF.", ["Export it again as PDF."]) from error
    if not text.strip():
        raise RubricFileError(
            "The PDF has no selectable text (it may be a scan).",
            ["Upload the rubric as CSV, XLSX or DOCX instead."],
        )
    return Extracted(text=text)


def extract(filename: str, content: bytes) -> Extracted:
    extension = Path(filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise RubricFileError(
            f"Unsupported file type '{extension or 'none'}'.",
            [f"Supported: {', '.join(ALLOWED_EXTENSIONS)}"],
        )
    if not content.strip():
        raise RubricFileError("The file is empty.")
    handlers = {
        ".csv": _from_csv,
        ".xlsx": _from_xlsx,
        ".json": _from_json,
        ".docx": _from_docx,
        ".pdf": _from_pdf,
    }
    if extension in handlers:
        return handlers[extension](content)
    return Extracted(text=_decode(content))
