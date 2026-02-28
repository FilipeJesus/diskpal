#!/usr/bin/env python3
import json
import os
import shlex
import subprocess

try:
    import tkinter as tk
    from tkinter import messagebox, ttk
except Exception:  # pragma: no cover - handled at runtime in main()
    tk = None
    messagebox = None
    ttk = None


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def lsblk_json():
    res = run(
        [
            "lsblk",
            "--json",
            "-b",
            "-o",
            "NAME,PATH,SIZE,TYPE,FSTYPE,LABEL,UUID,MODEL,PTTYPE,MOUNTPOINTS",
        ]
    )
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or "lsblk failed")
    return json.loads(res.stdout)


def fmt_bytes(n):
    units = ["B", "KiB", "MiB", "GiB", "TiB", "PiB"]
    n = float(n)
    for unit in units:
        if n < 1024 or unit == units[-1]:
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024.0
    return f"{int(n)} B"


def parse_free_regions(device):
    # parted output with machine format; free rows have an empty index field.
    res = run(["parted", "-m", "-s", device, "unit", "B", "print", "free"])
    if res.returncode != 0:
        return [], res.stderr.strip() or "parted failed"

    regions = []
    for raw in res.stdout.splitlines():
        line = raw.strip()
        if not line or line in {"BYT;"}:
            continue
        if line.startswith("/dev/"):
            continue
        if not line.endswith(";"):
            continue
        parts = line[:-1].split(":")
        if len(parts) < 5:
            continue
        # free row format: :START:END:SIZE:free;
        if parts[0] == "" and parts[4] == "free":
            try:
                start_b = int(parts[1].rstrip("B"))
                end_b = int(parts[2].rstrip("B"))
                size_b = int(parts[3].rstrip("B"))
                regions.append((start_b, end_b, size_b))
            except ValueError:
                continue
    return regions, ""


def helper_script_path():
    helper = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "scripts", "disk_manager_helper.sh"
    )
    if not os.path.exists(helper):
        raise RuntimeError(f"Helper script missing: {helper}")
    return helper


