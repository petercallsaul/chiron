"""Pre-Op Clinical Telemetry Server for Raspberry Pi 4.

Interfacing:
- ADS1115 ADC (0x48) reading AD8232 Single-Lead ECG at 860 SPS continuous mode
- MLX90614 Infrared Thermometer (0x5A) reading Skin (Object) & Ambient Temperature
- MPU6050 / MPU6500 IMU (0x68) reading 3-axis Accelerometer & Gyroscope
- GPIO 17 & 27: AD8232 LO+ / LO- Leads-Off Detection
"""

from __future__ import annotations

import json
import logging
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from smbus2 import SMBus

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
LOGGER = logging.getLogger("pi_sensors")

# Leads detection via gpiozero on Pi pins GPIO 17 and 27
try:
    from gpiozero import DigitalInputDevice

    lo_p = DigitalInputDevice(17, pull_up=False)
    lo_n = DigitalInputDevice(27, pull_up=False)
except Exception as exc:
    LOGGER.warning("GPIO zero leads detection unavailable: %s", exc)
    lo_p = lo_n = None

data_lock = threading.Lock()
data: dict[str, object] = {
    "ecg": [],
    "temp_obj": None,
    "temp_amb": None,
    "accel": [0.0, 0.0, 0.0],
    "gyro": [0.0, 0.0, 0.0],
    "leads": "unknown",
}


def s16(h: int, l: int) -> int:
    """Convert two 8-bit bytes into signed 16-bit integer."""
    v = (h << 8) | l
    return v - 65536 if v > 32767 else v


def init_ads1115_continuous(bus: SMBus) -> None:
    """Configure ADS1115 for continuous conversion at 860 SPS, AIN0 vs GND, +/-4.096V range.

    Register 0x01 (Config):
    MSB 0x42: OS=0, MUX=100 (AIN0-GND), PGA=001 (+/-4.096V), MODE=0 (Continuous Conversion)
    LSB 0xE3: DR=111 (860 SPS), COMP_MODE=0, COMP_POL=0, COMP_LAT=0, COMP_QUE=11 (Disable comparator)
    """
    bus.write_i2c_block_data(0x48, 0x01, [0x42, 0xE3])


def read_ecg_continuous(bus: SMBus) -> float:
    """Read latest conversion from ADS1115 conversion register (0x00) in continuous mode (~0.2 ms)."""
    d = bus.read_i2c_block_data(0x48, 0x00, 2)
    return s16(d[0], d[1]) * 4.096 / 32768.0


def read_mlx(bus: SMBus, reg: int) -> float | None:
    """Read MLX90614 temperature register with PEC retry."""
    for _ in range(3):
        try:
            raw = bus.read_word_data(0x5A, reg)
            return raw * 0.02 - 273.15
        except OSError:
            pass
    return None


def init_mpu(bus: SMBus) -> None:
    """Wake up MPU6050 / MPU6500 from sleep mode and configure +/-2g and +/-250 dps."""
    try:
        bus.write_byte_data(0x68, 0x6B, 0x00)  # Clear SLEEP bit
        bus.write_byte_data(0x68, 0x1B, 0x00)  # Gyro config: +/- 250 dps
        bus.write_byte_data(0x68, 0x1C, 0x00)  # Accel config: +/- 2g
    except Exception as exc:
        LOGGER.debug("MPU init warning: %s", exc)


