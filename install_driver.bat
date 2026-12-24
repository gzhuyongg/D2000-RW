@echo off
REM ===================================================================
REM  Manual fallback: install the bundled FTDI CDM 2.12.36.4 D2XX driver
REM  Right-click this file > "Run as administrator"
REM  The application normally does this automatically on first launch.
REM ===================================================================
setlocal
set "INF=%~dp0driver\FTDI_CDM_2.12.36.4\ftdibus.inf"
if not exist "%INF%" set "INF=%~dp0_internal\driver\FTDI_CDM_2.12.36.4\ftdibus.inf"
if not exist "%INF%" (
  echo ERROR: cannot find ftdibus.inf
  echo Expected under: %~dp0driver\FTDI_CDM_2.12.36.4\
  pause
  exit /b 1
)
echo Installing FTDI CDM 2.12.36.4 Bus / D2XX driver...
echo INF: %INF%
echo.
pnputil /add-driver "%INF%" /install
echo.
pnputil /scan-devices
echo.
echo Done. UNPLUG the adapter, wait 10 seconds, plug it into a DIFFERENT
echo USB port, then start SiT_register_RW.exe again.
echo.
pause
