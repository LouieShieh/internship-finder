"""Run the program every day on a Mac, so that the web page is up to date when you open it.

    python -m internship_finder.daily on 08:00     every day at this time, with the settings in this folder
    python -m internship_finder.daily status
    python -m internship_finder.daily off

launchd, the part of macOS that starts programs, does the waiting. If the Mac is asleep at that time, the run starts when
you open it; if it is switched off, when you next log in. If too many postings stay unread, because a site was slow or the
Mac was closed again, another round reads them.
"""

import argparse
import json
import os
import plistlib
import re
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
ROUNDS, TOO_MANY = 3, 0.05  # read again if more than this share of the postings was left, but no more often than this
LEFT = re.compile(r"^job descriptions: \d+ of (\d+) read\b.*, (\d+) left for the next run", re.M)  # printed by cli.py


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


def awake():
    """Whether the Mac is really awake. With its lid closed it wakes up for a few seconds every now and then to fetch mail.
    launchd starts programs then too, but a run would be cut off by the next sleep. The screen stays off in such a
    moment, and macOS leaves "Graphics" out of what the system can do.
    """
    try:
        state = subprocess.run(["pmset", "-g", "systemstate"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return True  # not a Mac
    abilities = re.search(r"Capabilities are: (.*)", state)
    return not abilities or "Graphics" in abilities[1]


def unread(text):
    """The share of the postings that a run left for the next one, going by what it printed."""
    found = LEFT.search(text)
    return int(found[2]) / int(found[1]) if found else 0


def run(folder, at, start=subprocess.run, now=datetime.now, sleep=time.sleep, is_online=online, is_awake=awake):
    """Today's run, if it is due. Returns True if the list was made. What the program prints goes to daily.log."""
    stamp, log = folder / ".cache/daily.json", folder / ".cache/daily.log"
    if not is_due(now(), at, last_run(stamp)):
        return False
    stamp.parent.mkdir(exist_ok=True)
    log.write_text("", encoding="utf-8")
    # Keeps the Mac from falling asleep in the middle, for as long as the run takes.
    command = [*(["caffeinate", "-i"] if shutil.which("caffeinate") else []), sys.executable, "-m", "internship_finder"]

    def note(text):
        with log.open("a", encoding="utf-8") as handle:
            print(f"--- {now():%Y-%m-%d %H:%M} {text}", file=handle)

    def attempt():
        """One run of the program: what it printed, or None if it failed."""
        if not is_awake():
            note("waiting until the Mac is opened")
            while not is_awake():
                sleep(15)
        for _ in range(NETWORK_MINUTES * 4):
            if is_online():
                break
            sleep(15)
        note("start")
        before = log.stat().st_size
        with log.open("a", encoding="utf-8") as handle:
            done = start(command, cwd=folder, stdout=handle, stderr=subprocess.STDOUT)
        return None if done.returncode else log.read_bytes()[before:].decode("utf-8", "replace")

    failed, left = 0, None
    for turn in range(TRIES + ROUNDS - 1):
        if turn:
            sleep(WAIT)
        printed = attempt()
        if printed is None:
            failed += 1
            if failed == TRIES:
                break
            continue
        stamp.write_text(json.dumps({"finished": now().isoformat(timespec="seconds")}), encoding="utf-8")
        rest = unread(printed)
        # Postings are kept for a few days, so another round only asks for the missing ones. It has to get somewhere:
        # some sites never answer.
        if rest <= TOO_MANY or (left is not None and rest > left * 0.8) or turn - failed == ROUNDS - 1:
            return True
        left = rest
        note(f"{rest:.0%} of the postings are unread; another round follows")
    return left is not None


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
