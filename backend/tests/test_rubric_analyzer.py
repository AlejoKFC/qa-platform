import io
import json
from pathlib import Path

import pytest
from docx import Document
from openpyxl import Workbook

from app.ai.providers.mock import MockProvider
from app.rubrics.analyzer import RubricAnalysisError, analyze

RUBRICS = Path(__file__).resolve().parents[1] / "data" / "rubrics"


class FakeProvider:
    name = "fake"

    def __init__(self, reply: str) -> None:
        self.reply = reply

    def complete(self, system: str, user: str, max_tokens: int = 1024) -> str:
        return self.reply


def _analyze(name: str, content: str | bytes, provider=None):  # type: ignore[no-untyped-def]
    data = content.encode() if isinstance(content, str) else content
    return analyze(name, data, provider or MockProvider())


def test_sample_csv_gives_criteria_with_ids_weights_and_citations() -> None:
    result = analyze(
        "ecommerce_rubric.csv", (RUBRICS / "ecommerce_rubric.csv").read_bytes(), MockProvider()
    )
    assert result.method == "structured"
    assert [c.id for c in result.criteria] == [
        "greeting_empathy",
        "verifies_identity",
        "returns_policy",
        "closing",
    ]
    identity = result.criteria[1]
    assert identity.critical and identity.weight == 30
    assert identity.source_ref == "Row 3" and "Verifies the customer" in (identity.source or "")
    assert result.warnings == []  # suma 100 y hay un crítico


def test_missing_weight_column_fails_with_hints() -> None:
    with pytest.raises(RubricAnalysisError) as error:
        _analyze("r.csv", "Criterion,Description\nGreeting,Greets\nClosing,Closes\n")
    assert "weight" in error.value.message.lower()
    assert any("Columns found" in hint for hint in error.value.hints)


def test_row_with_invalid_weight_names_the_row() -> None:
    with pytest.raises(RubricAnalysisError) as error:
        _analyze("r.csv", "Criterion,Description,Weight\nGreeting,Greets,abc\nClosing,Closes,20\n")
    assert "Row 2" in error.value.message


def test_total_row_is_skipped_and_weights_warning_is_reported() -> None:
    result = _analyze(
        "r.csv", "Criterion,Description,Weight\nA one,Does a,30\nB two,Does b,30\nTotal,,60\n"
    )
    assert len(result.criteria) == 2
    assert any("total" in w.lower() for w in result.warnings)
    assert any("add up to 60" in w for w in result.warnings)
    assert any("No criterion is marked as critical" in w for w in result.warnings)


def test_duplicate_criterion_names_get_unique_ids() -> None:
    result = _analyze("r.csv", "Criterion,Description,Weight\nTone,One,50\nTone,Two,50\n")
    assert len({c.id for c in result.criteria}) == 2


def test_too_few_criteria_fails() -> None:
    with pytest.raises(RubricAnalysisError):
        _analyze("r.csv", "Criterion,Description,Weight\nOnly one,Does a,100\n")


def test_xlsx_is_read_from_the_first_sheet() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Criterion", "Description", "Weight", "Critical"])
    sheet.append(["Greeting", "Greets the customer", 40, "no"])
    sheet.append(["Verification", "Verifies identity", 60, "yes"])
    buffer = io.BytesIO()
    workbook.save(buffer)
    result = _analyze("r.xlsx", buffer.getvalue())
    assert [c.weight for c in result.criteria] == [40, 60] and result.criteria[1].critical


@pytest.mark.parametrize("wrap", [lambda items: items, lambda items: {"criteria": items}])
def test_json_list_or_object(wrap) -> None:  # type: ignore[no-untyped-def]
    items = [
        {"name": "Greeting", "description": "Greets", "weight": 50},
        {"name": "Closing", "description": "Closes", "weight": 50, "critical": True},
    ]
    assert len(_analyze("r.json", json.dumps(wrap(items))).criteria) == 2


def test_numbered_text_rubric_is_parsed_with_line_citations() -> None:
    result = analyze(
        "healthcare_rubric.txt", (RUBRICS / "healthcare_rubric.txt").read_bytes(), MockProvider()
    )
    assert result.method == "text-pattern" and len(result.criteria) == 4
    assert [c.critical for c in result.criteria] == [False, True, True, False]
    assert result.criteria[0].source_ref == "Line 3"


def test_free_text_needs_an_ai_provider() -> None:
    with pytest.raises(RubricAnalysisError) as error:
        _analyze("r.txt", "Our agents should be kind and verify the customer. That is all we ask.")
    assert error.value.hints


def test_llm_extraction_verifies_the_quoted_source() -> None:
    text = "Agents must greet customers warmly. Agents must verify identity first."
    reply = json.dumps(
        {
            "criteria": [
                {
                    "name": "Greeting",
                    "description": "Greets warmly",
                    "weight": 40,
                    "source": "Agents must greet customers warmly.",
                },
                {
                    "name": "Verification",
                    "description": "Verifies",
                    "weight": 60,
                    "critical": True,
                    "source": "A sentence that is not in the document.",
                },
            ]
        }
    )
    result = _analyze("r.txt", text, FakeProvider(reply))
    assert result.method == "llm"
    assert result.criteria[0].source == "Agents must greet customers warmly."
    assert result.criteria[1].source is None
    assert any("Verification" in w for w in result.warnings)


def test_llm_garbage_output_fails_cleanly() -> None:
    with pytest.raises(RubricAnalysisError):
        _analyze(
            "r.txt", "Some free text without numbered criteria at all.", FakeProvider("not json")
        )


def test_docx_with_a_table_and_docx_with_numbered_paragraphs() -> None:
    table_doc = Document()
    table = table_doc.add_table(rows=3, cols=3)
    for row, values in enumerate(
        [
            ("Criterion", "Description", "Weight"),
            ("Greeting", "Greets", "40"),
            ("Closing", "Closes", "60"),
        ]
    ):
        for col, value in enumerate(values):
            table.cell(row, col).text = value
    buffer = io.BytesIO()
    table_doc.save(buffer)
    assert len(_analyze("r.docx", buffer.getvalue()).criteria) == 2

    text_doc = Document()
    text_doc.add_paragraph("1. Greeting (40%): Greets the customer.")
    text_doc.add_paragraph("2. Closing (60%, critical): Closes politely.")
    buffer = io.BytesIO()
    text_doc.save(buffer)
    assert _analyze("r.docx", buffer.getvalue()).method == "text-pattern"


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("r.xlsx", b"not a zip"),
        ("r.pdf", b"%PDF-broken"),
        ("r.docx", b"nope"),
        ("r.csv", b"  \n"),
        ("r.exe", b"MZ"),
        ("r.json", b"{bad"),
    ],
)
def test_broken_or_unsupported_files_fail_with_a_message(name: str, content: bytes) -> None:
    with pytest.raises(RubricAnalysisError) as error:
        _analyze(name, content)
    assert error.value.message
