; Inno Setup – inštalátor Tepelko
#define AppName "Tepelko"
#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={{6B0E7C1A-7F3B-4B7B-9C55-2E0A9A3D7E11}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Tepelko
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
OutputDir=..\Output
OutputBaseFilename=Tepelko-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
ChangesAssociations=yes
PrivilegesRequiredOverridesAllowed=dialog
WizardStyle=modern

[Languages]
#if FileExists(AddBackslash(SourcePath) + "Slovak.isl")
Name: "sk"; MessagesFile: "Slovak.isl"
#else
Name: "en"; MessagesFile: "compiler:Default.isl"
#endif

[Tasks]
Name: "desktopicon"; Description: "Vytvoriť ikonu na ploche"; GroupDescription: "Ďalšie ikony:"

[Files]
Source: "..\dist\Tepelko\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\examples\*"; DestDir: "{app}\Priklady"; Flags: ignoreversion skipifsourcedoesntexist

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\Tepelko.exe"
Name: "{group}\Odinštalovať {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\Tepelko.exe"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\.tcp"; ValueType: string; ValueName: ""; ValueData: "Tepelko.Projekt"; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\Tepelko.Projekt"; ValueType: string; ValueName: ""; ValueData: "Projekt Tepelko"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\Tepelko.Projekt\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\Tepelko.exe,0"
Root: HKA; Subkey: "Software\Classes\Tepelko.Projekt\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\Tepelko.exe"" ""%1"""

[Run]
Filename: "{app}\Tepelko.exe"; Description: "Spustiť {#AppName}"; Flags: nowait postinstall skipifsilent
