from pathlib import Path

import pytest


@pytest.fixture
def project_root() -> Path:
    return Path(__file__).resolve().parents[1]


@pytest.fixture
def config_dir(project_root: Path) -> Path:
    return project_root / "config"


@pytest.fixture
def thresholds_path(config_dir: Path) -> Path:
    return config_dir / "chiron_thresholds.yaml"


@pytest.fixture
def hardware_pins_path(config_dir: Path) -> Path:
    return config_dir / "hardware_pins.yaml"


@pytest.fixture
def calibration_offsets_path(config_dir: Path) -> Path:
    return config_dir / "calibration_offsets.json"
