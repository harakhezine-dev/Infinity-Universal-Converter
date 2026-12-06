; Per-user NSIS installer. It intentionally does not touch application data,
; conversion outputs, any previous converter, or user-selected document folders.

!include "MUI2.nsh"
!include "LogicLib.nsh"

!ifndef APP_VERSION
  !error "APP_VERSION must be passed by the build workflow"
!endif
!ifndef DIST_DIR
  !error "DIST_DIR must be passed by the build workflow"
!endif
!ifndef OUTPUT_DIR
  !error "OUTPUT_DIR must be passed by the build workflow"
!endif
!ifndef ICON_FILE
  !error "ICON_FILE must be passed by the build workflow"
!endif

!define PRODUCT_NAME "Infinity Universal Converter"
!define PRODUCT_SHORT_NAME "IUC"
!define PUBLISHER "Aung Myint Mo"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\IUC"

Name "${PRODUCT_NAME} ${APP_VERSION}"
OutFile "${OUTPUT_DIR}\IUC-Setup-${APP_VERSION}.exe"
InstallDir "$LOCALAPPDATA\Programs\IUC"
RequestExecutionLevel user
SetShellVarContext current
SetCompressor /SOLID lzma
ShowInstDetails show
ShowUninstDetails show
Unicode true

VIProductVersion "${APP_VERSION}.0"
VIAddVersionKey /LANG=1033 "ProductName" "${PRODUCT_NAME}"
VIAddVersionKey /LANG=1033 "CompanyName" "${PUBLISHER}"
VIAddVersionKey /LANG=1033 "FileDescription" "IUC per-user installer"
VIAddVersionKey /LANG=1033 "FileVersion" "${APP_VERSION}"
VIAddVersionKey /LANG=1033 "ProductVersion" "${APP_VERSION}"
VIAddVersionKey /LANG=1033 "LegalCopyright" "Copyright (c) Aung Myint Mo"

!define MUI_ABORTWARNING
!define MUI_ICON "${ICON_FILE}"
!define MUI_UNICON "${ICON_FILE}"
!define MUI_FINISHPAGE_RUN "$INSTDIR\IUC.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Launch Infinity Universal Converter"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "English"

Section "Install IUC" SEC_INSTALL
  SetShellVarContext current
  SetOutPath "$INSTDIR"
  File /r "${DIST_DIR}\*"

  WriteUninstaller "$INSTDIR\Uninstall.exe"

  CreateDirectory "$SMPROGRAMS\Infinity Universal Converter"
  CreateShortCut "$SMPROGRAMS\Infinity Universal Converter\IUC.lnk" "$INSTDIR\IUC.exe" "" "$INSTDIR\IUC.exe" 0
  CreateShortCut "$DESKTOP\IUC.lnk" "$INSTDIR\IUC.exe" "" "$INSTDIR\IUC.exe" 0

  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "${PRODUCT_NAME}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "Publisher" "${PUBLISHER}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\IUC.exe"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" "$\"$INSTDIR\Uninstall.exe$\" /uninstall"
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1
SectionEnd

Function un.onInit
  SetShellVarContext current
  MessageBox MB_ICONQUESTION|MB_YESNO|MB_DEFBUTTON2 "Remove Infinity Universal Converter from this Windows account?" IDYES +2
  Abort
FunctionEnd

Section "Uninstall"
  SetShellVarContext current

  Delete "$DESKTOP\IUC.lnk"
  Delete "$SMPROGRAMS\Infinity Universal Converter\IUC.lnk"
  RMDir "$SMPROGRAMS\Infinity Universal Converter"

  DeleteRegKey HKCU "${UNINSTALL_KEY}"

  ; Only the installer-owned $INSTDIR is recursively removed.
  ; %LOCALAPPDATA%\InfinityUniversalConverter and user output folders are never deleted.
  RMDir /r "$INSTDIR"
SectionEnd
