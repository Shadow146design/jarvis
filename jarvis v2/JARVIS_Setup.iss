; ==========================================
; J.A.R.V.I.S — Script Inno Setup
; A compiler depuis un dossier CLONE PROPRE du repo (git clone), jamais depuis
; une installation personnelle existante : sinon jarvis_config.json, .env et
; autres fichiers personnels (ignores par git) seraient embarques dans le .exe.
; Compilation : ouvrir ce fichier dans Inno Setup Compiler puis F9 (ou ISCC.exe JARVIS_Setup.iss)
; ==========================================

#define MyAppName "J.A.R.V.I.S"
#define MyAppVersion "8.5"
#define MyAppPublisher "Shadow"
#define MyAppURL "https://www.shadow.fr"

[Setup]
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
; Installation pour l'utilisateur courant : AUCUN droit administrateur requis.
; Dossier par defaut : %LOCALAPPDATA%\Programs\JARVIS
DefaultDirName={userpf}\JARVIS
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=Output
OutputBaseFilename=JARVIS_Setup
SetupIconFile=jarvis_hd.ico
UninstallDisplayIcon={app}\jarvis_hd.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "desktopicon"; Description: "Creer un raccourci JARVIS sur le Bureau"; GroupDescription: "Raccourcis :"
Name: "startmenuicon"; Description: "Ajouter JARVIS au menu Demarrer"; GroupDescription: "Raccourcis :"

[Files]
Source: "*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion; \
  Excludes: ".git\*,.claude\*,venv\*,frontend\node_modules\*,frontend\dist\*,__pycache__\*,*.pyc,.env,jarvis_config.json,jarvis_conversations.json,jarvis_memoire.json,ObsidianVault\*,unins0*.*,Output\*,JARVIS_Setup.iss"

[Icons]
Name: "{userdesktop}\JARVIS"; Filename: "{app}\DEMARRER_JARVIS.bat"; WorkingDir: "{app}"; IconFilename: "{app}\jarvis_hd.ico"; Tasks: desktopicon
Name: "{userprograms}\JARVIS"; Filename: "{app}\DEMARRER_JARVIS.bat"; WorkingDir: "{app}"; IconFilename: "{app}\jarvis_hd.ico"; Tasks: startmenuicon

[Run]
; Les reponses de l'utilisateur (jarvis_config.json + .env) sont ecrites juste AVANT install.bat (BeforeInstall).
; Mode normal : fenetre interactive. Mode silencieux (/SILENT, /VERYSILENT) : install.bat /auto sans pauses.
Filename: "{app}\install.bat"; WorkingDir: "{app}"; Flags: waituntilterminated shellexec skipifsilent; Description: "Installer les dependances JARVIS"; BeforeInstall: WriteUserSettings
Filename: "{app}\install.bat"; Parameters: "/auto"; WorkingDir: "{app}"; Flags: waituntilterminated shellexec skipifnotsilent; Description: "Installer les dependances JARVIS"; BeforeInstall: WriteUserSettings

[Code]
var
  InfoPage: TInputQueryWizardPage;
  VoicePage: TInputOptionWizardPage;
  AIKeysPage: TInputQueryWizardPage;
  ServicesPage: TInputQueryWizardPage;
  MusicPage: TInputQueryWizardPage;
  SettingsWritten: Boolean;
  EnvPrefilled: Boolean;

{ ---------- Pages de questions ---------- }

