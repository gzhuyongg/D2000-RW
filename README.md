# SiT Register RW — Register Debug Tool

A Windows GUI tool for reading and writing registers on SiTime oscillator /
clock chips over **SMBus**, **I2C**, or **SPI**, using FTDI USB adapters.
Built with PyQt5; ships as a portable executable or can be run from source.

---

## 1. Supported Hardware

**Adapters (auto-detected, D2XX driver)**

| Adapter | Backend | Notes |
|---|---|---|
| FT2232H (Dual RS232-HS) | MPSSE | Channel A and B are auto-probed; the channel where the chip answers is used automatically |
| FT232H | MPSSE | Single channel |
| FT4222H (Mode 3) | LibFT4222 | I2C/SPI engine; single USB interface |

**Protocols**

- **SMBus** — SiT Index Block protocol. A write is `addr / reg / byte-count / data`,
  and a read returns a leading byte-count before the data (handled automatically).
- **I2C** — standard register access; optional **2-byte register address** (0–65535).
- **SPI** — 3-wire or 4-wire; selectable chip profile (see §4).

---

## 2. Installation — Option A: Ready-to-Run Executable

1. Unzip `SiT_register_RW_Exe_SiT25.zip` to a plain local folder
   (e.g. `C:\SiT_RW`) — avoid OneDrive / Desktop sync folders, which can lock
   the DLLs.
2. Double-click **`SiT_register_RW\SiT_register_RW.exe`**. No Python installation
   is required.

   **First launch on a new PC:** the tool sees that `ftdibus.sys` is missing and
   offers to install the bundled **FTDI CDM 2.12.36.4 WHQL bus/D2XX driver**.
   Click **Yes** and accept the single **UAC** prompt. Installation is silent,
   uses Windows' built-in `pnputil.exe`, and needs no internet or reboot.
   **Every later launch** skips this step completely — no prompt, no driver
   download, nothing to remember.
3. After installation, **unplug the adapter, wait 10 s, plug it into a different
   USB port** so Windows re-enumerates it, then click **Scan Addr**.
4. Only the **D2XX bus layer** (`ftdibus.inf`) is installed. The VCP / virtual
   COM layer is deliberately left out — it can claim the interface and cause
   `FT_Open failed, status=3`. The bundled driver covers FT4222H (PID 601C),
   FT2232H, FT232H and other FTDI USB devices.

If the UAC prompt is declined or automatic installation fails, right-click
`install_driver.bat` → **Run as administrator** (it runs the same `pnputil`
command), then unplug/replug. `check_ftdi_driver.ps1` is also included for
diagnosing driver / port-ownership problems — see §6.

