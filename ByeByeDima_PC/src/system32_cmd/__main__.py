"""Entry point for WinSysHost.exe (server + CLI flags)."""

from __future__ import annotations

import os
import sys

from .version import APP_NAME, APP_VERSION, SERVICE_EXE


def _usage() -> str:
    return (
        f"{APP_NAME} {APP_VERSION}\n"
        "Usage:\n"
        f"  {SERVICE_EXE} [--autostart]            run hidden background service (default)\n"
        f"  {SERVICE_EXE} --status                 print JSON status of running instance\n"
        f"  {SERVICE_EXE} --stop                   safely stop (releases all frozen apps)\n"
        f"  {SERVICE_EXE} --uninstall [--purge]    stop and remove autostart (+ data dir)\n"
        f"  {SERVICE_EXE} --disable-autostart      do not start with Windows\n"
        f"  {SERVICE_EXE} --enable-autostart       start with Windows\n"
        f"  {SERVICE_EXE} --emergency-unlock       owner emergency unlock of ByeByeDima Lock\n"
        f"  {SERVICE_EXE} --version                print version\n"
        f"  {SERVICE_EXE} --data-dir <path>        override data directory (also before other flags)\n"
    )


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    flags: set[str] = set()
    values: dict[str, str] = {}
    i = 0
    value_flags = {"--data-dir", "--updated-from"}
    while i < len(argv):
        arg = argv[i]
        if arg in value_flags:
            if i + 1 >= len(argv):
                return 2
            values[arg] = argv[i + 1]
            i += 2
            continue
        if arg in {
            "--autostart", "--version", "--status", "--stop", "--uninstall", "--purge",
            "--remove-files", "--enable-autostart", "--disable-autostart", "--emergency-unlock",
            "--test-mode", "--guard", "--help", "-h",
        }:
            flags.add(arg)
            i += 1
            continue
        i += 1

    if "--data-dir" in values:
        os.environ["BYEBYEDIMA_DATA_DIR"] = values["--data-dir"]
    if "--test-mode" in flags:
        os.environ["BYEBYEDIMA_TEST_MODE"] = "1"
    if "--autostart" in flags and "--disable-autostart" in flags:
        # Installer with the autostart task unchecked: run once, persist autostart=false.
        os.environ["BYEBYEDIMA_INSTALL_NO_AUTOSTART"] = "1"
        flags.discard("--disable-autostart")

    if "--guard" in flags:
        from .guardian import run_guard

        return run_guard(argv)

    # CLI flags that must not start the server loop.
    if "--help" in flags or "-h" in flags:
        from .server_main import cli_print

        cli_print(_usage())
        return 0
    if "--version" in flags:
        from .server_main import cli_print

        cli_print(APP_VERSION)
        return 0

    cli = flags & {"--status", "--stop", "--uninstall", "--enable-autostart", "--disable-autostart", "--emergency-unlock"}
    if cli:
        from .config import Config
        from .server_main import cmd_emergency_unlock, cmd_set_autostart, cmd_status, cmd_stop, cmd_uninstall

        if "--enable-autostart" in flags:
            return cmd_set_autostart(True)
        if "--disable-autostart" in flags:
            return cmd_set_autostart(False)
        config = Config()
        if "--emergency-unlock" in flags:
            return cmd_emergency_unlock(config)
        if "--status" in flags:
            return cmd_status(config)
        if "--stop" in flags:
            return cmd_stop(config)
        if "--uninstall" in flags:
            return cmd_uninstall(config, purge="--purge" in flags, remove_files="--remove-files" in flags)
        return 2

    # Default: run the background service.
    from .server_main import run_server

    return run_server()


if __name__ == "__main__":
    sys.exit(main())