procedure InitializeWizard;
begin
  SettingsWritten := False;
  EnvPrefilled := False;

  InfoPage := CreateInputQueryPage(wpSelectDir,
    'Personnalisation de J.A.R.V.I.S', 'Parlez-nous un peu de vous',
    'Ces informations permettent a votre assistant de s''adresser a vous personnellement. ' +
    'Vous pourrez toujours les modifier plus tard dans jarvis_config.json.');
  InfoPage.Add('Votre prenom :', False);
  InfoPage.Add('Votre age :', False);
  InfoPage.Add('Votre ville :', False);
  InfoPage.Add('Mot de reveil (defaut : jarvis) :', False);
  // Valeurs pre-remplies possibles en ligne de commande :
  //   JARVIS_Setup.exe /PRENOM="Kevin" /AGE="17" /VILLE="Paris" /WAKE="jarvis"
  InfoPage.Values[0] := ExpandConstant('{param:PRENOM|}');
  InfoPage.Values[1] := ExpandConstant('{param:AGE|}');
  InfoPage.Values[2] := ExpandConstant('{param:VILLE|}');
  InfoPage.Values[3] := ExpandConstant('{param:WAKE|jarvis}');

  VoicePage := CreateInputOptionPage(InfoPage.ID,
    'Voix de l''assistant', 'Choisissez la voix de J.A.R.V.I.S',
    'Vous pourrez changer ce reglage plus tard.', True, False);
  VoicePage.Add('Voix masculine');
  VoicePage.Add('Voix feminine');
  VoicePage.SelectedValueIndex := 0;

  AIKeysPage := CreateInputQueryPage(VoicePage.ID,
    'Cles API - Intelligence artificielle', 'Le cerveau de J.A.R.V.I.S',
    'Collez vos cles API (clic droit > Coller ou Ctrl+V). La cle Gemini est indispensable, les autres sont optionnelles.' + #13#10 +
    'Gemini (gratuit) : aistudio.google.com/apikey   -   Groq (gratuit) : console.groq.com' + #13#10 +
    'Laissez vide pour remplir plus tard dans les parametres de JARVIS.');
  AIKeysPage.Add('Cle Gemini (GEMINI_API_KEY) - indispensable :', False);
  AIKeysPage.Add('Cle Groq (GROQ_API_KEY) - optionnelle :', False);
  AIKeysPage.Add('Cle Mistral (MISTRAL_API_KEY) - optionnelle :', False);
  AIKeysPage.Add('Cle Anthropic / Claude (ANTHROPIC_API_KEY) - optionnelle :', False);

  ServicesPage := CreateInputQueryPage(AIKeysPage.ID,
    'Cles API - Services', 'Recherche, YouTube, Grok et maison connectee',
    'Toutes ces cles sont optionnelles : laissez vide ce que vous n''utilisez pas.');
  ServicesPage.Add('Cle YouTube Data API (YOUTUBE_API_KEY) :', False);
  ServicesPage.Add('Cle xAI / Grok (XAI_API_KEY) :', False);
  ServicesPage.Add('Cle SerpAPI - recherche web (SERPAPI_API_KEY) :', False);
  ServicesPage.Add('Home Assistant - adresse (HA_URL, ex : http://192.168.1.10:8123) :', False);
  ServicesPage.Add('Home Assistant - jeton (HA_TOKEN) :', False);

  MusicPage := CreateInputQueryPage(ServicesPage.ID,
    'Musique', 'Ce que JARVIS lance quand vous dites "mets de la musique"',
    'Optionnel. Spotify : clic droit sur une playlist > Partager > Copier l''URI Spotify.');
  MusicPage.Add('URI de playlist Spotify (SPOTIFY_MUSIQUE_URI) :', False);
  MusicPage.Add('URL YouTube de musique (YOUTUBE_MUSIQUE_URL) :', False);
end;

{ ---------- Lecture / ecriture du fichier .env ---------- }

function EnvGetValue(const Lines: TArrayOfString; const Key: String): String;
var
  I: Integer;
  Prefix: String;
begin
  Result := '';
  Prefix := Key + '=';
  for I := 0 to GetArrayLength(Lines) - 1 do
    if Pos(Prefix, Trim(Lines[I])) = 1 then
    begin
      Result := Trim(Copy(Trim(Lines[I]), Length(Prefix) + 1, MaxInt));
      // Valeurs "modele" generees par install.bat = considerees comme vides
      if (Pos('VOTRE_', Result) = 1) or (Pos('192.168.1.XX', Result) > 0) then
        Result := '';
      Exit;
    end;
end;

procedure PrefillFromExistingEnv;
var
  Lines: TArrayOfString;
  EnvFile: String;
