# Load-Test Resource Usage Sampler

A small Ubuntu utility that samples **CPU / GPU / Memory / Storage** usage 8 times a day and appends each reading to a CSV log.

## Files

| File | Purpose |
|---|---|
| `log_resource_usage.py` | The sampler. Collects one reading and appends it to the CSV. |
| `install_resource_logger.sh` | Idempotent root installer — drops the script into `/opt/load-test`, installs deps, registers a system cron entry. |

## What it collects

| Metric | Source | Fallback |
|---|---|---|
| CPU % | `psutil.cpu_percent(interval=1.0)` | `/proc/stat` delta |
| GPU % | `nvidia-smi --query-gpu=utilization.gpu` (averaged across GPUs) | returns `0.0` if `nvidia-smi` missing |
| Memory %, Used GB, Total GB | `psutil.virtual_memory()` | `/proc/meminfo` |
| Storage %, Used GB, Total GB | `shutil.disk_usage(mount)` | — |

GB values use 1024³-byte units (GiB), matching `df -h` / `free -h`. Total GB is logged on every row even though it rarely changes — it makes the percentages interpretable when reviewing the CSV across hosts or over time.

Sample number (1–8) is derived from the hour: `hour // 3 + 1`. So the cron schedule (`0,3,6,9,12,15,18,21`) and the sample-index column are coupled.

## Installation

```bash
sudo ./install_resource_logger.sh
```

The installer:

1. Installs `python3-psutil` via `apt` (deliberately avoids `pip` to side-step PEP 668 on Ubuntu 23.04+).
2. Creates `/opt/load-test/` and `/var/log/load-test/`.
3. Copies `log_resource_usage.py` to `/opt/load-test/`.
4. Writes `/etc/cron.d/load-test-resource-logger` with the 8×/day schedule.
5. Runs one verification sample.

### Manual install (if you don't want to use the installer)

```bash
sudo apt update
sudo apt install -y python3 python3-psutil
sudo mkdir -p /opt/load-test /var/log/load-test
sudo cp log_resource_usage.py /opt/load-test/
sudo chmod +x /opt/load-test/log_resource_usage.py

sudo crontab -e
# add:
0 0,3,6,9,12,15,18,21 * * * /usr/bin/python3 /opt/load-test/log_resource_usage.py
```

## Output

| Path | Role |
|---|---|
| `/var/log/load-test/resource_usage.csv` | Append-only CSV. Header written on first run. |
| `/var/log/load-test/sampler.log` | Per-run log (INFO level). |
| `/var/log/load-test/cron.log` | stdout/stderr from cron. |

## Usage

```bash
# Default run — used by cron
sudo /usr/bin/python3 /opt/load-test/log_resource_usage.py

# Ad-hoc sample with a note
sudo /usr/bin/python3 /opt/load-test/log_resource_usage.py --notes "manual test"

# Probe a different mount
sudo /usr/bin/python3 /opt/load-test/log_resource_usage.py --disk /data
```

### CLI flags

| Flag | Default | Env var |
|---|---|---|
| `--csv` | `/var/log/load-test/resource_usage.csv` | `LOADTEST_CSV` |
| `--log` | `/var/log/load-test/sampler.log` | `LOADTEST_LOG` |
| `--disk` | `/` | `LOADTEST_DISK` |
| `--notes` | `""` | — |

## Verifying it works

```bash
# Force a sample now:
sudo /usr/bin/python3 /opt/load-test/log_resource_usage.py --notes "verify"

# Inspect outputs:
tail /var/log/load-test/resource_usage.csv
tail /var/log/load-test/sampler.log
```

## Uninstall

```bash
sudo rm /etc/cron.d/load-test-resource-logger
sudo rm -rf /opt/load-test /var/log/load-test
```

## Notes

- **No NVIDIA GPU?** GPU readings will be `0.0`. The installer prints a hint about `ubuntu-drivers autoinstall` if `nvidia-smi` is missing.
- **Schedule and slot index are coupled.** If you change the cron schedule away from 3-hour intervals, also revisit `derive_sample_number` in `log_resource_usage.py`.
