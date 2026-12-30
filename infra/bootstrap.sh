#!/usr/bin/env bash
set -euo pipefail

export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y docker.io docker-compose-v2 python3-pip python3-venv jq htop nvme-cli sysstat util-linux

systemctl enable --now docker
usermod -aG docker azureuser || true

MOUNT_POINT="/mnt/nvme"
mkdir -p "$MOUNT_POINT"

# নিরাপদভাবে OS ডিস্ক বাদ দিয়ে খালি Local NVMe ডিস্ক শনাক্ত করা
ROOT_SRC=$(findmnt -n -o SOURCE /)
ROOT_DISK=$(lsblk -no PKNAME "$ROOT_SRC" 2>/dev/null | head -n1 || true)
if [ -z "${ROOT_DISK:-}" ]; then
  ROOT_DISK=$(basename "$ROOT_SRC")
fi

CAND=""
while read -r NAME TYPE; do
  if [ "$TYPE" = "disk" ] && [ "$NAME" != "$ROOT_DISK" ] && [[ "$NAME" == nvme* ]]; then
    PARTS=$(lsblk -nr "/dev/$NAME" | wc -l)
    MP=$(lsblk -no MOUNTPOINT "/dev/$NAME" | tr -d '[:space:]')
    if [ "$PARTS" -eq 1 ] && [ -z "${MP:-}" ]; then
      CAND="$NAME"
      break
    fi
  fi
done < <(lsblk -dn -o NAME,TYPE)

if [ -n "${CAND:-}" ]; then
  DEV="/dev/${CAND}"
  if ! blkid "$DEV" >/dev/null 2>&1; then
    mkfs.ext4 -F -m 0 "$DEV"
  fi
  mountpoint -q "$MOUNT_POINT" || mount -o noatime,discard "$DEV" "$MOUNT_POINT"
  echo "Mounted $DEV -> $MOUNT_POINT" > /var/log/nvme-setup.log
else
  echo "No empty separate NVMe found; using OS disk at $MOUNT_POINT" > /var/log/nvme-setup.log
fi

mkdir -p "$MOUNT_POINT/qdrant" "$MOUNT_POINT/pgdata"
chown -R azureuser:azureuser "$MOUNT_POINT/qdrant" || true