> The driver files live in `SiT_register_RW\driver\FTDI_CDM_2.12.36.4\` and are
> only touched on the very first run. They are copied byte-for-byte (not
> processed by the packager) so the WHQL signature stays valid. FT4222H is
> D2XX-only (no COM port); FT2232H / FT232H may additionally show "USB Serial
> Port (COMx)".

> Note: Some antivirus products flag PyInstaller executables as suspicious.
> This is a false positive — add the folder to the exclusion list if the exe is blocked.

## 3. Installation — Option B: Run From Source

Requirements: **Python 3.10+** (Windows).

```bat
pip install -r requirements.txt
python main.py
```

The two DLLs (`ftd2xx.dll`, `LibFT4222-64.dll`) and logo images are included
in this package and are loaded automatically from the script directory.

### Rebuilding the executable

```bat
pip install -r requirements.txt   (includes PyInstaller)
python build_latest.py
```

The build always uses `_build_v21.spec`. Each update creates a **new** output
folder (`dist_SiT25\SiT_register_RW\`, then `dist_SiT26\`, ...) — existing
deliveries are never overwritten. Use `--dry-run` to preview the next folder,
or `--out <name>` to choose one explicitly.

### Running the offline tests

```bat
python proto_test.py   :: protocol / byte-stream assertions (no hardware needed)
python smoke_test.py   :: UI test with a simulated bus (no hardware needed)
```

Both must print `ALL PASS`.

---

## 4. Hardware Hook-Up

**SMBus / I2C**

- FT2232H / FT232H (MPSSE): **SCL = ADBUS0**, **SDA = ADBUS1**.
- FT4222H: **SCL = GPIO0**, **SDA = GPIO1**.
- FT4222H I2C pins are open-drain with **no on-board pull-ups** — connect
  external **4.7 kΩ pull-ups on SDA and SCL to 3.3 V**, power the adapter's
  VIO, and make sure adapter GND and board GND are connected.
- On FT2232H both channels (A/B) share the same pin-out on their own header;
  the tool probes both and picks the one that answers.

**SPI (FT2232H / FT232H, MPSSE)**

- **SCK = ADBUS0, MOSI = ADBUS1, MISO = ADBUS2, CS = ADBUS3** (4-wire).

---

## 5. Quick Start

### 5.1 Connect

1. **Chip_SEL** (SPI only): choose the chip profile.
   - `Normal PLL` — SPI reads are returned as-is.
   - `F3CW(RC38XXX)` — SPI reads discard one leading dummy byte after the
     address (this chip family always shifts out a dummy byte).
2. **Protocol**: `SMBus`, `I2C`, or `SPI`.
3. **Address**: no manual typing needed — click **Scan Addr**.
   - The tool scans 0x03–0x77 and lists every device that answers, e.g.
     `0x0B (W 0x16)` = 7-bit address **0x0B**, 8-bit write address **0x16**.
   - Select an address and click **Connection** (double-clicking the address
     connects immediately).
   - Tip: datasheets usually quote the **8-bit** write address (e.g. 0x16).
     The scan list shows both forms so you can match it directly.
4. **I2C only**: tick **2-byte register address (0-65535)** if your chip uses
   16-bit register addresses (offset range then extends from 0–255 to 0–65535).
5. **Baud rate**: bus speed in kHz, 10–6000 (default 100 for SMBus/I2C,
   1000 for SPI).
6. Click **Connection**. The log shows the adapter in use, the confirmed
   address, and the speed. **Disconnect** releases the adapter.

### 5.2 Normal Operation Tab

- **Register count per access (countx)** — how many registers one access reads.
- **Register Write** — enter `Offset address` (decimal) and `Register values`
  (hex, space-separated, e.g. `0x08 0xFF`), then click **Send**.
  - On SMBus the tool sends the block write with byte count automatically.
- **Register Read** — enter `Offset address`, click **Read**. Results are
  printed as a fixed **16-column hex table**: a `00 … 0F` column header,
  one row per 16 bytes, the absolute offset at the left (`0000`, `0010`, …)
  and an ASCII preview on the right. Columns line up between two reads, so
  dumps can be compared value by value. The read log does not soft-wrap —
  widen the window or use the horizontal scrollbar if the panel is narrow.
- **2KB Read** *(I2C mode only)* — reads the full 2 KB in **256-byte
  segments**, re-issuing the absolute offset at the start of each page.
  The chip's sequential-read pointer increments only in the low 8 bits and
  wraps to `0x00` after 256 bytes; a single 2048-byte transfer would just
  repeat the first 256 bytes eight times. Segmented reads return the real
  contents at `0x0100 … 0x07FF`. The log lists every segment's offset range.
  - **Important:** tick **2-byte register address (0–65535)** *before*
    clicking Connection. With the 1-byte address mode only offsets `0x00–0xFF`
    are addressable, so the tool warns that data after 256 bytes will repeat.
  - The button is hidden in SMBus and SPI mode: SMBus uses the Index Block
    protocol (every read returns a byte count first) and SPI accesses
    registers frame by frame, so neither supports a flat sequential read.
    Switch **Protocol → I2C** and reconnect to use it.
- Each log panel has a **Clear** button.

### 5.3 Debug Mode Tab

Build a command sequence and run it in one click:

1. In **Command Builder**, fill in a row and click its **Add** button:
   - **Write** — `Offset`, `CountX` (number of registers), `Value (hex)`.
   - **Read** — `Offset`, `CountX`.
   - **Delay** — pause in milliseconds.
   - **For** — loop count (`1`–`1000000`) or `infinite` (case-insensitive).
   - **Stop** — closes a `For` loop; everything between `For` and `Stop` is
     the loop body.
2. Commands appear in the **Debug process** list on the left.
   - Reorder with **Up / Down** buttons or by dragging rows.
   - Remove with the **Delete** button or the Delete key.
   - **Clear** empties the whole list.
   - `For` / `Stop` rows are shown in purple / red.
3. Click **Run**. Commands execute in list order; every read result is
   printed to the **Result** panel in real time, and `Done` is shown at the end.
   - **Result** has its own **Clear** button.

### Loops (For / Stop)

`For` and `Stop` are a pair — a loop always looks like this:

```
For    3 times          <- loop count (or "infinite")
  Write offset=0 ...    <- loop body: any Write / Read / Delay commands
  Read  offset=5 ...
  Delay 100 ms
