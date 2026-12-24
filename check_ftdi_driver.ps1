# =============================================================================
#  SiT Register RW - FTDI driver preflight for a NEW PC
#
#  Run:  right-click this file > "Run with PowerShell"
#    or: powershell -ExecutionPolicy Bypass -File .\check_ftdi_driver.ps1
#
#  No Python needed. Admin rights are NOT required to READ the info below
#  (they ARE required when you install the driver).
# =============================================================================

$ErrorActionPreference = 'SilentlyContinue'

function Section($title) {
    Write-Host ''
    Write-Host ('=' * 70) -ForegroundColor DarkCyan
    Write-Host ('  ' + $title) -ForegroundColor Cyan
    Write-Host ('=' * 70) -ForegroundColor DarkCyan
}

function Say($label, $value, $color) {
    if (-not $color) { $color = 'Gray' }
    Write-Host ('  {0,-36} {1}' -f $label, $value) -ForegroundColor $color
}

Section '0. Machine'
$id = [Security.Principal.WindowsIdentity]::GetCurrent()
$pr = New-Object Security.Principal.WindowsPrincipal($id)
$isAdmin = $pr.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
$os = Get-CimInstance Win32_OperatingSystem
Say 'Computer' $env:COMPUTERNAME
Say 'OS' $os.Caption
Say 'PowerShell' $PSVersionTable.PSVersion.ToString()
Say 'Running as Administrator' $isAdmin

# -PresentOnly is important: Windows keeps "phantom" nodes for adapters
# that were unplugged or moved to another USB port. Those are history,
# not a device that is plugged in right now.
Section '1. FTDI devices CURRENTLY plugged in (VID_0403)'
$allDevs = @(Get-PnpDevice | Where-Object { $_.InstanceId -match 'VID_0403' })
$devs = @(Get-PnpDevice -PresentOnly |
          Where-Object { $_.InstanceId -match 'VID_0403' })
$ghosts = @($allDevs | Where-Object { $_.ConfigManagerErrorCode -eq 'CM_PROB_PHANTOM' })
Say 'Present now' ($devs.Count.ToString() + ' device(s)')
Say 'Stale / ghost nodes' ($ghosts.Count.ToString() + ' (history from old USB ports)')
if ($devs.Count -eq 0) {
    Say 'VID_0403 devices present' 'NONE' 'Red'
} else {
    foreach ($d in $devs) {
        $c = 'Green'
        if ($d.Status -ne 'OK') { $c = 'Red' }
        Say ('[' + $d.Status + '] ' + $d.FriendlyName) $d.InstanceId $c
        Say ('    class=' + $d.Class) ('code=' + $d.ConfigManagerErrorCode) 'DarkGray'
    }
}

Section '2. Driver bound to FTDI devices'
$drv = @(Get-CimInstance Win32_PnPSignedDriver |
         Where-Object { $_.DeviceID -like '*VID_0403*' })
if ($drv.Count -eq 0) {
    Say 'Signed FTDI driver' 'NONE LISTED' 'Yellow'
} else {
    foreach ($x in $drv) {
        Say $x.DeviceName ('v' + $x.DriverVersion + '  by  ' + $x.DriverProviderName) 'White'
    }
}

Section '3. D2XX kernel driver + user-mode DLL'
$bus = Join-Path $env:windir 'System32\drivers\ftdibus.sys'
$dll = Join-Path $env:windir 'System32\ftd2xx.dll'
foreach ($p in @($bus, $dll)) {
    $nm = Split-Path $p -Leaf
    if (Test-Path $p) {
        $v = (Get-Item $p).VersionInfo.FileVersion
        Say $nm ('FOUND   version ' + $v) 'Green'
    } else {
        Say $nm 'MISSING' 'Red'
    }
}
if ($PSScriptRoot) {
    $bundled = Join-Path $PSScriptRoot '_internal\ftd2xx.dll'
    if (Test-Path $bundled) {
        Say 'Bundled ftd2xx.dll (used by app)' ((Get-Item $bundled).VersionInfo.ProductVersion) 'Green'
    }
}
$svc = Get-Service -Name 'FTDIBUS' -ErrorAction SilentlyContinue
if ($svc) { Say 'FTDIBUS service' ($svc.Status.ToString() + ' / ' + $svc.StartType) 'Green' }
else { Say 'FTDIBUS service' 'NOT FOUND' 'Red' }

