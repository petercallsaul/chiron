#!/bin/bash
export DISPLAY=:0
export WAYLAND_DISPLAY=wayland-0
export XDG_RUNTIME_DIR=/run/user/1000

# Ensure sidecar backend is healthy (requires passwordless sudo for restart, or systemd auto-restart)
if ! curl -s http://127.0.0.1:8765/api/v1/health > /dev/null; then
    sudo -n systemctl restart chiron-sidecar.service 2>/dev/null || echo "Sidecar not running; start chiron-sidecar.service manually." >&2
    sleep 2
fi

# Kill any stale chromium kiosk instance cleanly by exact process name
pkill -x chromium || true
sleep 0.5

# Launch Chromium App with hardware GPU compositing on Wayland/Labwc (avoids 190% CPU software repaint)
exec /usr/bin/chromium \
  --app=http://127.0.0.1:8765/ \
  --start-maximized \
  --no-first-run \
  --no-default-browser-check \
  --disable-features=Translate \
  --disable-background-networking \
  --disable-renderer-accessibility \
  --password-store=basic \
  --ozone-platform=wayland \
  --enable-gpu-rasterization \
  --ignore-gpu-blocklist
