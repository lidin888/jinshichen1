#!/usr/bin/env bash
# Reset /data/params after EOP_ -> EP_ prefix migration.
# This backs up existing params to a timestamped tarball, then clears the directory.

set -euo pipefail

PARAMS_DIR="/data/params"
BACKUP_DIR="/data"
STAMP="$(date +%Y%m%d_%H%M%S)"
BACKUP_TARBALL="${BACKUP_DIR}/params_backup_${STAMP}.tar.gz"

echo "⚠️  This will remove all params in ${PARAMS_DIR} (EOP_* legacy keys included)."
read -rp "Proceed with backup and wipe? [y/N] " ans
if [[ "${ans,,}" != "y" && "${ans,,}" != "yes" ]]; then
  echo "Aborted."
  exit 1
fi

if [[ ! -d "${PARAMS_DIR}" ]]; then
  echo "Params dir not found: ${PARAMS_DIR}"
  exit 1
fi

echo "Backing up params to ${BACKUP_TARBALL} ..."
tar -C "${BACKUP_DIR}" -czf "${BACKUP_TARBALL}" "$(basename "${PARAMS_DIR}")"
echo "Backup complete."

echo "Wiping ${PARAMS_DIR} ..."
rm -rf "${PARAMS_DIR}"
mkdir -p "${PARAMS_DIR}"
chmod 755 "${PARAMS_DIR}"

echo "Done. New params directory created."
echo "Next steps:"
echo " - Reboot or restart services so new EP_* params populate."
echo " - Verify UI/offroad panels repopulate settings under EP_* keys."
