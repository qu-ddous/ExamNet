"""Excel question-bank importer/validator and CSV/XLSX results exporter."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

REQUIRED_HEADERS = ["Question", "OptionA", "OptionB", "OptionC", "OptionD", "Answer"]
VALID_ANSWERS = {"A", "B", "C", "D"}


@dataclass(frozen=True)
class RowValidationError:
    row_number: int  # 1-indexed Excel row (header is row 1, first data row is row 2)
    reason: str
    suggestion: str


@dataclass(frozen=True)
class ParsedQuestionRow:
    row_number: int
    question_text: str
    options: dict[str, str]  # A, B, C, D -> text
    correct_key: str  # A, B, C, or D


@dataclass
class ExcelValidationReport:
    filename: str
    detected_columns: list[str]
    missing_columns: list[str]
    total_rows: int
    valid_rows: list[ParsedQuestionRow]
    errors: list[RowValidationError]

    @property
    def is_valid_structure(self) -> bool:
        return len(self.missing_columns) == 0


def _clean_cell(val: Any) -> str:
    import pandas as pd

    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    return str(val).strip()


def validate_excel_question_bank(file_path: Path) -> ExcelValidationReport:
    """Parse and strictly validate an Excel (.xlsx/.xls) MCQ question bank."""
    import pandas as pd

    df = pd.read_excel(file_path, dtype=object)
    df.columns = [str(c).strip() for c in df.columns]
    detected = list(df.columns)
    missing = [h for h in REQUIRED_HEADERS if h not in detected]

    if missing:
        return ExcelValidationReport(
            filename=file_path.name,
            detected_columns=detected,
            missing_columns=missing,
            total_rows=len(df),
            valid_rows=[],
            errors=[
                RowValidationError(
                    row_number=1,
                    reason=f"Missing required column(s): {', '.join(missing)}",
                    suggestion="Ensure header row contains: Question, OptionA, OptionB, OptionC, OptionD, Answer",
                )
            ],
        )

    valid_rows: list[ParsedQuestionRow] = []
    errors: list[RowValidationError] = []
    seen_questions: set[str] = set()

    for idx, row in df.iterrows():
        excel_row = int(idx) + 2
        q_text = _clean_cell(row.get("Question"))
        opt_a = _clean_cell(row.get("OptionA"))
        opt_b = _clean_cell(row.get("OptionB"))
        opt_c = _clean_cell(row.get("OptionC"))
        opt_d = _clean_cell(row.get("OptionD"))
        ans = _clean_cell(row.get("Answer")).upper()

        if not q_text:
            errors.append(
                RowValidationError(
                    row_number=excel_row,
                    reason="Question text is empty",
                    suggestion="Provide non-empty text in the Question column.",
                )
            )
            continue

        if not all([opt_a, opt_b, opt_c, opt_d]):
            missing_opts = [
                lbl
                for lbl, val in [("OptionA", opt_a), ("OptionB", opt_b), ("OptionC", opt_c), ("OptionD", opt_d)]
                if not val
            ]
            errors.append(
                RowValidationError(
                    row_number=excel_row,
                    reason=f"Missing option text in {', '.join(missing_opts)}",
                    suggestion="All four options (OptionA–OptionD) are required for each MCQ.",
                )
            )
            continue

        if ans not in VALID_ANSWERS:
            errors.append(
                RowValidationError(
                    row_number=excel_row,
                    reason=f"Invalid Answer key '{ans}'",
                    suggestion="Answer must be one of A, B, C, or D.",
                )
            )
            continue

        norm_q = " ".join(q_text.lower().split())
        if norm_q in seen_questions:
            errors.append(
                RowValidationError(
                    row_number=excel_row,
                    reason="Duplicate question text in workbook",
                    suggestion="Remove or reword duplicate question.",
                )
            )
            continue

        seen_questions.add(norm_q)
        valid_rows.append(
            ParsedQuestionRow(
                row_number=excel_row,
                question_text=q_text,
                options={"A": opt_a, "B": opt_b, "C": opt_c, "D": opt_d},
                correct_key=ans,
            )
        )

    return ExcelValidationReport(
        filename=file_path.name,
        detected_columns=detected,
        missing_columns=[],
        total_rows=len(df),
        valid_rows=valid_rows,
        errors=errors,
    )


def export_results_to_file(rows: list[dict[str, Any]], output_path: Path, fmt: str = "xlsx") -> Path:
    """Export graded exam results to CSV or XLSX."""
    import pandas as pd

    output_path.parent.mkdir(parents=True, exist_ok=True)
    columns = [
        "roll_number",
        "student_name",
        "status",
        "correct_count",
        "incorrect_count",
        "unanswered_count",
        "score",
        "total_marks",
        "violation_count",
        "graded_at",
    ]
    df = pd.DataFrame(rows, columns=columns)
    if fmt.lower() == "csv":
        df.to_csv(output_path, index=False, encoding="utf-8-sig")
    else:
        df.to_excel(output_path, index=False, engine="openpyxl")
    return output_path