Stop                   <- end of loop
```

- The commands **between `For` and `Stop`** repeat N times. Loops may be
  **nested** (an inner `For … Stop` inside an outer loop body).
- Every `For` needs a matching `Stop` and vice versa. The tool validates the
  pairing **before** any bus access and shows an error if one is missing or
  the order is reversed.
- **`For infinite`** runs until you interrupt it. While a sequence is running
  the **Run** button turns into a red **Stop** button — click it to abort.
  The same button also stops a long finite loop or a long `Delay`. A hardware
  error aborts the sequence as well; the failing step is printed to Result.
- To avoid an overwhelming log during an infinite loop, the Result panel
  keeps the most recent 3000 lines and prints a `For iteration k/infinite`
  marker at the start of each pass. A short `Delay` inside the body is
  recommended so the bus is not hammered.
- Step numbers in the Result log are execution steps (not list positions), so
  they keep counting up across loop iterations.

---

## 6. Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| **"PC / FTDI driver problem"**, `FT_Open failed, status=3 (FT_DEVICE_NOT_OPENED)`, or `D2XX: 0 FTDI interface(s) visible` | **PC-side driver/occupancy problem — not chip power, wiring or pull-ups.** The FTDI USB interface is claimed by the VCP (COM port) driver, an old/mismatched driver, another program, or a stale device node. See the step-by-step procedure below. |
| Scan Addr finds nothing (log shows `D2XX: 1 FTDI interface(s) visible` and no `FT_Open failed`) | The PC and adapter are fine; the chip did not answer. Check chip power (3.3 V), SCL/SDA wiring, pull-ups, common GND. |
| "address 0x.. not acked" | The address you chose does not answer. Re-scan and pick the address shown in the list; compare with the 8-bit write address in the datasheet. |
| FT4222H: "I2C bus error / SDA/SCL lines stuck" | Missing pull-ups. Fit 4.7 kΩ resistors on SDA and SCL to 3.3 V and power VIO. |
| FT2232H: channel fails to open after moving the adapter to another USB port | A stale Windows device node blocks the D2XX open. Re-plug the adapter, or remove the ghost node: `pnputil /remove-device "<old instance>"` then `pnputil /scan-devices`. |
| Exe blocked by antivirus | False positive from PyInstaller packaging; add an exclusion. |

### 6.1 Moving the portable package to another PC

`FT_Open failed, status=3` is the classic **VCP / D2XX conflict**: Windows
bound the FTDI interface to the virtual COM port driver, so D2XX can enumerate
the chip but cannot open it. The log now prints a `D2XX:` diagnosis block
(DLL path, interface count, description, VID:PID, `ALREADY OPEN` flag) so the
cause is visible without extra tools.

Before starting, run the included `check_ftdi_driver.ps1` (right-click →
*Run with PowerShell*). Section 1 shows whether Windows currently sees the
adapter; section 5 prints a verdict. Comparing its "Present now" count with
the app's `D2XX: N FTDI interface(s) visible` line pinpoints the failing layer.

> **Since SiT22 the FTDI driver is bundled** and installed automatically on
> first launch. On a fresh PC you normally never need the manual procedure
> below: accept the UAC prompt, unplug/replug the adapter, click Scan Addr.

Work through these in order:

1. **Close everything holding the adapter.** Exit this tool completely and
   check Task Manager for a leftover `SiT_register_RW.exe`; also close any
   serial terminal or vendor utility. The `D2XX:` line shows
   `Flags ... (ALREADY OPEN)` when D2XX sees the interface as opened.
2. **Force Windows to re-enumerate.** Unplug the adapter, wait 10 s, plug it
   into a **different USB port**. If the CDM setup was run while the adapter
   was still plugged in, the driver does not take effect until the device is
   re-enumerated. This is also what fixes `VID:PID 0000:0000`.
3. **Release the VCP claim (only if a COM port appeared).** Device Manager →
   *Universal Serial Bus controllers* → right-click **USB Serial Converter** →
   **Properties → Advanced** → uncheck **Load VCP** → OK, then unplug/replug.
   The COM port disappears and D2XX can open the interface. FT4222H is
   D2XX-only with no COM port; this step applies mainly to FT2232H/FT232H.
4. **Clear stale device nodes.** Changing USB ports can leave a ghost PnP node
   that blocks the D2XX open. From an Administrator command prompt:
   ```bat
   pnputil /enum-devices /class USB
   pnputil /remove-device "<old device instance id>"
   pnputil /scan-devices
   ```
   Or simply try another USB port and reboot once.
5. **Only if `ftdibus.sys` is missing, install the driver.** Since SiT22 the
   tool does this **automatically on first launch** (bundled WHQL-signed
   `ftdibus.inf` + one UAC prompt) — see §2. If that prompt was declined,
   right-click `install_driver.bat` → **Run as administrator**, then unplug /
   replug. Device Manager should then show `USB Serial Converter` with no
   yellow exclamation mark. Do not replace the bundled `ftd2xx.dll` with an
   older DLL, and do not rebind the interface to WinUSB/libusb with Zadig,
   which detaches it from D2XX entirely.

### 6.2 Driver installed, but the log says `ALREADY OPEN` / `VID:PID 0000:0000`

```
D2XX: 1 FTDI interface(s) visible
D2XX: [0] - | S/N - | VID:PID 0000:0000 | Flags 0x1 (ALREADY OPEN) | Type 3
[Ifc 0] : FT_Open failed, status=3 (FT_DEVICE_NOT_OPENED)
```

This means the CDM driver **is** installed (D2XX now sees one interface —
up from `0` before installation), but Windows has not finished enumerating
the device and/or something still owns the handle. It is **not** a chip,
wiring or pull-up problem, and installing the driver again will not help.

Do steps **1–2** above first: exit every copy of the tool, unplug, wait
10 s, replug into a different USB port, then click **Scan Addr** again.
Run `check_ftdi_driver.ps1` — section 4 now reports the VCP driver, the
adapter USB PID, and how many instances of the tool are running, so it
will tell you exactly which of those is the culprit.

Also avoid running the tool from a **OneDrive / Desktop sync folder**;
move the whole `SiT_register_RW` folder to a plain local path such as
`C:\SiT_RW` so no sync client can lock the DLLs.

After each step click **Scan Addr** again. A working PC shows something like
`D2XX: 1 FTDI interface(s) visible` followed by `Found 1 device(s): 0x68`.

Diagnostic scripts included in the source package (run with Python):

- `scan_i2c.py` — full 0x03–0x77 scan on every FTDI channel.
- `i2c_line_check.py` — read SCL/SDA line levels to check pull-ups/wiring.
- `ft4222_scan_diag.py` — per-address FT4222 I2C status-bit dump.

---

## 7. Source Package Contents

| File | Purpose |
|---|---|
| `main.py` | GUI application (PyQt5) — Normal / Debug tabs, `For` / `Stop` loop interpreter, 16-column hex dump |
| `ftdi_smbus.py` | FTDI driver layer — MPSSE (FT2232H/FT232H) and LibFT4222 (FT4222H) backends; `plan_i2c_read()` pages long I2C reads at 0x100 |
| `driver_setup.py` | First-run auto-install of the bundled FTDI D2XX driver via `pnputil` |
| `driver/FTDI_CDM_2.12.36.4/` | WHQL-signed FTDI CDM bus driver (`ftdibus.inf/.cat`, amd64 + i386 binaries) |
| `install_driver.bat` | Manual fallback — right-click → Run as administrator |
| `check_ftdi_driver.ps1` | PowerShell driver / port-ownership diagnostic |
| `build_latest.py` | One-command rebuild → creates the next `dist_SiTNN` folder (never overwrites) |
| `_build_v21.spec` / `SiT_register_RW.spec` | PyInstaller build specs (all resources referenced by relative path) |
| `requirements.txt` | Python dependencies (PyQt5, PyInstaller, ftd2xx) |
| `ftd2xx.dll`, `LibFT4222-64.dll` | FTDI runtime DLLs |
| `sitime_logo.png`, `sitime_wordmark.png` | UI logo assets |
| `proto_test.py`, `smoke_test.py` | Offline test suites |
| `ft4222_*.py`, `scan_i2c.py`, `i2c_line_check.py`, `diag_ftdi.py`, `hw_check.py`, `test_*.py`, `ui_*.py` | Hardware diagnostics and UI helpers |
