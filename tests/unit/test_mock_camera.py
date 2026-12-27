import numpy as np

from chiron.camera.interfaces import CameraInterface
from chiron.camera.mock_camera import CameraDefect, MockCamera


def test_mock_camera_contract_and_defect_profiles():
    cam = MockCamera(width=320, height=240)
    assert isinstance(cam, CameraInterface)
    assert cam.is_mock is True

    cam.open()
    assert cam.health_check() is True

    cam.set_defect(CameraDefect.NONE)
    nominal = cam.read_frame()
    assert nominal.frame_rgb.shape == (240, 320, 3)
    assert nominal.frame_rgb.dtype == np.uint8
    assert 90.0 <= float(nominal.frame_rgb.mean()) <= 180.0
    assert nominal.metadata["face_detected"] is True

    cam.set_defect(CameraDefect.DARK)
    dark = cam.read_frame()
    assert float(dark.frame_rgb.mean()) < 40.0

    cam.set_defect(CameraDefect.NO_FACE)
    no_face = cam.read_frame()
    assert no_face.metadata["face_detected"] is False

    cam.close()
    assert cam.health_check() is False