begin
  // En cas de reinstallation : on reprend les cles deja presentes dans le .env existant
  EnvFile := AddBackslash(WizardDirValue) + '.env';
  if not LoadStringsFromFile(EnvFile, Lines) then
    Exit;
  if AIKeysPage.Values[0] = '' then AIKeysPage.Values[0] := EnvGetValue(Lines, 'GEMINI_API_KEY');
  if AIKeysPage.Values[1] = '' then AIKeysPage.Values[1] := EnvGetValue(Lines, 'GROQ_API_KEY');
  if AIKeysPage.Values[2] = '' then AIKeysPage.Values[2] := EnvGetValue(Lines, 'MISTRAL_API_KEY');
  if AIKeysPage.Values[3] = '' then AIKeysPage.Values[3] := EnvGetValue(Lines, 'ANTHROPIC_API_KEY');
  if ServicesPage.Values[0] = '' then ServicesPage.Values[0] := EnvGetValue(Lines, 'YOUTUBE_API_KEY');
  if ServicesPage.Values[1] = '' then ServicesPage.Values[1] := EnvGetValue(Lines, 'XAI_API_KEY');
  if ServicesPage.Values[2] = '' then ServicesPage.Values[2] := EnvGetValue(Lines, 'SERPAPI_API_KEY');
  if ServicesPage.Values[3] = '' then ServicesPage.Values[3] := EnvGetValue(Lines, 'HA_URL');
  if ServicesPage.Values[4] = '' then ServicesPage.Values[4] := EnvGetValue(Lines, 'HA_TOKEN');
  if MusicPage.Values[0] = '' then MusicPage.Values[0] := EnvGetValue(Lines, 'SPOTIFY_MUSIQUE_URI');
  if MusicPage.Values[1] = '' then MusicPage.Values[1] := EnvGetValue(Lines, 'YOUTUBE_MUSIQUE_URL');
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if (CurPageID = AIKeysPage.ID) and (not EnvPrefilled) then
  begin
    PrefillFromExistingEnv;
    EnvPrefilled := True;
  end;
end;

procedure EnvSetValue(var Lines: TArrayOfString; const Key, Value: String);
var
  I, N: Integer;
  Prefix, V: String;
begin
  V := Trim(Value);
  if V = '' then
    Exit;  // champ laisse vide : on ne touche pas a la valeur existante
  Prefix := Key + '=';
  N := GetArrayLength(Lines);
  for I := 0 to N - 1 do
    if Pos(Prefix, Trim(Lines[I])) = 1 then
    begin
      Lines[I] := Prefix + V;
      Exit;
    end;
  SetArrayLength(Lines, N + 1);
  Lines[N] := Prefix + V;
end;

{ ---------- Validation ---------- }

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if WizardSilent then
    Exit;
  if CurPageID = InfoPage.ID then
  begin
    if Trim(InfoPage.Values[0]) = '' then
    begin
      MsgBox('Merci d''indiquer votre prenom.', mbError, MB_OK);
      Result := False;
    end;
  end
  else if CurPageID = AIKeysPage.ID then
  begin
    if Trim(AIKeysPage.Values[0]) = '' then
      Result := MsgBox('Sans cle Gemini, JARVIS ne pourra pas repondre.' + #13#10 +
        'Vous pourrez l''ajouter plus tard dans les parametres de JARVIS.' + #13#10#13#10 +
        'Continuer sans cle Gemini ?', mbConfirmation, MB_YESNO) = IDYES;
  end;
end;

function JsonEscape(const S: String): String;
var
  I, C: Integer;
begin
  // Sortie 100% ASCII : les accents (prenom, ville...) deviennent \uXXXX.
  // Le fichier est donc lisible en UTF-8 quel que soit l'encodage d'ecriture
  // (avant : ecrit en ANSI -> json.load echouait et la config etait ignoree).
  Result := '';
  for I := 1 to Length(S) do
  begin
    C := Ord(S[I]);
    if S[I] = '\' then
      Result := Result + '\\'
    else if S[I] = '"' then
      Result := Result + '\"'
    else if (C < 32) or (C > 126) then
      Result := Result + Format('\u%.4x', [C])
    else
      Result := Result + S[I];
  end;
