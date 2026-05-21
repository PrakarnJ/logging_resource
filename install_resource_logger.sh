#!/usr/bin/env bash
#
# install_resource_logger.sh — set up the resource-usage sampler as a cron job
# on Ubuntu. Idempotent: safe to re-run.
#
# Usage:
#   sudo ./install_resource_logger.sh
#
# Layout it creates:
#   /opt/load-test/log_resource_usage.py
#   /var/log/load-test/sampler.log
#   /var/log/load-test/resource_usage.csv
#   /var/log/load-test/cron.log
#   /etc/cron.d/load-test-resource-logger
#
# Uninstall:
#   sudo rm /etc/cron.d/load-test-resource-logger
#   sudo rm -rf /opt/load-test /var/log/load-test

set -euo pipefail

INSTALL_DIR=/opt/load-test
LOG_DIR=/var/log/load-test
CRON_FILE=/etc/cron.d/load-test-resource-logger
SCRIPT_NAME=log_resource_usage.py

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

green()  { printf '\033[32m%s\033[0m\n' "$*"; }
yellow() { printf '\033[33m%s\033[0m\n' "$*"; }
red()    { printf '\033[31m%s\033[0m\n' "$*" >&2; }
step()   { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }

# --- preflight ----------------------------------------------------------------
if [[ $EUID -ne 0 ]]; then
    red "Must run as root: sudo $0"
    exit 1
fi

if [[ ! -f "$SRC_DIR/$SCRIPT_NAME" ]]; then
    red "Cannot find $SCRIPT_NAME next to this installer (looked in $SRC_DIR)"
    exit 1
fi

# --- 1. OS packages -----------------------------------------------------------
step "Installing OS packages (python3, python3-psutil)"
# Using apt packages avoids PEP 668 / externally-managed-environment headaches
# on Ubuntu 23.04+.
apt-get update -qq
apt-get install -y --no-install-recommends \
    python3 python3-psutil

if ! command -v nvidia-smi >/dev/null 2>&1; then
    yellow "Note: nvidia-smi not found — GPU readings will return 0."
    yellow "      Install NVIDIA drivers (e.g. 'sudo ubuntu-drivers autoinstall')"
    yellow "      if you want real GPU monitoring."
fi

# --- 2. directories -----------------------------------------------------------
step "Creating $INSTALL_DIR and $LOG_DIR"
mkdir -p "$INSTALL_DIR" "$LOG_DIR"
chmod 755 "$INSTALL_DIR" "$LOG_DIR"

# --- 3. install the sampler script -------------------------------------------
step "Installing $SCRIPT_NAME"
install -m 0755 "$SRC_DIR/$SCRIPT_NAME" "$INSTALL_DIR/$SCRIPT_NAME"
green "  $INSTALL_DIR/$SCRIPT_NAME"

# --- 4. install cron entry ---------------------------------------------------
step "Installing system cron entry -> $CRON_FILE"
cat > "$CRON_FILE" <<EOF
# Load test resource usage sampler — fires 8x/day at 3-hour intervals.
# Managed by install_resource_logger.sh — edit with care.
SHELL=/bin/bash
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
0 0,3,6,9,12,15,18,21 * * * root /usr/bin/python3 $INSTALL_DIR/$SCRIPT_NAME >> $LOG_DIR/cron.log 2>&1
EOF
chmod 644 "$CRON_FILE"
green "  $CRON_FILE"

# Some minimal distros disable system cron drop-ins; make sure cron is running
if systemctl list-unit-files cron.service &>/dev/null; then
    systemctl enable --now cron.service >/dev/null 2>&1 || true
fi

# --- 5. smoke test ------------------------------------------------------------
step "Running a verification sample"
if /usr/bin/python3 "$INSTALL_DIR/$SCRIPT_NAME" --notes "install verification"; then
    green "Verification sample written."
else
    red "Verification sample failed — see $LOG_DIR/sampler.log"
    exit 1
fi

# --- 6. summary ---------------------------------------------------------------
echo
green "✔ Installation complete."
cat <<EOF

  Script           $INSTALL_DIR/$SCRIPT_NAME
  CSV log          $LOG_DIR/resource_usage.csv
  Sampler log      $LOG_DIR/sampler.log
  Cron stdout/err  $LOG_DIR/cron.log
  Cron file        $CRON_FILE

  Schedule: 00:00, 03:00, 06:00, 09:00, 12:00, 15:00, 18:00, 21:00 daily.

  Manual run:      sudo /usr/bin/python3 $INSTALL_DIR/$SCRIPT_NAME --notes "..."
  Tail csv:        tail -f $LOG_DIR/resource_usage.csv
  Tail log:        tail -f $LOG_DIR/sampler.log
  Uninstall:       sudo rm $CRON_FILE && sudo rm -rf $INSTALL_DIR $LOG_DIR
EOF
