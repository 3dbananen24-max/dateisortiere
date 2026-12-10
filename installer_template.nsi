[% extends "pyapp.nsi" %]

[% block install_pkgs %]
  ; Laufenden Dateisortierer beenden (nur Prozesse aus diesem Installationsordner),
  ; sonst sind seine Dateien gesperrt ("Error opening file for writing")
  DetailPrint "Beende laufenden Dateisortierer ..."
  nsExec::ExecToLog 'powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-Process pythonw,python -ErrorAction SilentlyContinue | Where-Object { $$_.Path -like $\'$INSTDIR\*$\' } | Stop-Process -Force"'
  Pop $0
  Sleep 1500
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
  nsExec::ExecToLog 'powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-Process pythonw,python -ErrorAction SilentlyContinue | Where-Object { $$_.Path -like $\'$INSTDIR\*$\' } | Stop-Process -Force"'
  Pop $0
  Sleep 1500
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
