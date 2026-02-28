# diskpal
[![CI](https://github.com/FilipeJesus/diskpal/actions/workflows/ci.yml/badge.svg)](https://github.com/FilipeJesus/diskpal/actions/workflows/ci.yml)

Small local GUI to create a Linux partition from free disk space, format it as `ext4`, mount it, and append an `/etc/fstab` entry.

## What it does

- Lists physical disks and existing partitions using `lsblk`.
- Shows free regions from `parted`.
- Creates one new partition in the largest free region.
- Formats new partition as `ext4` with your label.
- Mounts it to your chosen mount point.
- Adds a persistent `UUID=...` entry to `/etc/fstab`.
- Can hide/unhide detected NTFS partitions from udisks-based file managers (COSMIC Files).

## Project layout

- `src/disk_manager/cli.py`: GUI and app entrypoint.
- `src/disk_manager/scripts/disk_manager_helper.sh`: privileged helper actions.
- `tests/`: unit tests.

## Safety defaults

- `Dry-run` is enabled by default.
- Requires explicit click on `Run` for real changes.
- Refuses non-disk targets.
- Refuses mount points that are not absolute paths.
- Refuses tiny free regions (< 1 GiB).
- Avoids duplicate `/etc/fstab` entries by UUID.

## Run (uv)

```bash
cd /home/filipeje/Documents/repos/disk-manager
uv sync
uv run diskpal
```

If `pkexec` is available, the GUI uses it for privileged steps. Otherwise it falls back to `sudo`.

## Manual dry-run helper

```bash
bash src/disk_manager/scripts/disk_manager_helper.sh create-and-mount --disk /dev/sdb --label linuxdata --mountpoint /mnt/linuxdata --dry-run
bash src/disk_manager/scripts/disk_manager_helper.sh hide-ntfs --uuid 660283A0028373B9 --uuid 118FF15C1CA880CB --dry-run
bash src/disk_manager/scripts/disk_manager_helper.sh unhide-ntfs --dry-run
```

## Tests

Run unit tests with:

```bash
cd /home/filipeje/Documents/repos/disk-manager
uv run python -m unittest discover -s tests -v
```

## Lint and coverage

```bash
cd /home/filipeje/Documents/repos/disk-manager
uv sync --extra dev
uv run ruff check src tests
uv run coverage run -m unittest discover -s tests -v
uv run coverage report
```

## Pre-commit hooks

```bash
cd /home/filipeje/Documents/repos/disk-manager
uv sync --extra dev
uv run pre-commit install
uv run pre-commit install --hook-type pre-push
uv run pre-commit run --all-files
```

## Notes

- This tool does not resize existing partitions.
- On MBR (`dos`) disks, creation can fail if all 4 partition slots are already occupied.
- Always verify selected disk before running non-dry-run operations.
- Hide/unhide uses `/etc/udev/rules.d/99-hide-selected-ntfs.rules`.
