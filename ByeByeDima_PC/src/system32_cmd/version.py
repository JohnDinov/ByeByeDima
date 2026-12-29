APP_VERSION = "2.3.0"
APP_NAME = "WinSysHost"
PRODUCT_NAME = "ByeByeDima"
API_VERSION = 2
AUTO_PAIR_PROTOCOL = 2

# Neutral Windows-style component names (v2.3.0+). The old System32_cmd* names are
# kept only as compatibility aliases for the update package / legacy migration.
SERVICE_EXE = "WinSysHost.exe"
UPDATER_EXE = "WinSysHostUpd.exe"
UI_EXE = "WinSysHostUI.exe"
PACKAGE_FILES = (SERVICE_EXE, UPDATER_EXE, UI_EXE)

LEGACY_SERVICE_EXE = "System32_cmd.exe"
LEGACY_UPDATER_EXE = "System32_cmd_updater.exe"
LEGACY_UI_EXE = "System32_cmd_lock.exe"
LEGACY_PACKAGE_FILES = (LEGACY_SERVICE_EXE, LEGACY_UPDATER_EXE, LEGACY_UI_EXE)

DATA_DIR_NAME = "WinSysHost"
LEGACY_DATA_DIR_NAME = "System32_cmd"
INSTALL_DIR_NAME = "WinSysHost"
LEGACY_INSTALL_DIR_NAME = "System32_cmd"
RUN_VALUE = "WinSysHost"
LEGACY_RUN_VALUE = "System32_cmd"
TASK_NAME = "WinSysHost Maintenance"
STARTUP_LNK = "WinSysHost.lnk"
