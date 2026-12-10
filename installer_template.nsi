[% extends "pyapp.nsi" %]

[% block install_pkgs %]
  ; Laufenden Dateisortierer beenden (nur Prozesse aus diesem Installationsordner),
  ; sonst sind seine Dateien gesperrt ("Error opening file for writing")
  DetailPrint "Beende laufenden Dateisortierer ..."
  nsExec::ExecToLog 'powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-Process pythonw,python -ErrorAction SilentlyContinue | Where-Object { $$_.Path -like $\'$INSTDIR\*$\' } | Stop-Process -Force; Get-CimInstance Win32_Process -Filter \$\"Name=$\'pythonw.exe$\' OR Name=$\'python.exe$\'\$\" | Where-Object { $$_.ExecutablePath -like $\'$INSTDIR\*$\' } | ForEach-Object { Stop-Process -Id $$_.ProcessId -Force }"'
  Pop $0
  Sleep 2000
  ; Prüfen, ob die Qt-Dateien jetzt frei sind – sonst freundlich nachfragen
  gesperrt_pruefen:
  IfFileExists "$INSTDIR\pkgs\PySide6\QtCore.pyd" 0 frei
    ClearErrors
    Delete "$INSTDIR\pkgs\PySide6\QtCore.pyd"
    IfErrors 0 frei
    MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "Der Dateisortierer läuft noch und sperrt seine Dateien.$\r$\n$\r$\nBitte beenden:$\r$\n- unten rechts in der Taskleiste Rechtsklick auf das blaue Ordner-Symbol und dann Beenden$\r$\n- oder Task-Manager (Strg+Umschalt+Esc), Reiter Details, pythonw.exe auswählen und Task beenden$\r$\n$\r$\nDanach auf Wiederholen klicken." IDRETRY gesperrt_pruefen
    Abort
  frei:
  ; alte Pakete vor einem Update entfernen, damit nichts Veraltetes liegen bleibt
  RMDir /r "$INSTDIR\pkgs"
  [[ super() ]]
[% endblock install_pkgs %]

[% block install_commands %]
  [[ super() ]]
  ; Laufendes Programm nach einem Update neu starten lassen ist nicht nötig:
  ; Einstellungen liegen in %APPDATA%\Dateisortierer und bleiben erhalten.
[% endblock install_commands %]

[% block uninstall_commands %]
  ; Laufenden Dateisortierer beenden (nur Prozesse aus diesem Installationsordner),
  ; sonst sind seine Dateien gesperrt ("Error opening file for writing")
  DetailPrint "Beende laufenden Dateisortierer ..."
  nsExec::ExecToLog 'powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-Process pythonw,python -ErrorAction SilentlyContinue | Where-Object { $$_.Path -like $\'$INSTDIR\*$\' } | Stop-Process -Force; Get-CimInstance Win32_Process -Filter \$\"Name=$\'pythonw.exe$\' OR Name=$\'python.exe$\'\$\" | Where-Object { $$_.ExecutablePath -like $\'$INSTDIR\*$\' } | ForEach-Object { Stop-Process -Id $$_.ProcessId -Force }"'
  Pop $0
  Sleep 2000
  ; Prüfen, ob die Qt-Dateien jetzt frei sind – sonst freundlich nachfragen
  gesperrt_pruefen:
  IfFileExists "$INSTDIR\pkgs\PySide6\QtCore.pyd" 0 frei
    ClearErrors
    Delete "$INSTDIR\pkgs\PySide6\QtCore.pyd"
    IfErrors 0 frei
    MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "Der Dateisortierer läuft noch und sperrt seine Dateien.$\r$\n$\r$\nBitte beenden:$\r$\n- unten rechts in der Taskleiste Rechtsklick auf das blaue Ordner-Symbol und dann Beenden$\r$\n- oder Task-Manager (Strg+Umschalt+Esc), Reiter Details, pythonw.exe auswählen und Task beenden$\r$\n$\r$\nDanach auf Wiederholen klicken." IDRETRY gesperrt_pruefen
    Abort
  frei:
  [[ super() ]]
  ; Windows-Integration entfernen, damit Ordner wieder im Windows-Explorer aufgehen
  DeleteRegKey HKCU "Software\Classes\Directory\shell\dateisortierer"
  DeleteRegKey HKCU "Software\Classes\Drive\shell\dateisortierer"
  ReadRegStr $0 HKCU "Software\Classes\Directory\shell" ""
  StrCmp $0 "dateisortierer" 0 +2
    DeleteRegValue HKCU "Software\Classes\Directory\shell" ""
  ReadRegStr $0 HKCU "Software\Classes\Drive\shell" ""
  StrCmp $0 "dateisortierer" 0 +2
    DeleteRegValue HKCU "Software\Classes\Drive\shell" ""
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "Dateisortierer"
  ; Rechtsklick-Menü im Windows-Explorer entfernen
  DeleteRegKey HKCU "Software\Classes\*\shell\Dateisortierer"
  DeleteRegKey HKCU "Software\Classes\Directory\Background\shell\Dateisortierer"
[% endblock uninstall_commands %]
