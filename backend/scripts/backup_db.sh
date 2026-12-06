#!/usr/bin/env bash
# Database backup script for PostgreSQL
set -e

BACKUP_DIR="${BACKUP_DIR:-./backups}"
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
BACKUP_FILE="${BACKUP_DIR}/leadpilot_backup_${TIMESTAMP}.sql.gz"
CONTAINER_NAME="${CONTAINER_NAME:-leadpilot_postgres}"
DB_NAME="${POSTGRES_DB:-leadpilot_db}"
DB_USER="${POSTGRES_USER:-postgres}"

mkdir -p "${BACKUP_DIR}"

echo "[$(date)] Starting backup of ${DB_NAME} from container ${CONTAINER_NAME}..."

docker exec "${CONTAINER_NAME}" pg_dump -U "${DB_USER}" -d "${DB_NAME}" | gzip > "${BACKUP_FILE}"

echo "[$(date)] Backup successfully completed: ${BACKUP_FILE}"
echo "[$(date)] File size: $(du -h "${BACKUP_FILE}" | cut -f1)"

# Keep only the latest 30 backups
find "${BACKUP_DIR}" -name "leadpilot_backup_*.sql.gz" -type f -mtime +30 -delete
echo "[$(date)] Cleaned up backups older than 30 days."
