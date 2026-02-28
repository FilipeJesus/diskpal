#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Usage:
  disk_manager_helper.sh create-and-mount --disk /dev/sdX --label linuxdata --mountpoint /mnt/linuxdata [--dry-run]
  disk_manager_helper.sh hide-ntfs --uuid UUID [--uuid UUID ...] [--dry-run]
  disk_manager_helper.sh unhide-ntfs [--dry-run]
EOF
}

err() {
  echo "ERROR: $*" >&2
  exit 1
}

log() {
  echo "$*"
}

RULE_FILE="/etc/udev/rules.d/99-hide-selected-ntfs.rules"

require_cmd() {
  command -v "$1" >/dev/null 2>&1 || err "Required command not found: $1"
}

largest_free_region() {
  local disk="$1"
  # Output: start end size (bytes)
  parted -m -s "$disk" unit B print free | awk -F: '
    $1=="" && $5=="free;" {
      gsub("B", "", $2); gsub("B", "", $3); gsub("B", "", $4);
      if ($4+0 > max+0) { max=$4; s=$2; e=$3; z=$4 }
    }
    END {
      if (max+0 > 0) { printf "%s %s %s\n", s, e, z }
    }
  '
}

next_part_num() {
  local disk="$1"
  lsblk -nr -o PATH "$disk" | awk -v d="$disk" '
    $1 ~ "^" d "p?[0-9]+$" {
      n=$1
      sub("^" d "p?", "", n)
      if ((n+0) > max) max=n+0
    }
    END { print max+1 }
  '
}

part_path() {
  local disk="$1"
  local num="$2"
  if [[ "$disk" =~ [0-9]$ ]]; then
    echo "${disk}p${num}"
  else
    echo "${disk}${num}"
  fi
}

is_root() {
  [[ "${EUID:-$(id -u)}" -eq 0 ]]
}

append_fstab_once() {
  local uuid="$1"
  local mp="$2"
  local line="UUID=${uuid} ${mp} ext4 defaults,nofail 0 2"

  if grep -Eq "^[#[:space:]]*UUID=${uuid}[[:space:]]" /etc/fstab; then
    log "fstab already has UUID ${uuid}; skipping append"
    return
  fi
  if grep -Eq "^[^#].*[[:space:]]${mp}[[:space:]]" /etc/fstab; then
    err "Mountpoint ${mp} already exists in /etc/fstab"
  fi

  echo "$line" >> /etc/fstab
  log "Appended to /etc/fstab: $line"
}

reload_udev() {
  udevadm control --reload-rules
  udevadm trigger --subsystem-match=block
}

validate_uuid() {
  local uuid="$1"
  [[ "$uuid" =~ ^[A-Za-z0-9-]+$ ]] || err "Invalid UUID format: $uuid"
}

