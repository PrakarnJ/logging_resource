#!/usr/bin/env python3
"""
log_resource_usage.py — sample CPU / GPU / Memory / Storage % on Ubuntu and
append the reading to a CSV log.

Designed to be run by cron 8x/day at 3-hour intervals:
    0 0,3,6,9,12,15,18,21 * * * /usr/bin/python3 /opt/load-test/log_resource_usage.py

Sample # is derived from the hour (0,3,6,9,12,15,18,21 -> 1..8), so the
script also works for ad-hoc / manual runs.

INSTALLATION (Ubuntu)
---------------------
    sudo apt update
    sudo apt install -y python3 python3-psutil
    # Optional, if you have an NVIDIA GPU:
    # sudo apt install -y nvidia-utils-535     # or whatever driver pkg you use

    sudo mkdir -p /opt/load-test /var/log/load-test
    sudo cp log_resource_usage.py /opt/load-test/
    sudo chmod +x /opt/load-test/log_resource_usage.py

CRON SETUP
----------
    crontab -e
    # add one line:
    0 0,3,6,9,12,15,18,21 * * * /usr/bin/python3 /opt/load-test/log_resource_usage.py

VERIFY
------
    # Force a sample right now:
    /usr/bin/python3 /opt/load-test/log_resource_usage.py --notes "manual test"
    # Then check:
    tail /var/log/load-test/resource_usage.csv
    tail /var/log/load-test/sampler.log
"""

import argparse
import csv
import logging
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

# ----- Defaults (override with CLI args or env vars) ---------------------------
DEFAULT_CSV = os.environ.get(
    "LOADTEST_CSV",
    "/var/log/load-test/resource_usage.csv",
)
DEFAULT_LOG = os.environ.get(
    "LOADTEST_LOG",
    "/var/log/load-test/sampler.log",
)
DEFAULT_DISK = os.environ.get("LOADTEST_DISK", "/")

GIB = 1024 ** 3  # bytes per GiB; reported as "GB" in column headers (matches `df -h` / `free -h`)


# ----- Sampling functions -----------------------------------------------------
def get_cpu_percent() -> float:
    """Average CPU utilisation over a 1-second window."""
    try:
        import psutil
        return round(psutil.cpu_percent(interval=1.0), 1)
    except ImportError:
        # Fallback: read /proc/stat twice
        def _read():
            with open("/proc/stat") as f:
                fields = f.readline().split()
            vals = [int(x) for x in fields[1:8]]
            total = sum(vals)
            idle = vals[3] + vals[4]   # idle + iowait
            return total, idle
        t1, i1 = _read()
        time.sleep(1.0)
        t2, i2 = _read()
        dt, di = t2 - t1, i2 - i1
        if dt == 0:
            return 0.0
        return round((1 - di / dt) * 100, 1)


def get_memory() -> tuple[float, float, float]:
    """Return (percent, used_gb, total_gb)."""
    try:
        import psutil
        m = psutil.virtual_memory()
        return (
            round(m.percent, 1),
            round(m.used / GIB, 2),
            round(m.total / GIB, 2),
        )
    except ImportError:
        info = {}
        with open("/proc/meminfo") as f:
            for line in f:
                key, _, rest = line.partition(":")
                info[key] = int(rest.strip().split()[0])  # kB
        total_kb = info["MemTotal"]
        avail_kb = info.get("MemAvailable", info["MemFree"])
        used_kb = total_kb - avail_kb
        return (
            round(100 * used_kb / total_kb, 1),
            round(used_kb * 1024 / GIB, 2),
            round(total_kb * 1024 / GIB, 2),
        )


def get_gpu_percent() -> float:
    """Average GPU utilisation across all NVIDIA GPUs. Returns 0.0 if no NVIDIA GPU."""
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=utilization.gpu",
             "--format=csv,noheader,nounits"],
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        values = [int(x.strip()) for x in out.decode().splitlines() if x.strip()]
        if values:
            return round(sum(values) / len(values), 1)
    except (FileNotFoundError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        pass
    return 0.0


def get_storage(mount: str) -> tuple[float, float, float]:
    """Return (percent, used_gb, total_gb) for the given mount."""
    total, used, _free = shutil.disk_usage(mount)
    return (
        round(100 * used / total, 1),
        round(used / GIB, 2),
        round(total / GIB, 2),
    )


def derive_sample_number(now: datetime) -> int:
    """Map the current hour (0,3,6,...,21) to a 1..8 sample index."""
    return now.hour // 3 + 1


# ----- Output writers ---------------------------------------------------------
def append_csv(csv_path: str, sample: dict) -> None:
    p = Path(csv_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    is_new = not p.exists()
    with open(p, "a", newline="") as f:
        w = csv.writer(f)
        if is_new:
            w.writerow([
                "Date", "Sample #", "Sample Time",
                "CPU %", "GPU %",
                "Memory %", "Memory Used GB", "Memory Total GB",
                "Storage %", "Storage Used GB", "Storage Total GB",
                "Notes",
            ])
        w.writerow([
            sample["date"].isoformat(),
            sample["sample_num"],
            sample["sample_time"].strftime("%H:%M"),
            sample["cpu"], sample["gpu"],
            sample["mem"], sample["mem_used_gb"], sample["mem_total_gb"],
            sample["sto"], sample["sto_used_gb"], sample["sto_total_gb"],
            sample.get("notes", ""),
        ])


# ----- Main -------------------------------------------------------------------
def setup_logging(log_path: str) -> None:
    p = Path(log_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[logging.FileHandler(p), logging.StreamHandler(sys.stdout)],
    )


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--csv", default=DEFAULT_CSV,
                    help=f"Path to CSV log (default: {DEFAULT_CSV})")
    ap.add_argument("--log", default=DEFAULT_LOG,
                    help=f"Path to log file (default: {DEFAULT_LOG})")
    ap.add_argument("--disk", default=DEFAULT_DISK,
                    help=f"Disk mount to probe (default: {DEFAULT_DISK})")
    ap.add_argument("--notes", default="",
                    help="Optional notes string written into the sample row")
    args = ap.parse_args()

    setup_logging(args.log)

    now = datetime.now()
    try:
        mem_pct, mem_used_gb, mem_total_gb = get_memory()
        sto_pct, sto_used_gb, sto_total_gb = get_storage(args.disk)
        sample = {
            "date":          now.date(),
            "sample_num":    derive_sample_number(now),
            "sample_time":   now.time().replace(second=0, microsecond=0),
            "cpu":           get_cpu_percent(),
            "gpu":           get_gpu_percent(),
            "mem":           mem_pct,
            "mem_used_gb":   mem_used_gb,
            "mem_total_gb":  mem_total_gb,
            "sto":           sto_pct,
            "sto_used_gb":   sto_used_gb,
            "sto_total_gb":  sto_total_gb,
            "notes":         args.notes,
        }
    except Exception:
        logging.exception("Failed to collect sample")
        return 1

    logging.info(
        "Sample %s #%d @ %s — CPU=%.1f GPU=%.1f "
        "MEM=%.1f%% (%.2f/%.2f GB) STO=%.1f%% (%.2f/%.2f GB)",
        sample["date"], sample["sample_num"],
        sample["sample_time"].strftime("%H:%M"),
        sample["cpu"], sample["gpu"],
        sample["mem"], sample["mem_used_gb"], sample["mem_total_gb"],
        sample["sto"], sample["sto_used_gb"], sample["sto_total_gb"],
    )

    try:
        append_csv(args.csv, sample)
        logging.info("CSV appended: %s", args.csv)
    except Exception:
        logging.exception("CSV write failed")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