def sensor_loop() -> None:
    """Continuous high-frequency non-blocking sensor acquisition loop."""
    while True:
        try:
            with SMBus(1) as bus:
                init_ads1115_continuous(bus)
                init_mpu(bus)
                last_slow_read = 0.0
                last_mlx_read = 0.0
                ecg_failures = 0

                while True:
                    t_now = time.time()

                    # 1. High-rate ECG read (runs continuously at ~100 Hz cadence)
                    try:
                        ecg_v = read_ecg_continuous(bus)
                        with data_lock:
                            data["ecg"].append(round(ecg_v, 3))
                            if len(data["ecg"]) > 300:
                                data["ecg"] = data["ecg"][-300:]
                        ecg_failures = 0
                    except OSError:
                        ecg_failures += 1
                        if ecg_failures > 5:
                            # Re-initialize continuous mode if config was reset
                            try:
                                init_ads1115_continuous(bus)
                            except Exception:
                                pass

                    # 2. Accel / Gyro / Leads read (every 100 ms / 10 Hz)
                    if t_now - last_slow_read >= 0.10:
                        last_slow_read = t_now
                        try:
                            d = bus.read_i2c_block_data(0x68, 0x3B, 14)
                            ax = round(s16(d[0], d[1]) / 16384.0, 2)
                            ay = round(s16(d[2], d[3]) / 16384.0, 2)
                            az = round(s16(d[4], d[5]) / 16384.0, 2)
                            gx = round(s16(d[8], d[9]) / 131.0, 1)
                            gy = round(s16(d[10], d[11]) / 131.0, 1)
                            gz = round(s16(d[12], d[13]) / 131.0, 1)
                            with data_lock:
                                data["accel"] = [ax, ay, az]
                                data["gyro"] = [gx, gy, gz]
                        except OSError:
                            pass

                        if lo_p is not None and lo_n is not None:
                            try:
                                leads_loose = bool(lo_p.value or lo_n.value)
                                with data_lock:
                                    data["leads"] = "loose" if leads_loose else "connected"
                            except Exception:
                                pass

                    # 3. MLX90614 Temperature read (every 500 ms / 2 Hz, non-blocking)
                    if t_now - last_mlx_read >= 0.50:
                        last_mlx_read = t_now
                        t_obj = read_mlx(bus, 0x07)
                        t_amb = read_mlx(bus, 0x06)
                        obj_ok = t_obj is not None and 0.0 < t_obj < 60.0
                        amb_ok = t_amb is not None and -20.0 < t_amb < 70.0
                        with data_lock:
                            data["temp_obj"] = round(t_obj, 2) if obj_ok else None
                            data["temp_amb"] = round(t_amb, 2) if amb_ok else None

                    time.sleep(0.008)  # ~100-120 Hz sampling loop without CPU burn
        except Exception as exc:
            LOGGER.error("I2C bus recovery triggered: %s", exc)
            time.sleep(1.0)