handle_hide_ntfs() {
  local dry_run=0
  local -a uuids=()

  while [[ $# -gt 0 ]]; do
    case "$1" in
      --uuid)
        [[ $# -ge 2 ]] || err "--uuid requires a value"
        validate_uuid "$2"
        uuids+=("$2")
        shift 2
        ;;
      --dry-run)
        dry_run=1
        shift
        ;;
      *)
        err "Unknown option for hide-ntfs: $1"
        ;;
    esac
  done

  [[ ${#uuids[@]} -gt 0 ]] || err "hide-ntfs requires at least one --uuid"

  log "Rule file: $RULE_FILE"
  log "UUIDs to hide: ${uuids[*]}"

  if (( dry_run == 1 )); then
    log "Command: write udev rule file with ${#uuids[@]} UUID entries"
    log "Command: udevadm control --reload-rules"
    log "Command: udevadm trigger --subsystem-match=block"
    log "Dry-run mode enabled. No changes were made."
    exit 0
  fi

  is_root || err "This action requires root (run via pkexec/sudo)"

  {
    echo "# Hide selected NTFS partitions from udisks-based file managers."
    for uuid in "${uuids[@]}"; do
      echo "ENV{ID_FS_UUID}==\"${uuid}\", ENV{UDISKS_IGNORE}=\"1\""
    done
  } > "$RULE_FILE"

  reload_udev
  log "Success: wrote $RULE_FILE and reloaded udev rules"
}

handle_unhide_ntfs() {
  local dry_run=0
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --dry-run)
        dry_run=1
        shift
        ;;
      *)
        err "Unknown option for unhide-ntfs: $1"
        ;;
    esac
  done

  log "Rule file: $RULE_FILE"
  if (( dry_run == 1 )); then
    log "Command: rm -f $RULE_FILE"
    log "Command: udevadm control --reload-rules"
    log "Command: udevadm trigger --subsystem-match=block"
    log "Dry-run mode enabled. No changes were made."
    exit 0
  fi

  is_root || err "This action requires root (run via pkexec/sudo)"
  rm -f "$RULE_FILE"
  reload_udev
  log "Success: removed $RULE_FILE and reloaded udev rules"
}

main() {
  require_cmd lsblk
  require_cmd parted
  require_cmd partprobe
  require_cmd mkfs.ext4
  require_cmd blkid
  require_cmd mount
  require_cmd udevadm

  [[ $# -ge 1 ]] || { usage; exit 1; }
  local action="$1"
  shift

  case "$action" in
    create-and-mount)
      ;;
    hide-ntfs)
      handle_hide_ntfs "$@"
      exit 0
      ;;
    unhide-ntfs)
      handle_unhide_ntfs "$@"
      exit 0
      ;;
    *)
      usage
      exit 1
      ;;
  esac

  local disk=""
  local label="linuxdata"
  local mountpoint="/mnt/linuxdata"
  local dry_run=0

  while [[ $# -gt 0 ]]; do
    case "$1" in
      --disk)
        disk="$2"
        shift 2
        ;;
      --label)
        label="$2"
        shift 2
        ;;
      --mountpoint)
        mountpoint="$2"
        shift 2
        ;;
      --dry-run)
        dry_run=1
        shift
        ;;
      *)
        err "Unknown option: $1"
        ;;
    esac
  done

  [[ -n "$disk" ]] || err "--disk is required"
  [[ "$mountpoint" == /* ]] || err "--mountpoint must be an absolute path"
  [[ -b "$disk" ]] || err "Disk device not found: $disk"

  local dtype
  dtype=$(lsblk -dn -o TYPE "$disk" | tr -d '[:space:]')
  [[ "$dtype" == "disk" ]] || err "$disk is not a disk device"

  local pttype
  pttype=$(lsblk -dn -o PTTYPE "$disk" | tr -d '[:space:]')
  [[ -n "$pttype" ]] || err "Could not determine partition table type for $disk"

  read -r start end size < <(largest_free_region "$disk" || true)
  [[ -n "${size:-}" ]] || err "No free region found on $disk"

  # Ignore tiny alignment gaps. Require at least 1 GiB.
  if (( size < 1073741824 )); then
    err "Largest free region is too small: ${size} bytes"
  fi

  local new_num
  new_num=$(next_part_num "$disk")

  if [[ "$pttype" == "dos" ]] && (( new_num > 4 )); then
    err "MBR disk already has 4 partition slots used"
  fi

  local new_part
  new_part=$(part_path "$disk" "$new_num")

  log "Disk: $disk"
  log "Partition table: $pttype"
  log "Largest free region: start=$start end=$end size=$size"
  log "Planned new partition: $new_part"
  log "Label: $label"
  log "Mountpoint: $mountpoint"

  log "Command: parted -s $disk unit B mkpart primary ext4 ${start} ${end}"
  log "Command: partprobe $disk"
  log "Command: mkfs.ext4 -L $label $new_part"
  log "Command: mkdir -p $mountpoint"
  log "Command: mount $new_part $mountpoint"

  if (( dry_run == 1 )); then
    log "Dry-run mode enabled. No changes were made."
    exit 0
  fi

  is_root || err "This action requires root (run via pkexec/sudo)"

  parted -s "$disk" unit B mkpart primary ext4 "${start}" "${end}"
  partprobe "$disk"

  # Wait briefly for udev to expose the new partition node.
  for _ in {1..20}; do
    if [[ -b "$new_part" ]]; then
      break
    fi
    sleep 0.2
  done
  [[ -b "$new_part" ]] || err "New partition node not found: $new_part"

  mkfs.ext4 -L "$label" "$new_part"
  mkdir -p "$mountpoint"
  mount "$new_part" "$mountpoint"

  local uuid
  uuid=$(blkid -s UUID -o value "$new_part")
  [[ -n "$uuid" ]] || err "Unable to read UUID from $new_part"

  append_fstab_once "$uuid" "$mountpoint"

  log "Success: created $new_part, mounted at $mountpoint, and updated /etc/fstab"
}

main "$@"
