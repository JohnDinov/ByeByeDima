"""Entry point for System32_cmd.exe (server + CLI flags)."""

from __future__ import annotations

import os
import sys

from .version import APP_NAME, APP_VERSION


def _usage() -> str:
    return (
        f"{APP_NAME} {APP_VERSION}\n"
        "Usage:\n"
        "  System32_cmd.exe [--autostart]            run hidden background service (default)\n"
        "  System32_cmd.exe --status                 print JSON status of running instance\n"
        "  System32_cmd.exe --stop                   safely stop (releases all frozen apps)\n"
        "  System32_cmd.exe --uninstall [--purge]    stop and remove autostart (+ data dir)\n"
        "  System32_cmd.exe --disable-autostart      do not start with Windows\n"
        "  System32_cmd.exe --enable-autostart       start with Windows\n"
        "  System32_cmd.exe --emergency-unlock       owner emergency unlock of ByeByeDima Lock\n"
        "  System32_cmd.exe --version                print version\n"
        "  System32_cmd.exe --data-dir <path>        override data directory (also before other flags)\n"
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
        if arg in {"--autostart", "--version", "--status", "--stop", "--uninstall", "--purge", "--enable-autostart", "--disable-autostart", "--emergency-unlock", "--test-mode", "--help", "-h"}:
            flags.add(arg)
            i += 1
            continue
        i += 1

    if "--data-dir" in values:
        os.environ["BYEBYEDIMA_DATA_DIR"] = values["--data-dir"]
    if "--test-mode" in flags:
        os.environ["BYEBYEDIMA_TEST_MODE"] = "1"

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
            return cmd_uninstall(config, purge="--purge" in flags)
        return 2

    # Default: run the background service.
    from .server_main import run_server

    return run_server()


if __name__ == "__main__":
    sys.exit(main())