PAGE = """<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Chiron Pre-Op Telemetry Sensors</title>
<style>
* {box-sizing:border-box;}
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;background:#0b0e14;color:#e6edf3;margin:0;padding:20px}
h1{font-size:22px;margin:0 0 16px 0;font-weight:600;display:flex;align-items:center;gap:10px}
.badge{background:#238636;color:#fff;font-size:12px;padding:3px 8px;border-radius:12px;font-weight:normal}
.badge.loose{background:#da3633}
.row{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:14px;margin-bottom:20px}
.card{background:#161b22;border:1px solid #30363d;border-radius:10px;padding:16px;box-shadow:0 4px 12px rgba(0,0,0,0.2)}
.card-label{font-size:13px;color:#8b949e;text-transform:uppercase;letter-spacing:0.5px;margin-bottom:6px}
.big{font-size:26px;font-weight:700;color:#58a6ff}
.sub{font-size:13px;color:#8b949e;margin-top:6px}
.plot-card{background:#161b22;border:1px solid #30363d;border-radius:10px;padding:16px}
canvas{width:100%;height:220px;background:#05070a;border-radius:8px;border:1px solid #21262d;display:block}
.ecg-header{display:flex;justify-content:space-between;align-items:center;margin-bottom:10px}
.ecg-title{font-size:15px;font-weight:600}
.ecg-voltage{font-size:14px;color:#3fb950;font-family:monospace}
</style>
</head>
<body>
<h1>Pre-Op Telemetry Sensors <span id="badge" class="badge">Active</span></h1>
<div class="row">
  <div class="card">
    <div class="card-label">Skin Temperature (MLX90614)</div>
    <div class="big" id="to">--</div>
    <div class="sub">Ambient: <span id="ta">--</span></div>
  </div>
  <div class="card">
    <div class="card-label">Gyroscope (MPU6050/6500)</div>
    <div class="big" id="gy_mag">-- °/s</div>
    <div class="sub" id="gy_axes">X / Y / Z in deg/s</div>
  </div>
  <div class="card">
    <div class="card-label">Accelerometer (Gravity)</div>
    <div class="big" id="ac_mag">-- g</div>
    <div class="sub" id="ac_axes">X / Y / Z in g</div>
  </div>
  <div class="card">
    <div class="card-label">ECG Leads (AD8232 LO+/LO-)</div>
    <div class="big" id="ld">--</div>
    <div class="sub" id="ld_sub">Electrode status</div>
  </div>
</div>
<div class="plot-card">
  <div class="ecg-header">
    <div class="ecg-title">AD8232 Lead-I Electrocardiogram (ADS1115 A0)</div>
    <div class="ecg-voltage" id="v_now">-- V</div>
  </div>
  <canvas id="c" width="900" height="220"></canvas>
</div>
<script>
const c = document.getElementById('c'), x = c.getContext('2d');
function draw(e){
  x.clearRect(0, 0, c.width, c.height);
  if(!e || !e.length) return;
  
  // Medical grid lines
  x.strokeStyle = '#141c26';
  x.lineWidth = 1;
  for(let gx = 30; gx < c.width; gx += 30){
    x.beginPath(); x.moveTo(gx, 0); x.lineTo(gx, c.height); x.stroke();
  }
  for(let gy = 25; gy < c.height; gy += 25){
    x.beginPath(); x.moveTo(0, gy); x.lineTo(c.width, gy); x.stroke();
  }
  
  let mn = Math.min(...e), mx = Math.max(...e);
  if(mx - mn < 0.15){ mx += 0.10; mn -= 0.10; }
  
  x.strokeStyle = '#3fb950';
  x.lineWidth = 2;
  x.lineJoin = 'round';
  x.beginPath();
  e.forEach((v, i) => {
    let px = i * c.width / (e.length - 1);
    let py = c.height - ((v - mn) / (mx - mn) * (c.height - 30)) - 15;
    i ? x.lineTo(px, py) : x.moveTo(px, py);
  });
  x.stroke();
}
async function tick(){
  try{
    const res = await fetch('/data');
    if(!res.ok) return;
    const d = await res.json();
    to.textContent = d.temp_obj === null ? '--' : d.temp_obj.toFixed(2) + ' °C';
    ta.textContent = d.temp_amb === null ? '--' : d.temp_amb.toFixed(2) + ' °C';
    
    if (d.gyro && d.gyro.length >= 3) {
      const gx = d.gyro[0], gy = d.gyro[1], gz = d.gyro[2];
      const gMag = Math.hypot(gx, gy, gz);
      gy_mag.textContent = gMag.toFixed(1) + ' °/s';
      gy_axes.textContent = `X: ${gx >= 0 ? '+' : ''}${gx.toFixed(1)} · Y: ${gy >= 0 ? '+' : ''}${gy.toFixed(1)} · Z: ${gz >= 0 ? '+' : ''}${gz.toFixed(1)}`;
    }
    if (d.accel && d.accel.length >= 3) {
      const ax = d.accel[0], ay = d.accel[1], az = d.accel[2];
      const aMag = Math.hypot(ax, ay, az);
      ac_mag.textContent = aMag.toFixed(2) + ' g';
      ac_axes.textContent = `X: ${ax >= 0 ? '+' : ''}${ax.toFixed(2)} · Y: ${ay >= 0 ? '+' : ''}${ay.toFixed(2)} · Z: ${az >= 0 ? '+' : ''}${az.toFixed(2)}`;
    }
    ld.textContent = d.leads;
    if(d.leads === 'loose'){
      badge.textContent = 'Leads Disconnected';
      badge.className = 'badge loose';
      ld_sub.textContent = 'Attach electrodes to skin';
    } else {
      badge.textContent = 'Signals Connected';
      badge.className = 'badge';
      ld_sub.textContent = 'Normal conduction';
    }
    if(d.ecg && d.ecg.length){
      v_now.textContent = d.ecg[d.ecg.length - 1].toFixed(3) + ' V';
      draw(d.ecg);
    }
  }catch(err){}
  setTimeout(tick, 80);
}
tick();
</script>
</body>
</html>"""


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/data":
            with data_lock:
                body = json.dumps(data).encode("utf-8")
            kind = "application/json"
        else:
            body = PAGE.encode("utf-8")
            kind = "text/html"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


class ReusableThreadingServer(ThreadingHTTPServer):
    allow_reuse_address = True


if __name__ == "__main__":
    t = threading.Thread(target=sensor_loop, daemon=True)
    t.start()
    port = 8000
    print(f"Sensor server active! Open http://pi.local:{port} (or http://<pi-ip>:{port}) on your browser.")
    server = ReusableThreadingServer(("0.0.0.0", port), H)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping server.")
        server.shutdown()
