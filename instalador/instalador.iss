; Instalador da Automação Estudita (Inno Setup 6). É montado por instalador/montar.py.
; Instala só para o usuário atual, sem pedir senha de administrador.

#define Nome "Automação Estudita"
#define Programa "AutomacaoEstudita.exe"

[Setup]
; Não mude o AppId: é por ele que uma versão nova substitui a anterior
AppId={{6E0B5B0C-7C0B-4F0E-9C39-3A0D5E5B7A41}
AppName={#Nome}
AppVersion={#Versao}
AppVerName={#Nome} {#Versao}
AppPublisher=Escola Estudita
AppSupportURL=https://github.com/joaovictorgn/AutomacaoEstudita
VersionInfoVersion={#Versao}
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
DefaultDirName={localappdata}\Programs\AutomacaoEstudita
DisableDirPage=yes
DisableProgramGroupPage=yes
; Nome criado pelo app enquanto está aberto (main.py): o instalador pede para fechá-lo, em vez de
; encerrá-lo no meio de um disparo
AppMutex=AutomacaoEstudita.Aberto
CloseApplications=no
WizardStyle=modern
SetupIconFile=..\ui\icons\logo_app.ico
UninstallDisplayIcon={app}\{#Programa}
UninstallDisplayName={#Nome}
Compression=lzma2/max
SolidCompression=yes
OutputDir=..\dist
OutputBaseFilename=Instalar_Automacao_Estudita_v{#Versao}

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Componentes da versão anterior que a nova pode não usar mais
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\AutomacaoEstudita\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#Nome}"; Filename: "{app}\{#Programa}"; AppUserModelID: "estudita.automacao.telegram.1"
Name: "{autodesktop}\{#Nome}"; Filename: "{app}\{#Programa}"; AppUserModelID: "estudita.automacao.telegram.1"; Tasks: desktopicon

[Run]
Filename: "{app}\{#Programa}"; Description: "{cm:LaunchProgram,{#Nome}}"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(Etapa: TUninstallStep);
var
  Pasta: String;
begin
  if Etapa <> usPostUninstall then
    Exit;
  Pasta := ExpandConstant('{userappdata}\AutomacaoEstudita');
  if not DirExists(Pasta) then
    Exit;
  if SuppressibleMsgBox('Apagar também o login, os modelos e o histórico deste computador?' + #13#10 + #13#10 +
      'Escolha Não se for instalar o app de novo. Apagar não pode ser desfeito.',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
    if not DelTree(Pasta, True, True, True) then
      MsgBox('Alguns arquivos não puderam ser apagados. A pasta é:' + #13#10 + Pasta, mbError, MB_OK);
end;