end;

{ ---------- Ecriture des reglages (avant install.bat) ---------- }

procedure WriteUserSettings;
var
  TemplateA: AnsiString;
  Template, Voice, Wake, EnvFile, Prenom: String;
  Lines: TArrayOfString;
begin
  if SettingsWritten then
    Exit;
  SettingsWritten := True;

  { jarvis_config.json }
  if VoicePage.SelectedValueIndex = 1 then
    Voice := 'female'
  else
    Voice := 'male';
  Wake := Trim(LowerCase(InfoPage.Values[3]));
  if Wake = '' then
    Wake := 'jarvis';

  LoadStringFromFile(ExpandConstant('{app}\jarvis_config.example.json'), TemplateA);
  Template := String(TemplateA);
  Prenom := Trim(InfoPage.Values[0]);
  if Length(Prenom) > 0 then
    Prenom := Uppercase(Copy(Prenom, 1, 1)) + Copy(Prenom, 2, MaxInt);
  StringChangeEx(Template, '"user_name": ""', '"user_name": "' + JsonEscape(Prenom) + '"', False);
  StringChangeEx(Template, '"user_age": ""', '"user_age": "' + JsonEscape(Trim(InfoPage.Values[1])) + '"', False);
  StringChangeEx(Template, '"user_city": ""', '"user_city": "' + JsonEscape(Trim(InfoPage.Values[2])) + '"', False);
  StringChangeEx(Template, '"wake_word": "jarvis"', '"wake_word": "' + JsonEscape(Wake) + '"', False);
  StringChangeEx(Template, '"voice": "male"', '"voice": "' + Voice + '"', False);
  SaveStringToFile(ExpandConstant('{app}\jarvis_config.json'), AnsiString(Template), False);

  { .env : on part du .env existant (reinstallation) ou du modele .env.example }
  EnvFile := ExpandConstant('{app}\.env');
  if not FileExists(EnvFile) then
    FileCopy(ExpandConstant('{app}\.env.example'), EnvFile, False);
  if not LoadStringsFromFile(EnvFile, Lines) then
    SetArrayLength(Lines, 0);

  EnvSetValue(Lines, 'GEMINI_API_KEY', AIKeysPage.Values[0]);
  EnvSetValue(Lines, 'GROQ_API_KEY', AIKeysPage.Values[1]);
  EnvSetValue(Lines, 'MISTRAL_API_KEY', AIKeysPage.Values[2]);
  EnvSetValue(Lines, 'ANTHROPIC_API_KEY', AIKeysPage.Values[3]);
  EnvSetValue(Lines, 'YOUTUBE_API_KEY', ServicesPage.Values[0]);
  EnvSetValue(Lines, 'XAI_API_KEY', ServicesPage.Values[1]);
  EnvSetValue(Lines, 'SERPAPI_API_KEY', ServicesPage.Values[2]);
  EnvSetValue(Lines, 'HA_URL', ServicesPage.Values[3]);
  EnvSetValue(Lines, 'HA_TOKEN', ServicesPage.Values[4]);
  EnvSetValue(Lines, 'SPOTIFY_MUSIQUE_URI', MusicPage.Values[0]);
  EnvSetValue(Lines, 'YOUTUBE_MUSIQUE_URL', MusicPage.Values[1]);
  // UTF-8 SANS BOM : SaveStringsToFile ecrivait en ANSI (cp1252) et le tiret
  // de l'en-tete devenait l'octet 0x97 -> python-dotenv plantait au demarrage.
  SaveStringsToUTF8FileWithoutBOM(EnvFile, Lines, False);

  SaveStringToFile(ExpandConstant('{app}\.installer_setup_done'), '1', False);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  // Filet de securite si aucune entree [Run] n'a ete executee
  if CurStep = ssPostInstall then
    WriteUserSettings;
end;
