"""Unit tests for Chiron evidence report generation utility."""

from __future__ import annotations

from pathlib import Path

from scripts.generate_evidence_reports import (
    REPORT_FILENAMES,
    generate_all_reports,
)


def test_generate_all_reports_creates_all_six_markdown_files(tmp_path: Path):
    """Verify generate_all_reports produces all markdown reports with substantial content."""
    reports_dir = tmp_path / "reports"
    created_paths = generate_all_reports(output_dir=reports_dir)

    assert len(created_paths) == len(REPORT_FILENAMES)
    for filename in REPORT_FILENAMES:
        path = reports_dir / filename
        assert path.exists(), f"Report file {filename} was not created"
        content = path.read_text(encoding="utf-8")
        assert len(content) > 400, f"Report {filename} is too short"
        assert "# " in content, f"Report {filename} is missing main markdown heading"


def test_fatigue_report_contains_uta_rldd_and_honest_status(tmp_path: Path):
    """Verify fatigue report cites UTA-RLDD accurately and reflects real dataset status honestly."""
    repo_root = Path(__file__).resolve().parents[2]
    reports_dir = tmp_path / "reports"
    generate_all_reports(output_dir=reports_dir)

    content = (reports_dir / "fatigue_model_evidence.md").read_text(encoding="utf-8")
    assert "UTA-RLDD" in content
    assert "Ghoddoosian, R., Galib, M., & Athitsos, V. (2019)" in content
    has_trained_model = (repo_root / "models" / "fatigue_model.joblib").exists()
    if has_trained_model:
        assert "evaluated_real_data" in content
        assert "84.63%" in content
    else:
        assert "pending_real_data" in content
    assert "test_fatigue_ml.py" in content


def test_stress_report_contains_wesad_and_loso(tmp_path: Path):
    """Verify stress report cites WESAD, LOSO, and reflects real dataset status honestly."""
    repo_root = Path(__file__).resolve().parents[2]
    reports_dir = tmp_path / "reports"
    generate_all_reports(output_dir=reports_dir)

    content = (reports_dir / "stress_model_evidence.md").read_text(encoding="utf-8")
    assert "WESAD" in content
    assert "Schmidt" in content
    assert "Leave-One-Subject-Out" in content or "LOSO" in content
    assert "Wrist" in content
    has_trained_model = (repo_root / "models" / "stress_model.joblib").exists()
    stress_report_path = repo_root / "docs" / "reports" / "stress_model_report.md"
    has_real_eval = stress_report_path.exists() and (
        "real_dataset" in stress_report_path.read_text(encoding="utf-8")
    )
    expected_status = (
        "evaluated_real_data"
        if (has_trained_model and has_real_eval)
        else "pending_real_data"
    )
    assert expected_status in content


def test_rppg_report_contains_pos_synthetic_benchmark_and_limitations(tmp_path: Path):
    """Verify rPPG report runs real synthetic POS/CHROM checks and marks UBFC-rPPG pending."""
    reports_dir = tmp_path / "reports"
    generate_all_reports(output_dir=reports_dir)

    content = (reports_dir / "rppg_benchmark_report.md").read_text(encoding="utf-8")
    assert "POS" in content
    assert "Wang" in content
    assert "UBFC-rPPG" in content
    assert "pending_real_data" in content
    assert "synthetic_optical_benchmark" in content
    assert "limitations" in content.lower()


def test_calibration_and_latency_reports_reflect_real_config_and_measurements(tmp_path: Path):
    """Verify calibration & latency reports read real config instead of faking numbers."""
    reports_dir = tmp_path / "reports"
    generate_all_reports(output_dir=reports_dir)

    cal = (reports_dir / "sensor_calibration_report.md").read_text(encoding="utf-8")
    assert "uncalibrated_default" in cal
    assert "pending_hardware_run" in cal

    lat = (reports_dir / "sensor_to_cloud_latency_report.md").read_text(encoding="utf-8")
    assert "OfflineSyncQueue" in lat
    assert "pending_hardware_run" in lat


def test_measurable_requirements_report_audits_all_six_requirements(tmp_path: Path):
    """Verify measurable requirements report audits primary requirements accurately."""
    reports_dir = tmp_path / "reports"
    generate_all_reports(output_dir=reports_dir)

    content = (reports_dir / "measurable_requirements_verification.md").read_text(encoding="utf-8")
    assert "REQ-1" in content
    assert "Tremor" in content
    assert "Fatigue" in content
    assert "Stress" in content
    assert "18.0" in content  # Matches chiron_thresholds.yaml yaw/pitch limit, not 25 deg
    assert "Quality Gate" in content
    assert "SQLite" in content


def test_generate_all_reports_supports_isolated_repo_root_and_parsed_stress_metrics(
    tmp_path: Path,
):
    """Verify repo_root isolation and real metric parsing without touching host models/."""
    import shutil

    from chiron.ml.evaluation import evaluate_classification_metrics, render_evaluation_markdown

    host_root = Path(__file__).resolve().parents[2]
    iso_root = tmp_path / "isolated_repo"
    shutil.copytree(host_root / "config", iso_root / "config")
    (iso_root / "models").mkdir(parents=True)
    (iso_root / "docs" / "reports").mkdir(parents=True)

    # First check clean isolated repo with zero trained models -> pending_real_data
    out_pending = tmp_path / "out_pending"
    generate_all_reports(output_dir=out_pending, repo_root=iso_root)
    stress_pending = (out_pending / "stress_model_evidence.md").read_text(encoding="utf-8")
    assert "pending_real_data" in stress_pending

    # Now populate stress model + real evaluation report in isolated repo
    (iso_root / "models" / "stress_model.joblib").write_bytes(b"stub")
    y_true = [0] * 10 + [1] * 10
    y_pred = [0] * 9 + [1] * 1 + [0] * 1 + [1] * 9  # 90% acc, 10% FNR
    eval_rep = evaluate_classification_metrics(
        y_true,
        y_pred,
        class_names=["non_stress", "stress"],
        model_name="WESAD Wrist Binary Stress Classifier",
        dataset_name="WESAD",
        dataset_status="real_dataset",
        cv_strategy="LeaveOneGroupOut (15 subjects)",
        num_subjects=15,
    )
    (iso_root / "docs" / "reports" / "stress_model_report.md").write_text(
        render_evaluation_markdown(eval_rep),
        encoding="utf-8",
    )

    out_eval = tmp_path / "out_eval"
    generate_all_reports(output_dir=out_eval, repo_root=iso_root)
    stress_eval = (out_eval / "stress_model_evidence.md").read_text(encoding="utf-8")
    assert "evaluated_real_data" in stress_eval
    assert "90.00%" in stress_eval
    assert "10.00%" in stress_eval
    assert "Macro Precision" in stress_eval
    assert "Macro Recall" in stress_eval
    fatigue_eval = (out_eval / "fatigue_model_evidence.md").read_text(encoding="utf-8")
    assert "pending_real_data" in fatigue_eval

    # Orphan .joblib without training report must NOT claim evaluated_real_data
    (iso_root / "docs" / "reports" / "stress_model_report.md").unlink()
    out_missing_rep = tmp_path / "out_missing_rep"
    generate_all_reports(output_dir=out_missing_rep, repo_root=iso_root)
    stress_no_rep = (out_missing_rep / "stress_model_evidence.md").read_text(encoding="utf-8")
    assert "pending_real_data" in stress_no_rep
    assert "| `evaluated_real_data` |" not in stress_no_rep
