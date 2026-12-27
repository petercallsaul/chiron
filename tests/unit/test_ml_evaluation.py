import pytest

from chiron.ml.evaluation import evaluate_classification_metrics, render_evaluation_markdown


def test_evaluate_classification_metrics_computes_fnr_and_confusion_matrix():
    # Binary case: 0=non_stress, 1=stress
    # 5 true negatives, 0 false positives, 1 false negative, 4 true positives
    y_true = [0, 0, 0, 0, 0, 1, 1, 1, 1, 1]
    y_pred = [0, 0, 0, 0, 0, 0, 1, 1, 1, 1]

    report = evaluate_classification_metrics(
        y_true,
        y_pred,
        class_names=["non_stress", "stress"],
        model_name="WESAD Binary Stress",
        dataset_name="WESAD",
        dataset_status="real_dataset",
        cv_strategy="LeaveOneGroupOut (15 subjects)",
        num_subjects=15,
    )
    assert report.accuracy == pytest.approx(0.90)
    assert report.false_negative_rate == pytest.approx(0.20)  # 1 FN / 5 true stress
    assert report.confusion_matrix == [[5, 0], [1, 4]]
    assert report.meets_target_accuracy is True
    assert report.meets_stretch_accuracy is True

    md = render_evaluation_markdown(report)
    assert "WESAD Binary Stress" in md
    assert "real_dataset" in md
    assert "0.900" in md or "90.0%" in md
