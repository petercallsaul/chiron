#!/usr/bin/env bash
# ==============================================================================
# Chiron Pre-Op Screening System - Raspberry Pi 4 Hardware Setup Script
# ==============================================================================
# Installs APT hardware dependencies, configures I2C and CSI camera interfaces,
# sets udev permissions for non-root sensor access, provisions Python 3.11 venv,
# and installs the chiron-sidecar systemd background service.
#
# Target OS: Raspberry Pi OS (64-bit Debian Bookworm / Bullseye)
# Low-voltage power: 5V DC via USB-C or LiFePO4 battery pack (max 15W)
# ==============================================================================

set -euo pipefail

echo "=== [1/7] Updating APT package repositories ==="
sudo apt-get update -y

echo "=== [2/7] Installing hardware and multimedia dependencies ==="
sudo apt-get install -y \
    i2c-tools \
    python3-smbus2 \
    python3-picamera2 \
    python3-libcamera \
    libcamera-tools \
    libcap-dev \
    libopenblas-dev \
    python3-pip \
    python3-venv \
    python3-dev \
    git \
    curl \
    sqlite3

echo "=== [3/7] Enabling I2C and Camera interfaces via raspi-config ==="
if command -v raspi-config >/dev/null 2>&1; then
    sudo raspi-config nonint do_i2c 0 || true
    sudo raspi-config nonint do_camera 0 || true
    echo "I2C and Camera interfaces enabled in boot configuration."
else
    echo "raspi-config not detected; verify dtparam=i2c_arm=on in /boot/firmware/config.txt manually."
fi

echo "=== [4/7] Configuring user groups and udev permissions ==="
CURRENT_USER="${SUDO_USER:-$USER}"
sudo usermod -aG i2c,video,gpio "$CURRENT_USER" || true

# Udev rule for non-root access to I2C devices and video nodes
cat << 'EOF' | sudo tee /etc/udev/rules.d/99-chiron-hardware.rules > /dev/null
KERNEL=="i2c-[0-9]*", GROUP="i2c", MODE="0660"
KERNEL=="video[0-9]*", GROUP="video", MODE="0660"
KERNEL=="dma_heap*", GROUP="video", MODE="0660"
EOF

sudo udevadm control --reload-rules || true
sudo udevadm trigger || true

echo "=== [5/7] Provisioning Python virtual environment ==="
CHIRON_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$CHIRON_DIR"

if [ ! -d ".venv" ]; then
    python3 -m venv --system-site-packages .venv
fi

# Activate and install requirements
# Using system-site-packages allows access to picamera2 and smbus2 apt packages
source .venv/bin/activate
pip install --upgrade pip setuptools wheel
pip install -r requirements.txt
pip install -e .

MODELS_DIR="$CHIRON_DIR/models"
mkdir -p "$MODELS_DIR"
_download_task_model() {
    local filename="$1"
    local url="$2"
    local dest="$MODELS_DIR/$filename"
    if [ -s "$dest" ]; then
        echo "Found existing MediaPipe asset: $dest"
        return 0
    fi
    echo "Downloading MediaPipe asset: $filename ..."
    if ! curl -fsSL --connect-timeout 10 --max-time 120 "$url" -o "$dest.tmp"; then
        rm -f "$dest.tmp"
        echo "Warning: offline or failed to download $filename; copy it manually into $MODELS_DIR before hardware run."
        return 0
    fi
    mv "$dest.tmp" "$dest"
}

_download_task_model \
    "face_landmarker.task" \
    "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task"
_download_task_model \
    "hand_landmarker.task" \
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"

echo "=== [6/7] Installing chiron-sidecar systemd unit ==="
cat << EOF | sudo tee /etc/systemd/system/chiron-sidecar.service > /dev/null
[Unit]
Description=Chiron Acute Pre-Op Fitness Screening Engine Sidecar
After=network.target local-fs.target
Wants=network.target

[Service]
Type=simple
User=$CURRENT_USER
WorkingDirectory=$CHIRON_DIR
Environment="CHIRON_MODE=hardware"
Environment="CHIRON_API_PORT=8765"
Environment="CHIRON_API_HOST=127.0.0.1"
Environment="PYTHONUNBUFFERED=1"
ExecStart=$CHIRON_DIR/.venv/bin/python $CHIRON_DIR/scripts/run_sidecar.py --mode hardware --port 8765 --host 127.0.0.1
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable chiron-sidecar.service

echo "=== [7/7] Running Hardware Verification Probe ==="
"$CHIRON_DIR/.venv/bin/python" scripts/verify_hardware.py --no-mock-fallback || echo "Warning: hardware probe exited non-zero; inspect I2C/camera connections."

echo ""
echo "=========================================================================="
echo "Chiron Raspberry Pi 4 installation complete!"
echo "To start the background sidecar service now: sudo systemctl start chiron-sidecar"
echo "To check service status: sudo systemctl status chiron-sidecar"
echo "To inspect live sensor logs: journalctl -u chiron-sidecar -f"
echo "=========================================================================="
