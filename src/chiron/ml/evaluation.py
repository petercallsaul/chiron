"""Shared classification evaluation metrics, safety FNR calculation, and Markdown reports."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

import numpy as np
from pydantic import BaseModel, Field
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)

from chiron.core.schemas import utc_now


class ClassificationEvaluationReport(BaseModel):
    """Structured cross-validation evaluation deliverable for one Chiron ML model."""

    model_name: str
    dataset_name: str
    dataset_status: str  # "real_dataset" | "synthetic_smoke_only" | "pending_real_data"
    cv_strategy: str
    evaluated_at_utc: datetime = Field(default_factory=utc_now)
    num_samples: int
    num_subjects: int
    class_names: list[str]
    accuracy: float
    precision_macro: float
    recall_macro: float
    f1_macro: float
    false_negative_rate: float
    confusion_matrix: list[list[int]]
    meets_target_accuracy: bool
    meets_stretch_accuracy: bool
    notes: list[str] = Field(default_factory=list)


def evaluate_classification_metrics(
    y_true: Sequence[int] | np.ndarray,
    y_pred: Sequence[int] | np.ndarray,
    class_names: Sequence[str],
    *,
    model_name: str,
    dataset_name: str,
    dataset_status: str,
    cv_strategy: str,
    num_subjects: int,
    notes: list[str] | None = None,
) -> ClassificationEvaluationReport:
    """Compute accuracy, confusion matrix, macro precision/recall/F1, and non-nominal FNR."""
    yt = np.asarray(y_true, dtype=np.int64)
    yp = np.asarray(y_pred, dtype=np.int64)
    if yt.ndim != 1 or yp.ndim != 1 or len(yt) == 0 or len(yt) != len(yp):
        raise ValueError("y_true and y_pred must be non-empty 1D arrays of equal length")

    labels = list(range(len(class_names)))
    cm = confusion_matrix(yt, yp, labels=labels)
    acc = float(accuracy_score(yt, yp))
    prec = float(precision_score(yt, yp, labels=labels, average="macro", zero_division=0))
    rec = float(recall_score(yt, yp, labels=labels, average="macro", zero_division=0))
    f1 = float(f1_score(yt, yp, labels=labels, average="macro", zero_division=0))

    # Screening safety FNR: true non-nominal samples (>0) misclassified as nominal (0)
    pos_mask = yt > 0
    if int(np.sum(pos_mask)) > 0:
        fn = int(np.sum((yt > 0) & (yp == 0)))
        fnr = float(fn / int(np.sum(pos_mask)))
    else:
        fnr = 0.0

    return ClassificationEvaluationReport(
        model_name=model_name,
        dataset_name=dataset_name,
        dataset_status=dataset_status,
        cv_strategy=cv_strategy,
        num_samples=int(len(yt)),
        num_subjects=int(num_subjects),
        class_names=list(class_names),
        accuracy=round(acc, 4),
        precision_macro=round(prec, 4),
        recall_macro=round(rec, 4),
        f1_macro=round(f1, 4),
        false_negative_rate=round(fnr, 4),
        confusion_matrix=[[int(v) for v in row] for row in cm.tolist()],
        meets_target_accuracy=acc >= 0.80,
        meets_stretch_accuracy=acc >= 0.85,
        notes=list(notes or []),
    )


def render_evaluation_markdown(report: ClassificationEvaluationReport) -> str:
    """Render an evidence Markdown deliverable table with confusion matrix and target status."""
    acc_status = (
        "PASS (85%+)"
        if report.meets_stretch_accuracy
        else ("PASS (80%+)" if report.meets_target_accuracy else "BELOW TARGET")
    )
    lines = [
        f"# Model Evaluation Report: {report.model_name}",
        "",
        f"- **Dataset:** {report.dataset_name}",
        f"- **Dataset Status:** `{report.dataset_status}`",
        f"- **Cross-Validation Strategy:** {report.cv_strategy}",
        f"- **Subjects / Windows:** {report.num_subjects} subjects, {report.num_samples} windows",
        f"- **Evaluated At (UTC):** {report.evaluated_at_utc.isoformat()}",
        "",
        "## Headline Metrics",
        "",
        "| Metric | Value | Target | Status |",
        "| :--- | ---: | ---: | :--- |",
        f"| **Accuracy** | {report.accuracy * 100.0:.2f}% ({report.accuracy:.4f}) "
        f"| >= 80% (>= 85% target) | {acc_status} |",
        f"| **Macro Precision** | {report.precision_macro:.4f} | - | - |",
        f"| **Macro Recall** | {report.recall_macro:.4f} | - | - |",
        f"| **Macro F1** | {report.f1_macro:.4f} | - | - |",
        f"| **False Negative Rate (FNR)** | {report.false_negative_rate * 100.0:.2f}% "
        f"({report.false_negative_rate:.4f}) | Minimize | Lower is safer |",
        "",
        "## Confusion Matrix (Rows = True Label, Columns = Predicted Label)",
        "",
        "| True \\ Pred | " + " | ".join(report.class_names) + " |",
        "| :--- | " + " | ".join(["---:"] * len(report.class_names)) + " |",
    ]
    for name, row in zip(report.class_names, report.confusion_matrix, strict=True):
        lines.append(f"| **{name}** | " + " | ".join(str(cell) for cell in row) + " |")

    if report.notes:
        lines.extend(["", "## Notes & Provenance", ""])
        for note in report.notes:
            lines.append(f"- {note}")

    lines.append("")
    return "\n".join(lines)