Section '4. VCP driver, adapter PID and processes that may hold the handle'
$ser = Join-Path $env:windir 'System32\drivers\ftser2k.sys'
$hasSer = Test-Path $ser
if ($hasSer) { Say 'ftser2k.sys (VCP driver)' 'PRESENT - a COM port may claim the interface' 'Yellow' }
else { Say 'ftser2k.sys (VCP driver)' 'not present (D2XX-only setup)' 'Green' }

foreach ($d in $devs) {
    if ($d.InstanceId -match 'PID_(601C|601B)') {
        Say 'Adapter USB PID' ($Matches[1] + '  -> FT4222/FT4222H (D2XX-only, NO COM port)') 'Green'
    } elseif ($d.InstanceId -match 'PID_6010') {
        Say 'Adapter USB PID' '6010  -> FT2232H (dual channel A/B)' 'Green'
    } else {
        Say 'Adapter USB PID' 'not found in InstanceId (device not enumerated yet?)' 'Yellow'
    }
}

$sit = @(Get-Process -Name 'SiT_register_RW' -ErrorAction SilentlyContinue)
$sc = 'Green'; if ($sit.Count -gt 1) { $sc = 'Red' }
Say 'Instances of this app running' ($sit.Count.ToString() + ' (must be 0 or 1)') $sc
$holders = @(Get-Process |
    Where-Object { $_.ProcessName -match 'FT_Prog|python|putty|teraterm|SecureCRT|MobaXterm|LabVIEW|sscom|XCOM|Tera|Termite' } |
    Select-Object -ExpandProperty ProcessName -Unique)
if ($holders.Count -gt 0) { Say 'Possible D2XX / COM holders' ($holders -join ', ') 'Yellow' }
else { Say 'Possible D2XX / COM holders' 'none detected' 'Green' }

# Only FTDI-owned COM ports matter. Other COM ports (Intel AMT, motherboard
# serial, Bluetooth) are unrelated and would cause a false "VCP conflict".
$ports = @(Get-PnpDevice -Class Ports -PresentOnly |
           Where-Object { $_.InstanceId -match 'VID_0403' })
if ($ports.Count -eq 0) {
    Say 'Serial / COM ports' 'none'
} else {
    foreach ($p in $ports) {
        Say $p.FriendlyName ('[' + $p.Status + '] ' + $p.InstanceId) 'Yellow'
    }
}

if ($PSScriptRoot -and $PSScriptRoot -match 'OneDrive|\\Desktop\\') {
    Say 'App folder' ($PSScriptRoot + '  <- move to a LOCAL folder (e.g. C:\SiT_RW)') 'Yellow'
}

Section '5. VERDICT'
$noDev  = ($devs.Count -eq 0)
$badDev = (@($devs | Where-Object { $_.Status -ne 'OK' }).Count -gt 0)
$noBus  = (-not (Test-Path $bus))
$vcp    = ($ports.Count -gt 0)

