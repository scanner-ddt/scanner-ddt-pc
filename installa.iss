; Programma di installazione di Scanner DDT – Archivio (Inno Setup 6)
; Installa per l'utente corrente, senza permessi di amministratore, in
;   C:\Users\<nome>\AppData\Local\Programs\Scanner DDT
; così l'aggiornamento automatico del programma può sostituire il file da solo.
; Archivio, database e impostazioni NON stanno qui: restano dove sono anche disinstallando.

#ifndef Versione
  #define Versione "sviluppo"
#endif

[Setup]
AppId={{6F1C2B7E-4D3A-4E8B-9C51-2A7D5E0B9F13}
AppName=Scanner DDT – Archivio
AppVerName=Scanner DDT – Archivio ({#Versione})
AppVersion={#Versione}
AppPublisher=Bio Daunia
DefaultDirName={autopf}\Scanner DDT
DefaultGroupName=Scanner DDT
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=ScannerDDT-Setup
SetupIconFile=icona.ico
UninstallDisplayIcon={app}\ScannerDDT-PC.exe
UninstallDisplayName=Scanner DDT – Archivio
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "italiano"; MessagesFile: "compiler:Languages\Italian.isl"

[Tasks]
Name: "desktop"; Description: "Crea un collegamento sul Desktop"; GroupDescription: "Collegamenti:"

[Files]
Source: "dist\ScannerDDT-PC.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Scanner DDT – Archivio"; Filename: "{app}\ScannerDDT-PC.exe"
Name: "{autodesktop}\Scanner DDT – Archivio"; Filename: "{app}\ScannerDDT-PC.exe"; Tasks: desktop

[Run]
Filename: "{app}\ScannerDDT-PC.exe"; Description: "Avvia Scanner DDT"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: files; Name: "{app}\ScannerDDT-PC.exe.vecchio"
Type: files; Name: "{app}\ScannerDDT-PC.exe.nuovo"
Type: files; Name: "{app}\ScannerDDT-PC.exe.nuovo.parziale"
