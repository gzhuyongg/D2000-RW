# -*- coding: utf-8 -*-
"""First-run auto-install of the FTDI D2XX bus driver (Windows only).

Design notes
------------
* Only ``ftdibus.inf`` (the Bus / D2XX layer) is installed. ``ftdiport.inf``
  (the VCP / virtual COM layer) is deliberately NOT installed: this tool talks
  to the adapter through D2XX, and a VCP driver claiming the interface is the
  classic cause of ``FT_Open failed, status=3``.
* Installation uses the OS built-in ``pnputil.exe /add-driver <inf> /install``.
  The bundled package is WHQL-signed (CDM 2.12.36.4), so no network access,
  no extra installer and no reboot are required.
* Writing ``System32\\drivers`` needs elevation. If the process is not already
  elevated, one UAC prompt is raised via ``ShellExecuteW("runas")``. If the
  user cancels, we degrade to a hint to run ``install_driver.bat`` manually.
* Once ``ftdibus.sys`` exists we skip everything, so UAC never appears twice.

This module intentionally has NO PyQt5 dependency, so it can be unit-tested
offline. The UI prompt lives in ``main.py``.
"""
import ctypes
import os
import subprocess
import sys
import time

DRIVER_REL = os.path.join("driver", "FTDI_CDM_2.12.36.4")
INF_NAME = "ftdibus.inf"
CAT_NAME = "ftdibus.cat"
WAIT_SECONDS = 40


def driver_dir():
    """Locate the driver folder.

    The delivery build copies ``driver/`` next to the exe (untouched, to keep
    the WHQL signature intact). ``_MEIPASS`` is kept as a fallback for builds
    that ship the driver through PyInstaller datas, and the source tree is the
    last candidate for ``python main.py``.
    """
    candidates = []
    if getattr(sys, "frozen", False):
        candidates.append(os.path.join(os.path.dirname(sys.executable),
                                       DRIVER_REL))
    base = getattr(sys, "_MEIPASS", None)
    if base:
        candidates.append(os.path.join(base, DRIVER_REL))
    candidates.append(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   DRIVER_REL))
    for c in candidates:
        if os.path.isfile(os.path.join(c, INF_NAME)):
            return c
    return candidates[0]


def inf_path():
    return os.path.join(driver_dir(), INF_NAME)


def driver_files_present():
    return (os.path.isfile(inf_path())
            and os.path.isfile(os.path.join(driver_dir(), CAT_NAME)))


def bus_driver_path():
    windir = (os.environ.get("WINDIR") or os.environ.get("SystemRoot")
              or r"C:\Windows")
    return os.path.join(windir, "System32", "drivers", "ftdibus.sys")


def is_driver_installed():
    return os.path.isfile(bus_driver_path())


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def pnputil_args():
    """/install makes PnP bind the driver to any matching (or later-plugged) device."""
    return ["/add-driver", inf_path(), "/install"]


def _run_direct():
    """Already elevated: run pnputil synchronously and capture the output."""
    try:
        r = subprocess.run(["pnputil.exe"] + pnputil_args(),
                           capture_output=True, text=True, timeout=60)
    except Exception as e:
        return False, str(e)
    out = ((r.stdout or "") + (r.stderr or "")).strip()
    ok = (r.returncode == 0) or is_driver_installed()
    return ok, (out[-800:] or ("pnputil exit=%s" % r.returncode))


def _run_elevated(wait_seconds=WAIT_SECONDS):
    """Raise exactly one UAC prompt, then poll for ftdibus.sys to appear."""
    params = '/add-driver "%s" /install' % inf_path()
    try:
        sh = ctypes.windll.shell32
        sh.ShellExecuteW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p,
                                     ctypes.c_wchar_p, ctypes.c_wchar_p,
                                     ctypes.c_wchar_p, ctypes.c_int]
        sh.ShellExecuteW.restype = ctypes.c_void_p
        rc = sh.ShellExecuteW(None, "runas", "pnputil.exe", params, None, 0)
    except Exception as e:
        return False, "ShellExecuteW failed: %s" % e
    try:
        rc = int(rc or 0)
    except (TypeError, ValueError):
        rc = 0
    if rc <= 32:
        return False, ("Elevation cancelled or blocked (ShellExecute rc=%d). "
                       "Right-click install_driver.bat > Run as administrator."
                       % rc)

    deadline = time.time() + wait_seconds
    while time.time() < deadline:
        if is_driver_installed():
            return True, "installed (UAC elevated pnputil)"
        time.sleep(0.4)
    return False, ("pnputil was started but ftdibus.sys did not appear within "
                   "%d s. Accept the UAC prompt, then run install_driver.bat "
                   "as administrator if it still fails." % wait_seconds)


def install_driver():
    """Return ``(ok, message)``. Never raises; safe to call at startup."""
    if is_driver_installed():
        return True, "already-installed"
    if not driver_files_present():
        return False, "Bundled driver files are missing: %s" % inf_path()
    if is_admin():
        ok, msg = _run_direct()
    else:
        ok, msg = _run_elevated()
    if ok and not is_driver_installed():
        ok = False
        msg = "pnputil finished but ftdibus.sys is still missing. " + msg
    return ok, msg
