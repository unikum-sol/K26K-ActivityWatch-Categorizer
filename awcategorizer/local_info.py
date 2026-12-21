"""Information about programs that Windows already knows locally:
- MuiCache: path + friendly name + company of nearly every exe the user has started
- running processes: path, description, product, company
"""

import json
import os
import subprocess
import sys

MUICACHE_KEY = r"Software\Classes\Local Settings\Software\Microsoft\Windows\Shell\MuiCache"


def _read_muicache():
    info = {}
    if sys.platform != "win32":
        return info
    import winreg
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, MUICACHE_KEY)
    except OSError:
        return info
    i = 0
    while True:
        try:
            name, value, _ = winreg.EnumValue(key, i)
        except OSError:
            break
        i += 1
        for suffix, field in ((".FriendlyAppName", "friendly"), (".ApplicationCompany", "company")):
            if name.endswith(suffix):
                path = name[: -len(suffix)]
                exe = os.path.basename(path).lower()
                entry = info.setdefault(exe, {"paths": [], "friendly": "", "company": ""})
                if path not in entry["paths"]:
                    entry["paths"].append(path)
                if value and not entry[field]:
                    entry[field] = str(value)
    return info


def _read_processes():
    info = {}
    if sys.platform != "win32":
        return info
    # Windows PowerShell 5.1 writes redirected output in the console code page; force UTF-8 so
    # names like "Microsoft® Windows®" or umlauts survive.
    cmd = ("[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
           "Get-Process | Where-Object {$_.Path} | "
           "Select-Object ProcessName,Path,Description,Product,Company | ConvertTo-Json -Compress")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd],
                             capture_output=True, timeout=30,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        data = json.loads(out.stdout.decode("utf-8", "replace") or "[]")
    except (OSError, ValueError, subprocess.SubprocessError):
        return info
    if isinstance(data, dict):
        data = [data]
    for p in data:
        path = p.get("Path") or ""
        exe = os.path.basename(path).lower()
        if exe and exe not in info:
            info[exe] = {"path": path, "description": p.get("Description") or "",
                         "product": p.get("Product") or "", "company": p.get("Company") or ""}
    return info


class LocalInfo:
    def __init__(self):
        self.mui = _read_muicache()
        self.procs = _read_processes()

    def lookup(self, app: str) -> dict:
        """Merged local facts about an exe name."""
        key = app.lower()
        m = self.mui.get(key, {})
        p = self.procs.get(key, {})
        paths = list(m.get("paths", []))
        if p.get("path") and p["path"] not in paths:
            paths.insert(0, p["path"])
        names = []
        for n in (p.get("description"), p.get("product"), m.get("friendly")):
            if n and n.lower() != key and n not in names:
                names.append(n)
        company = p.get("company") or m.get("company") or ""
        return {"paths": paths[:5], "names": names, "company": company}