class App:
    def __init__(self, root):
        self.root = root
        self.root.title("Diskpal")
        self.root.geometry("980x680")

        self.devices = {}

        top = ttk.Frame(root, padding=10)
        top.pack(fill=tk.X)

        ttk.Label(top, text="Disk:").pack(side=tk.LEFT)
        self.disk_combo = ttk.Combobox(top, state="readonly", width=60)
        self.disk_combo.pack(side=tk.LEFT, padx=8)
        self.disk_combo.bind("<<ComboboxSelected>>", lambda _e: self.on_select_disk())

        ttk.Button(top, text="Refresh", command=self.refresh).pack(side=tk.LEFT, padx=8)

        opts = ttk.Frame(root, padding=(10, 0, 10, 0))
        opts.pack(fill=tk.X)

        ttk.Label(opts, text="Label:").grid(row=0, column=0, sticky="w")
        self.label_var = tk.StringVar(value="linuxdata")
        ttk.Entry(opts, textvariable=self.label_var, width=20).grid(
            row=0, column=1, sticky="w", padx=6
        )

        ttk.Label(opts, text="Mount point:").grid(row=0, column=2, sticky="w", padx=(18, 0))
        self.mount_var = tk.StringVar(value="/mnt/linuxdata")
        ttk.Entry(opts, textvariable=self.mount_var, width=28).grid(
            row=0, column=3, sticky="w", padx=6
        )

        self.dry_run_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(opts, text="Dry-run (recommended first)", variable=self.dry_run_var).grid(
            row=0, column=4, sticky="w", padx=(18, 0)
        )

        actions = ttk.Frame(root, padding=10)
        actions.pack(fill=tk.X)
        ttk.Button(actions, text="Show Plan", command=self.show_plan).pack(side=tk.LEFT)
        ttk.Button(actions, text="Run", command=self.run_action).pack(side=tk.LEFT, padx=8)
        ttk.Button(
            actions, text="Copy Output", command=lambda: self.copy_from_text(self.output_text)
        ).pack(side=tk.LEFT, padx=8)
        ttk.Separator(actions, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=10)
        ttk.Button(actions, text="Hide NTFS In Files", command=self.hide_ntfs_action).pack(
            side=tk.LEFT
        )
        ttk.Button(actions, text="Unhide NTFS", command=self.unhide_ntfs_action).pack(
            side=tk.LEFT, padx=8
        )

        body = ttk.Panedwindow(root, orient=tk.HORIZONTAL)
        body.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        left = ttk.Frame(body)
        right = ttk.Frame(body)
        body.add(left, weight=1)
        body.add(right, weight=2)

        ttk.Label(left, text="Partitions on selected disk:").pack(anchor="w")
        self.partitions_text = tk.Text(left, height=20, wrap="none")
        self.partitions_text.pack(fill=tk.BOTH, expand=True)
        self.enable_copy_support(self.partitions_text)

        ttk.Label(right, text="Plan / Output:").pack(anchor="w")
        self.output_text = tk.Text(right, wrap="word")
        self.output_text.pack(fill=tk.BOTH, expand=True)
        self.enable_copy_support(self.output_text)

        self.refresh()

    def append_output(self, msg):
        self.output_text.insert(tk.END, msg + "\n")
        self.output_text.see(tk.END)

    def copy_from_text(self, widget):
        try:
            text = widget.selection_get()
        except tk.TclError:
            text = widget.get("1.0", tk.END)
        self.root.clipboard_clear()
        self.root.clipboard_append(text)

    def enable_copy_support(self, widget):
        widget.bind("<Control-c>", lambda _e: self.copy_from_text(widget))
        widget.bind("<Control-a>", lambda _e: (widget.tag_add(tk.SEL, "1.0", tk.END), "break"))

        menu = tk.Menu(widget, tearoff=0)
        menu.add_command(label="Copy", command=lambda: self.copy_from_text(widget))
        menu.add_command(label="Select All", command=lambda: widget.tag_add(tk.SEL, "1.0", tk.END))

        def show_menu(event):
            menu.tk_popup(event.x_root, event.y_root)

        widget.bind("<Button-3>", show_menu)

    def selected_disk(self):
        name = self.disk_combo.get()
        return self.devices.get(name)

    def refresh(self):
        self.output_text.delete("1.0", tk.END)
        self.partitions_text.delete("1.0", tk.END)
        self.devices = {}
        try:
            data = lsblk_json()
        except Exception as exc:
            messagebox.showerror("Error", str(exc))
            return

        display = []
        for node in data.get("blockdevices", []):
            if node.get("type") != "disk":
                continue
            path = node.get("path")
            if not path or path.startswith("/dev/loop") or path.startswith("/dev/zram"):
                continue
            size = int(node.get("size", 0))
            model = (node.get("model") or "").strip()
            label = f"{path} ({fmt_bytes(size)}) {model}".strip()
            self.devices[label] = node
            display.append(label)

        self.disk_combo["values"] = display
        if display:
            self.disk_combo.current(0)
            self.on_select_disk()

    def on_select_disk(self):
        self.partitions_text.delete("1.0", tk.END)
        disk = self.selected_disk()
        if not disk:
            return

        self.partitions_text.insert(tk.END, f"Disk: {disk.get('path')}\n")
        self.partitions_text.insert(tk.END, f"Size: {fmt_bytes(int(disk.get('size', 0)))}\n")
        self.partitions_text.insert(tk.END, f"PTTYPE: {disk.get('pttype') or 'unknown'}\n\n")

        children = disk.get("children") or []
        if not children:
            self.partitions_text.insert(tk.END, "(No partitions)\n")
        for part in children:
            mp = ", ".join([m for m in (part.get("mountpoints") or []) if m])
            self.partitions_text.insert(
                tk.END,
                (
                    f"- {part.get('path')} | {fmt_bytes(int(part.get('size', 0)))}"
                    f" | {part.get('fstype') or 'no-fs'}"
                    f" | label={part.get('label') or '-'}"
                    f" | mounts={mp or '-'}\n"
                ),
            )

        regions, err = parse_free_regions(disk.get("path"))
        self.partitions_text.insert(tk.END, "\nFree regions:\n")
        if err:
            self.partitions_text.insert(tk.END, f"- Could not inspect free space: {err}\n")
        elif not regions:
            self.partitions_text.insert(tk.END, "- None\n")
        else:
            for start, end, size in sorted(regions, key=lambda t: t[2], reverse=True):
                self.partitions_text.insert(
                    tk.END,
                    f"- {fmt_bytes(size)} (start={start} end={end})\n",
                )

    def build_helper_cmd(self, dry_run):
        disk = self.selected_disk()
        if not disk:
            raise RuntimeError("No disk selected")

        disk_path = disk.get("path")
        label = self.label_var.get().strip() or "linuxdata"
        mountpoint = self.mount_var.get().strip()
        if not mountpoint.startswith("/"):
            raise RuntimeError("Mount point must be an absolute path")

        helper = helper_script_path()
        cmd = [
            "bash",
            helper,
            "create-and-mount",
            "--disk",
            disk_path,
            "--label",
            label,
            "--mountpoint",
            mountpoint,
        ]
        if dry_run:
            cmd.append("--dry-run")
        return cmd

    def collect_ntfs_partitions(self):
        try:
            data = lsblk_json()
        except Exception as exc:
            raise RuntimeError(str(exc))

        rows = []
        for disk in data.get("blockdevices", []):
            for part in disk.get("children") or []:
                if part.get("fstype") != "ntfs":
                    continue
                rows.append(
                    {
                        "path": part.get("path"),
                        "uuid": part.get("uuid"),
                        "label": part.get("label") or "-",
                        "size": int(part.get("size", 0)),
                        "mounts": [m for m in (part.get("mountpoints") or []) if m],
                    }
                )
        return rows

    def run_privileged_cmd(self, cmd):
        if self.dry_run_var.get():
            return run(cmd)
        if shutil_which("pkexec"):
            return run(["pkexec"] + cmd)
        return run(["sudo"] + cmd)

    def hide_ntfs_action(self):
        self.output_text.delete("1.0", tk.END)
        self.append_output("Collecting NTFS partitions...")
        try:
            parts = self.collect_ntfs_partitions()
        except Exception as exc:
            messagebox.showerror("Error", str(exc))
            return

        if not parts:
            messagebox.showinfo("Nothing to hide", "No NTFS partitions were found.")
            return

        uuids = []
        self.append_output("NTFS partitions:")
        for part in parts:
            self.append_output(
                f"- {part['path']} | {fmt_bytes(part['size'])} | label={part['label']} | "
                f"uuid={part['uuid'] or 'missing'} | mounts={', '.join(part['mounts']) or '-'}"
            )
            if part["uuid"]:
                uuids.append(part["uuid"])

        if not uuids:
            messagebox.showerror("Error", "No UUIDs found for NTFS partitions.")
            return

        helper = helper_script_path()
        cmd = ["bash", helper, "hide-ntfs"]
        for uuid in sorted(set(uuids)):
            cmd.extend(["--uuid", uuid])
        if self.dry_run_var.get():
            cmd.append("--dry-run")

        self.append_output("")
        self.append_output("Executing hide rule action...")
        res = self.run_privileged_cmd(cmd)
        if res.stdout.strip():
            self.append_output(res.stdout.strip())
        if res.stderr.strip():
            self.append_output(res.stderr.strip())

        if res.returncode != 0:
            messagebox.showerror("Hide NTFS failed", "See output pane for details.")
            return
        messagebox.showinfo("Success", "NTFS hide rule applied. Restart Files app if needed.")
        self.refresh()

    def unhide_ntfs_action(self):
        self.output_text.delete("1.0", tk.END)
        helper = helper_script_path()
        cmd = ["bash", helper, "unhide-ntfs"]
        if self.dry_run_var.get():
            cmd.append("--dry-run")

        self.append_output("Executing unhide rule action...")
        res = self.run_privileged_cmd(cmd)
        if res.stdout.strip():
            self.append_output(res.stdout.strip())
        if res.stderr.strip():
            self.append_output(res.stderr.strip())

        if res.returncode != 0:
            messagebox.showerror("Unhide NTFS failed", "See output pane for details.")
            return
        messagebox.showinfo("Success", "NTFS hide rule removed. Restart Files app if needed.")
        self.refresh()

    def show_plan(self):
        self.output_text.delete("1.0", tk.END)
        try:
            cmd = self.build_helper_cmd(True)
        except Exception as exc:
            messagebox.showerror("Error", str(exc))
            return
        self.append_output("Planned helper invocation:")
        self.append_output("  " + " ".join(shlex.quote(x) for x in cmd))
        self.append_output("")
        if not self.dry_run_var.get():
            self.append_output("Apply mode is ON. Run will use pkexec (or sudo fallback).")
            self.append_output("")
        disk = self.selected_disk()
        disk_path = disk.get("path") if disk else "/dev/sdX"
        label = self.label_var.get().strip() or "linuxdata"
        mountpoint = self.mount_var.get().strip() or "/mnt/linuxdata"
        self.append_output("Internal commands (planned sequence):")
        self.append_output(f"  parted -s {disk_path} unit B mkpart primary ext4 <START> <END>")
        self.append_output(f"  partprobe {disk_path}")
        self.append_output(f"  mkfs.ext4 -L {label} <NEW_PARTITION>")
        self.append_output(f"  mkdir -p {mountpoint}")
        self.append_output(f"  mount <NEW_PARTITION> {mountpoint}")
        self.append_output("  blkid -s UUID -o value <NEW_PARTITION>")
        self.append_output(
            f"  append to /etc/fstab: UUID=<UUID> {mountpoint} ext4 defaults,nofail 0 2"
        )
        self.append_output("")
        self.append_output(
            "Note: detailed free-space values are resolved during Run with elevated privileges."
        )

    def run_action(self):
        try:
            cmd = self.build_helper_cmd(self.dry_run_var.get())
        except Exception as exc:
            messagebox.showerror("Error", str(exc))
            return

        self.output_text.delete("1.0", tk.END)
        self.append_output("Executing...")

        res = self.run_privileged_cmd(cmd)
        if res.stdout.strip():
            self.append_output(res.stdout.strip())
        if res.stderr.strip():
            self.append_output(res.stderr.strip())

        if res.returncode != 0:
            if self.dry_run_var.get():
                messagebox.showerror("Dry-run failed", "See output pane for details.")
            else:
                messagebox.showerror("Operation failed", "See output pane for details.")
            return

        if self.dry_run_var.get():
            messagebox.showinfo(
                "Dry-run complete", "Dry-run succeeded. Review output and disable dry-run to apply."
            )
        else:
            messagebox.showinfo(
                "Success", "Partition created, formatted, mounted, and fstab updated."
            )
        self.refresh()


def shutil_which(name):
    from shutil import which

    return which(name)


def main():
    if tk is None or ttk is None:
        raise RuntimeError("tkinter is not available. Install Tk and retry.")
    root = tk.Tk()
    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
