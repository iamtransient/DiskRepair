"""
Disk Repair Tool for Windows
=============================
A GUI utility that wraps Windows' built-in diagnostic and repair tools:
  - CHKDSK (file system errors, bad sectors)
  - SFC (System File Checker)
  - DISM (Windows image / component store repair)
  - S.M.A.R.T. drive health status (via PowerShell)

This tool does NOT bypass Windows security or write raw disk sectors itself —
it is a convenient front-end for the same trusted commands you'd otherwise
run manually in an elevated Command Prompt / PowerShell window. You can open
this file in a text editor at any time to see exactly what it does.

Requirements:
  - Windows 10/11
  - Python 3.8+ (download from python.org if you don't have it)
  - Must be run as Administrator (the tool will prompt to relaunch itself
    elevated if it isn't)

Usage:
  1. Save this file as DiskRepairTool.py
  2. Double-click it, or run:  python DiskRepairTool.py
  3. Approve the UAC prompt (admin rights are required for disk repair)
  4. Pick a drive, pick an action, watch the output panel

Packaging as a standalone .exe (optional):
  pip install pyinstaller
  pyinstaller --onefile --noconsole --uac-admin DiskRepairTool.py
  (the --uac-admin flag embeds an admin-required manifest so Windows
   prompts for elevation automatically, without needing the relaunch code)
"""

import sys
import os
import ctypes
import subprocess
import threading
import string
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox


# ---------------------------------------------------------------------------
# Elevation helpers
# ---------------------------------------------------------------------------

def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except Exception:
        return False


def relaunch_as_admin():
    """Re-launch this script with a UAC elevation prompt."""
    params = " ".join(f'"{arg}"' for arg in sys.argv)
    ctypes.windll.shell32.ShellExecuteW(
        None, "runas", sys.executable, f'"{os.path.abspath(__file__)}" {params}', None, 1
    )
    sys.exit(0)


def get_drive_letters():
    """Return a list of available drive letters, e.g. ['C:', 'D:']."""
    drives = []
    bitmask = ctypes.windll.kernel32.GetLogicalDrives()
    for i, letter in enumerate(string.ascii_uppercase):
        if bitmask & (1 << i):
            drives.append(f"{letter}:")
    return drives


# ---------------------------------------------------------------------------
# Main application
# ---------------------------------------------------------------------------

