"""Run the program every day on a Mac, so that the web page is up to date when you open it.

    python -m internship_finder.daily on 08:00     every day at this time, with the settings in this folder
    python -m internship_finder.daily status
    python -m internship_finder.daily off

launchd, the part of macOS that starts programs, does the waiting. If the Mac is asleep at that time, the run starts when
it wakes up; if it is switched off, when you next log in.
"""

import argparse
import json
import os
import plistlib
import shutil
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

NAME = "io.github.internship-finder.daily"
AGENT = Path.home() / "Library/LaunchAgents" / f"{NAME}.plist"
PACKAGE_PARENT = Path(__file__).resolve().parent.parent
TRIES, WAIT = 3, 300        # runs, and the seconds between them
NETWORK_MINUTES = 15        # after waking up, a laptop needs a moment to get online


def agent(folder, at, path):
    """The settings for launchd."""
    hour, minute = parse_time(at)
    return {
        "Label": NAME,
        "ProgramArguments": [sys.executable, "-m", "internship_finder.daily", "run", at, "--folder", str(folder)],
        "StartCalendarInterval": {"Hour": hour, "Minute": minute},
        "RunAtLoad": True,  # at login, for a day on which the Mac was off at that time; run() decides if there is work
        "EnvironmentVariables": {"PATH": path, "PYTHONPATH": str(PACKAGE_PARENT)},
        "ProcessType": "Background",
    }


def parse_time(text):
    hour, _, minute = text.partition(":")
    if not (hour.isdigit() and minute.isdigit() and int(hour) < 24 and int(minute) < 60):
        raise argparse.ArgumentTypeError(f"{text!r} is not a time like 08:00")
    return int(hour), int(minute)


def is_due(now, at, last):
    """Whether today's run is still to be done. last: when a run last ended well."""
    hour, minute = parse_time(at)
    time_today = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return now >= time_today and (last is None or last < time_today)


def last_run(stamp):
    try:
        return datetime.fromisoformat(json.loads(stamp.read_text(encoding="utf-8"))["finished"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def online(host="raw.githubusercontent.com"):
    try:
        socket.create_connection((host, 443), 5).close()
        return True
    except OSError:
        return False


def run(folder, at, start=subprocess.run, now=datetime.now, sleep=time.sleep, is_online=online):
    """Today's run, if it is due. Returns True if the list was made. What the program prints goes to daily.log."""
    stamp = folder / ".cache/daily.json"
    if not is_due(now(), at, last_run(stamp)):
        return False
    for _ in range(NETWORK_MINUTES * 4):
        if is_online():
            break
        sleep(15)
    stamp.parent.mkdir(exist_ok=True)
    # Keeps the Mac from falling asleep in the middle, for as long as the run takes.
    command = [*(["caffeinate", "-i"] if shutil.which("caffeinate") else []), sys.executable, "-m", "internship_finder"]
    with (stamp.parent / "daily.log").open("w", encoding="utf-8") as log:
        for attempt in range(TRIES):
            if attempt:
                sleep(WAIT)
            print(f"--- {now():%Y-%m-%d %H:%M}", file=log, flush=True)
            done = start(command, cwd=folder, stdout=log, stderr=subprocess.STDOUT)
            if done.returncode == 0:
                stamp.write_text(json.dumps({"finished": now().isoformat(timespec="seconds")}), encoding="utf-8")
                return True
    return False


def launchctl(*arguments):
    return subprocess.run(["launchctl", *arguments], capture_output=True, text=True)


def switch_on(folder, at):
    if sys.platform != "darwin":
        sys.exit("this works on a Mac only; on Linux, a cron job with `python -m internship_finder` does the same")
    if not (folder / "config.toml").exists():
        sys.exit(f"there is no config.toml in {folder}")
    claude = shutil.which("claude")  # launchd knows only the system's folders
    path = os.pathsep.join(filter(None, (claude and str(Path(claude).parent), "/usr/bin:/bin:/usr/sbin:/sbin")))
    AGENT.parent.mkdir(parents=True, exist_ok=True)
    switch_off()
    AGENT.write_bytes(plistlib.dumps(agent(folder, at, path)))
    done = launchctl("bootstrap", f"gui/{os.getuid()}", str(AGENT))
    if done.returncode:
        AGENT.unlink()
        sys.exit(f"launchd refused: {done.stderr.strip()}")


def switch_off():
    launchctl("bootout", f"gui/{os.getuid()}/{NAME}")
    AGENT.unlink(missing_ok=True)


def status():
    """One line about the schedule and the last run."""
    if not AGENT.exists():
        return "off"
    arguments = plistlib.loads(AGENT.read_bytes())["ProgramArguments"]
    folder = Path(arguments[-1])
    last = last_run(folder / ".cache/daily.json")
    ran = f"last run {last:%Y-%m-%d %H:%M}" if last else "no run yet"
    return f"every day at {arguments[4]}, in {folder}; {ran}; its messages are in {folder}/.cache/daily.log"


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m internship_finder.daily", description="Run the program every day.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (("on", "run every day at this time"), ("run", "what launchd starts: today's run, if it is due")):
        command = commands.add_parser(name, help=text)
        command.add_argument("at", metavar="HH:MM", help="24-hour clock")
        command.add_argument("--folder", type=Path, default=Path.cwd(), help="where your config.toml is (default: here)")
    commands.add_parser("off", help="stop the daily run")
    commands.add_parser("status", help="when it runs and when it last ran")
    args = parser.parse_args(argv)
    if "at" in args:
        try:
            parse_time(args.at)
        except argparse.ArgumentTypeError as error:
            parser.error(str(error))
    if args.command == "run":
        run(args.folder, args.at)
        return
    if args.command == "on":
        switch_on(args.folder.resolve(), args.at)
    elif args.command == "off":
        switch_off()
    print(status())


if __name__ == "__main__":
    main()