if ($noDev) {
    Write-Host '  >> No FTDI USB device is plugged in / enumerating right now.' -ForegroundColor Red
    Write-Host '     -> Use a DATA USB cable (not charge-only), try a DIFFERENT USB' -ForegroundColor Yellow
    Write-Host '        port, confirm the adapter LED / power, then re-run this script.' -ForegroundColor Yellow
    if ($ghosts.Count -gt 0) {
        Write-Host ('     -> Windows still holds ' + $ghosts.Count + ' stale FTDI node(s). Clear them:') -ForegroundColor Yellow
        Write-Host '        pnputil /remove-device "<old instance id>"' -ForegroundColor Yellow
        Write-Host '        pnputil /scan-devices' -ForegroundColor Yellow
    }
    Write-Host '     -> If Device Manager shows "Unknown Device", install the CDM driver.' -ForegroundColor Yellow
} elseif ($badDev -or $noBus) {
    Write-Host '  >> FTDI hardware IS plugged in, but the D2XX driver is NOT bound.' -ForegroundColor Red
    Write-Host '     -> Install FTDI CDM 2.12.36.4 OR LATER from' -ForegroundColor Yellow
    Write-Host '        ftdichip.com/drivers/vcp-drivers/' -ForegroundColor Yellow
    Write-Host '        UNPLUG the adapter first, run setup as Administrator,' -ForegroundColor Yellow
    Write-Host '        then plug it back in. Re-run this script afterwards.' -ForegroundColor Yellow
} elseif ($sit.Count -gt 1) {
    Write-Host '  >> MORE THAN ONE instance of SiT_register_RW is running.' -ForegroundColor Red
    Write-Host '     -> Exit every copy (check Task Manager), then open just ONE.' -ForegroundColor Yellow
    Write-Host '        A leftover process keeps the D2XX handle open -> FT_Open status=3.' -ForegroundColor Yellow
} elseif ($vcp) {
    Write-Host '  >> Driver is installed, but the VCP/COM side may own the interface.' -ForegroundColor Yellow
    Write-Host '     -> Device Manager > USB Serial Converter > Properties > Advanced' -ForegroundColor Yellow
    Write-Host '        > UNCHECK "Load VCP" > OK, then UNPLUG / REPLUG.' -ForegroundColor Yellow
    Write-Host '        Close any terminal or vendor tool holding that COM port.' -ForegroundColor Yellow
    Write-Host '     -> If the app log says "ALREADY OPEN" or "VID:PID 0000:0000",' -ForegroundColor Yellow
    Write-Host '        the driver was installed while the adapter was plugged in:' -ForegroundColor Yellow
    Write-Host '        unplug, wait 10 s, plug into a DIFFERENT USB port, re-run.' -ForegroundColor Yellow
} else {
    Write-Host '  >> Driver stack is installed and the device is present.' -ForegroundColor Green
    Write-Host '     If the app still reports "FT_Open failed, status=3" / ALREADY OPEN:' -ForegroundColor Yellow
    Write-Host '        1) close this app completely (check Task Manager)' -ForegroundColor Yellow
    Write-Host '        2) unplug the adapter, wait 10 s, replug into another USB port' -ForegroundColor Yellow
    Write-Host '        3) close every serial terminal / vendor tool' -ForegroundColor Yellow
    Write-Host '        4) clear stale nodes: pnputil /remove-device + pnputil /scan-devices' -ForegroundColor Yellow
}

Write-Host ''
Write-Host '  REMINDERS' -ForegroundColor Cyan
Write-Host '   - The portable zip contains only ftd2xx.dll (USER MODE).' -ForegroundColor DarkGray
Write-Host '     The KERNEL driver ftdibus.sys must be installed on THIS PC.' -ForegroundColor DarkGray
Write-Host '   - FT4222H is D2XX-only (PID 601C) and has NO COM port. Windows' -ForegroundColor DarkGray
Write-Host '     shows it as "Unknown Device" until a CDM driver is installed.' -ForegroundColor DarkGray
Write-Host '   - Do NOT rebind the interface to WinUSB/libusb with Zadig.' -ForegroundColor DarkGray
Write-Host '   - The app log prints its own "D2XX: N FTDI interface(s) visible" line.' -ForegroundColor DarkGray
Write-Host '     Compare it with section 1 above; send both back if it still fails.' -ForegroundColor DarkGray
Write-Host '   - "ALREADY OPEN" in the app log means a process / VCP driver holds' -ForegroundColor DarkGray
Write-Host '     the D2XX handle. "VID:PID 0000:0000" means Windows never finished' -ForegroundColor DarkGray
Write-Host '     enumerating the device -> unplug, wait 10 s, replug, re-run.' -ForegroundColor DarkGray
Write-Host ''