class DiskRepairApp:
    def __init__(self, root):
        self.root = root
        root.title("Disk Repair Tool")
        root.geometry("760x560")
        root.minsize(640, 460)

        self.process = None
        self._build_ui()

    # -- UI construction ----------------------------------------------------

    def _build_ui(self):
        top = ttk.Frame(self.root, padding=10)
        top.pack(fill="x")

        ttk.Label(top, text="Drive:").pack(side="left")
        self.drive_var = tk.StringVar()
        drives = get_drive_letters()
        self.drive_combo = ttk.Combobox(
            top, textvariable=self.drive_var, values=drives, width=6, state="readonly"
        )
        if drives:
            self.drive_combo.current(0)
        self.drive_combo.pack(side="left", padx=(5, 20))

        admin_text = "Running as Administrator" if is_admin() else "NOT elevated — repairs will fail"
        admin_color = "green" if is_admin() else "red"
        self.admin_label = ttk.Label(top, text=admin_text, foreground=admin_color)
        self.admin_label.pack(side="left")

        actions = ttk.Frame(self.root, padding=(10, 0, 10, 10))
        actions.pack(fill="x")

        buttons = [
            ("Check Drive Health (S.M.A.R.T.)", self.check_smart),
            ("Scan File System (read-only)", self.chkdsk_scan),
            ("Repair File System (chkdsk /f /r)", self.chkdsk_repair),
            ("System File Check (sfc /scannow)", self.run_sfc),
            ("Repair Windows Image (DISM)", self.run_dism),
            ("List All Drives Status", self.list_drives_status),
        ]
        for i, (label, cmd) in enumerate(buttons):
            b = ttk.Button(actions, text=label, command=cmd)
            b.grid(row=i // 2, column=i % 2, sticky="ew", padx=5, pady=4)
        actions.columnconfigure(0, weight=1)
        actions.columnconfigure(1, weight=1)

        ttk.Label(self.root, text="Output:", padding=(10, 0)).pack(anchor="w")
        self.output = scrolledtext.ScrolledText(self.root, height=20, bg="black", fg="lightgreen",
                                                  insertbackground="white", font=("Consolas", 10))
        self.output.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        bottom = ttk.Frame(self.root, padding=(10, 0, 10, 10))
        bottom.pack(fill="x")
        ttk.Button(bottom, text="Clear Output", command=self.clear_output).pack(side="right")

        if not is_admin():
            self.log("This tool is not running as Administrator.\n"
                      "Disk repair actions (chkdsk /f, SFC, DISM) require admin rights.\n"
                      "Close this window and re-launch — you will be prompted for permission.\n")

    # -- Logging helpers ------------------------------------------------------

    def log(self, text):
        self.output.insert("end", text)
        self.output.see("end")

    def clear_output(self):
        self.output.delete("1.0", "end")

    # -- Command execution (threaded so the UI doesn't freeze) ---------------

    def run_command_async(self, cmd, shell=False, on_done_note=""):
        def worker():
            self.log(f"\n$ {' '.join(cmd) if isinstance(cmd, list) else cmd}\n")
            try:
                proc = subprocess.Popen(
                    cmd, shell=shell, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
                )
                for line in proc.stdout:
                    self.log(line)
                proc.wait()
                self.log(f"\n[Finished with exit code {proc.returncode}] {on_done_note}\n")
            except FileNotFoundError:
                self.log("Error: command not found. Are you running this on Windows?\n")
            except Exception as e:
                self.log(f"Error running command: {e}\n")

        threading.Thread(target=worker, daemon=True).start()

    def require_admin_or_warn(self):
        if not is_admin():
            messagebox.showwarning(
                "Administrator required",
                "This action needs administrator rights.\n"
                "Close the app and reopen it — you'll get a UAC prompt to elevate."
            )
            return False
        return True

    # -- Actions ---------------------------------------------------------------

    def check_smart(self):
        drive = self.drive_var.get()
        self.log(f"\n--- Checking S.M.A.R.T. drive health ({drive or 'all drives'}) ---\n")
        ps_cmd = (
            "Get-PhysicalDisk | Select-Object DeviceId, FriendlyName, MediaType, "
            "HealthStatus, OperationalStatus | Format-Table -AutoSize"
        )
        self.run_command_async(["powershell", "-NoProfile", "-Command", ps_cmd])

    def list_drives_status(self):
        self.log("\n--- Listing all logical drives and free space ---\n")
        ps_cmd = (
            "Get-Volume | Select-Object DriveLetter, FileSystemLabel, FileSystem, "
            "HealthStatus, SizeRemaining, Size | Format-Table -AutoSize"
        )
        self.run_command_async(["powershell", "-NoProfile", "-Command", ps_cmd])

    def chkdsk_scan(self):
        drive = self.drive_var.get()
        if not drive:
            messagebox.showinfo("Select a drive", "Please select a drive first.")
            return
        self.log(f"\n--- Scanning {drive} for file system errors (read-only, no changes made) ---\n")
        self.run_command_async(["chkdsk", drive])

    def chkdsk_repair(self):
        drive = self.drive_var.get()
        if not drive:
            messagebox.showinfo("Select a drive", "Please select a drive first.")
            return
        if not self.require_admin_or_warn():
            return
        proceed = messagebox.askyesno(
            "Confirm repair",
            f"This will run 'chkdsk {drive} /f /r'.\n\n"
            "- /f fixes file system errors\n"
            "- /r locates bad sectors and recovers readable data\n\n"
            f"If {drive} is your system drive, Windows may need to schedule "
            "this for the next restart. Continue?"
        )
        if not proceed:
            return
        self.log(f"\n--- Repairing {drive} (chkdsk /f /r) ---\n")
        self.run_command_async(["chkdsk", drive, "/f", "/r"])

    def run_sfc(self):
        if not self.require_admin_or_warn():
            return
        self.log("\n--- Running System File Checker (sfc /scannow) ---\n"
                  "This checks protected system files and repairs corrupted ones.\n")
        self.run_command_async(["sfc", "/scannow"])

    def run_dism(self):
        if not self.require_admin_or_warn():
            return
        self.log("\n--- Repairing Windows image with DISM ---\n"
                  "This can take several minutes and needs an internet connection.\n")
        self.run_command_async(
            ["DISM", "/Online", "/Cleanup-Image", "/RestoreHealth"]
        )


# ---------------------------------------------------------------------------

def main():
    if os.name != "nt":
        print("This tool only works on Windows (it relies on chkdsk, sfc, and DISM).")
        sys.exit(1)

    if not is_admin():
        # Try to relaunch elevated automatically. If the user declines the
        # UAC prompt, the script will simply exit — that's expected.
        relaunch_as_admin()
        return

    root = tk.Tk()
    try:
        style = ttk.Style()
        style.theme_use("vista")
    except Exception:
        pass
    app = DiskRepairApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
