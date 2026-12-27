import json
from pathlib import Path

from chiron.core.logging_utils import AssessmentLogger, configure_logging
from chiron.core.schemas import MockProfile, SensorSample, SensorType


def test_assessment_logger_writes_sanitized_jsonl(tmp_path: Path):
    log_file = tmp_path / "chiron_events.jsonl"
    logger = configure_logging(log_path=log_file)
    assert logger is not None

    event_logger = AssessmentLogger(log_path=log_file)
    event_logger.log_sensor_sample(
        SensorSample(
            sensor_type=SensorType.MAX30205,
            values={"skin_temp_c": 36.4},
            quality_ok=True,
            source="mock",
        ),
        profile=MockProfile.FIT,
    )
    event_logger.log_calibration_event("Fluke ProSim 8", {"hr_bpm_offset": -1.2})

    lines = [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines() if line]
    assert len(lines) == 2
    assert lines[0]["event_type"] == "sensor_sample"
    assert lines[0]["sensor_type"] == "MAX30205"
    assert "frame_rgb" not in lines[0]
    assert lines[1]["event_type"] == "calibration_saved"
