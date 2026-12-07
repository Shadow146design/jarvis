; ==========================================
; J.A.R.V.I.S — Script Inno Setup
; A compiler depuis un dossier CLONE PROPRE du repo (git clone), jamais depuis
; une installation personnelle existante : sinon jarvis_config.json, .env et
; autres fichiers personnels (ignores par git) seraient embarques dans le .exe.
; Compilation : ouvrir ce fichier dans Inno Setup Compiler puis F9 (ou ISCC.exe JARVIS_Setup.iss)
; ==========================================

#define MyAppName "J.A.R.V.I.S"
#define MyAppVersion "1.0"
#define MyAppPublisher "TechEnClair"
#define MyAppURL "https://www.techenclair.fr"

[Setup]
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
DefaultDirName={autopf}\JARVIS
DisableProgramGroupPage=yes
PrivilegesRequired=admin
OutputDir=Output
OutputBaseFilename=JARVIS_Setup
SetupIconFile=jarvis_hd.ico
UninstallDisplayIcon={app}\jarvis_hd.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Files]
Source: "*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion; \
  Excludes: ".git\*,.claude\*,venv\*,frontend\node_modules\*,frontend\dist\*,__pycache__\*,*.pyc,.env,jarvis_config.json,jarvis_conversations.json,jarvis_memoire.json,ObsidianVault\*,unins*.*,Output\*,JARVIS_Setup.iss"

[Run]
Filename: "{app}\install.bat"; WorkingDir: "{app}"; Flags: runascurrentuser waituntilterminated shellexec; Description: "Installer les dependances JARVIS"

[Code]
var
  InfoPage: TInputQueryWizardPage;
  VoicePage: TInputOptionWizardPage;

procedure InitializeWizard;
begin
  InfoPage := CreateInputQueryPage(wpSelectDir,
    'Personnalisation de J.A.R.V.I.S', 'Parlez-nous un peu de vous',
    'Ces informations permettent a votre assistant de s''adresser a vous personnellement. ' +
    'Vous pourrez toujours les modifier plus tard dans jarvis_config.json.');
  InfoPage.Add('Votre prenom :', False);
  InfoPage.Add('Votre age :', False);
  InfoPage.Add('Votre ville :', False);
  InfoPage.Add('Mot de reveil (defaut : jarvis) :', False);
  InfoPage.Values[3] := 'jarvis';

  VoicePage := CreateInputOptionPage(InfoPage.ID,
    'Voix de l''assistant', 'Choisissez la voix de J.A.R.V.I.S',
    'Vous pourrez changer ce reglage plus tard.', True, False);
  VoicePage.Add('Voix masculine');
  VoicePage.Add('Voix feminine');
  VoicePage.SelectedValueIndex := 0;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if CurPageID = InfoPage.ID then
  begin
    if Trim(InfoPage.Values[0]) = '' then
    begin
      MsgBox('Merci d''indiquer votre prenom.', mbError, MB_OK);
      Result := False;
    end;
  end;
end;

function JsonEscape(const S: String): String;
var
  R: String;
begin
  R := S;
  StringChangeEx(R, '\', '\\', True);
  StringChangeEx(R, '"', '\"', True);
  Result := R;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  TemplateA: AnsiString;
  Template, Voice: String;
begin
  if CurStep = ssPostInstall then
  begin
    if VoicePage.SelectedValueIndex = 1 then
      Voice := 'female'
    else
      Voice := 'male';

    LoadStringFromFile(ExpandConstant('{app}\jarvis_config.example.json'), TemplateA);
    Template := String(TemplateA);
    StringChangeEx(Template, '"user_name": ""', '"user_name": "' + JsonEscape(InfoPage.Values[0]) + '"', False);
    StringChangeEx(Template, '"user_age": ""', '"user_age": "' + JsonEscape(InfoPage.Values[1]) + '"', False);
    StringChangeEx(Template, '"user_city": ""', '"user_city": "' + JsonEscape(InfoPage.Values[2]) + '"', False);
    StringChangeEx(Template, '"wake_word": "jarvis"', '"wake_word": "' + JsonEscape(LowerCase(InfoPage.Values[3])) + '"', False);
    StringChangeEx(Template, '"voice": "male"', '"voice": "' + Voice + '"', False);
    SaveStringToFile(ExpandConstant('{app}\jarvis_config.json'), AnsiString(Template), False);

    if not FileExists(ExpandConstant('{app}\.env')) then
      FileCopy(ExpandConstant('{app}\.env.example'), ExpandConstant('{app}\.env'), False);

    SaveStringToFile(ExpandConstant('{app}\.installer_setup_done'), '1', False);
  end;
end;
