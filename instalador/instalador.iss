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
; O app aberto cria o nome AutomacaoEstudita.Aberto (main.py). Em vez de AppMutex, o [Code] confere
; esse nome: assim a atualização automática (/ATUALIZAR=1) pode esperar o app terminar de fechar.
; Nunca encerra o app à força, no meio de um disparo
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
; Atualização pelo botão "Atualizar agora": abre o app de novo, já na versão nova
Filename: "{app}\{#Programa}"; Flags: nowait; Check: Atualizando

[Code]
const
  NomeAberto = 'AutomacaoEstudita.Aberto';

function Atualizando(): Boolean;
begin
  Result := ExpandConstant('{param:ATUALIZAR|0}') = '1';
end;

{ Enquanto o app estiver aberto, pede para fechá-lo. False = o usuário desistiu. }
function AppFechado(): Boolean;
begin
  Result := True;
  while CheckForMutexes(NomeAberto) do
    if SuppressibleMsgBox('O {#Nome} está aberto. Feche o app e clique em Repetir.',
        mbError, MB_RETRYCANCEL, IDCANCEL) = IDCANCEL then
    begin
      Result := False;
      Exit;
    end;
end;

function InitializeSetup(): Boolean;
var
  Espera: Integer;
begin
  { Na atualização automática, o app acabou de pedir para fechar: espera até 1 minuto }
  if Atualizando() then
    for Espera := 1 to 120 do
    begin
      if not CheckForMutexes(NomeAberto) then
        Break;
      Sleep(500);
    end;
  Result := AppFechado();
end;

function InitializeUninstall(): Boolean;
begin
  Result := AppFechado();
  { Só o botão Sair do app encerra a sessão no Telegram: apagar os arquivos não a encerra }
  if Result and FileExists(ExpandConstant('{userappdata}\AutomacaoEstudita\session.session')) then
    Result := SuppressibleMsgBox('Sua conta do Telegram ainda está conectada neste computador, e desinstalar ' +
      'não encerra essa conexão.' + #13#10 + #13#10 +
      'Se não for usar mais o app aqui, escolha Não, abra o app e clique em Sair. Depois, desinstale.' + #13#10 + #13#10 +
      'Desinstalar mesmo assim?',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDYES) = IDYES;
end;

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
      'Escolha Não se for instalar o app de novo. Apagar não pode ser desfeito.' + #13#10 + #13#10 +
      'Se você não clicou em Sair no app, encerre a sessão também no Telegram, em Configurações > Dispositivos.',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
    if not DelTree(Pasta, True, True, True) then
      MsgBox('Alguns arquivos não puderam ser apagados. A pasta é:' + #13#10 + Pasta, mbError, MB_OK);
end;
