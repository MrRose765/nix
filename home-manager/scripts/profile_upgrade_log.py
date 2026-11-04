#!/usr/bin/env python3
import datetime as dt
import re
from argparse import ArgumentParser
from collections import defaultdict
from pathlib import Path

RESTORING_LINE = "[INFO]::Restoring: "
ANALYZING_LINE = "Analyzing the database: "
UNIT_TESTS_RE = re.compile(r"^\s+(?P<step_name>\w+ unit tests)$")
MAJOR_VERSION_UPGRADE_RE = re.compile(r"^\s+(?P<step_name>Upgrading to \S+)$")
DATE_RE = re.compile(r"^(?P<datetime>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})")
SCRIPT_START_RE = re.compile(r" odoo\.modules\.migration: module (?P<module>\w+):.+?\[.+\] ")
SCRIPT_END_RE = re.compile(r" odoo\.modules\.(?!migration)\w+:")


def get_args():
    parser = ArgumentParser()
    parser.add_argument("log_file", type=str, help="Log file to profile")
    parser.add_argument(
        "--delta-threshold",
        type=int,
        help="Ignore lines/scripts who take less than the provided value, in seconds",
        default=60,
    )
    parser.add_argument("--top-lines", type=int, help="Number of slowest lines to report about", default=20)
    parser.add_argument("--top-scripts", type=int, help="Number of slowest scripts to report about", default=20)
    parser.add_argument(
        "--top-modules", type=int, help="Number of slowest modules to upgrade to report about", default=5
    )
    return parser.parse_args()


def get_logs(fname):
    logs = Path(fname).read_text()
    try:
        # logs from reprocessed requests are concatenated, only parse last one
        last_request_start_idx = logs.rindex("\n[INFO]::Restoring: ") + 1
    except ValueError:
        last_request_start_idx = 0
    return logs[last_request_start_idx:].splitlines()


def profile_logs(log_lines, delta_threshold):
    def wrap_script():
        if current_script is not None:
            script_delta = int((new_dt - current_script[1]).total_seconds())
            time_by_module[current_script[2]] += script_delta
            if script_delta > delta_threshold:
                slow_scripts.append((script_delta, current_script[0]))

    def wrap_step():
        if current_step is not None:
            time_by_step[current_step[0]] = last_dt - current_step[1]

    slow_lines = []
    slow_scripts = []
    time_by_module = defaultdict(int)
    time_by_step = {}

    last_line = last_dt = current_script = current_step = None

    for line in log_lines:
        if line.startswith(RESTORING_LINE):
            time_by_step["Restoring db"] = line.replace(RESTORING_LINE, "")
            continue

        if line.startswith(ANALYZING_LINE):
            time_by_step["Analyzing db"] = line.replace(ANALYZING_LINE, "")
            continue

        step_match = UNIT_TESTS_RE.match(line) or MAJOR_VERSION_UPGRADE_RE.match(line)
        if step_match:
            wrap_script()
            current_script = None
            wrap_step()
            current_step = (step_match["step_name"], last_dt)
            continue

        date_match = DATE_RE.match(line)
        if not date_match:
            continue
        new_dt = dt.datetime.fromisoformat(date_match["datetime"])

        if last_line is not None:
            delta = int((new_dt - last_dt).total_seconds())
            if delta > delta_threshold:
                slow_lines.append((delta, last_line))

        if match_script_start := SCRIPT_START_RE.search(line):
            wrap_script()
            current_script = (line, new_dt, match_script_start["module"])
        elif SCRIPT_END_RE.search(line):
            wrap_script()
            current_script = None

        last_line = line
        last_dt = new_dt

    wrap_script()
    wrap_step()

    slow_modules = [(time, module) for module, time in time_by_module.items()]

    return slow_lines, slow_scripts, slow_modules, time_by_step


def get_topn_section(data, topn, name):
    if topn > 0 and data:
        return f"Slowest {name}:\n\n" + "\n".join(f"{time:>6}s - {line}" for time, line in sorted(data)[:-topn:-1])
    return None


def main(args):
    slow_lines, slow_scripts, slow_modules, time_by_step = profile_logs(get_logs(args.log_file), args.delta_threshold)

    print(  # noqa: T201
        "\n\n".join(
            section
            for section in [
                get_topn_section(slow_scripts, args.top_scripts, "upgrade scripts"),
                get_topn_section(slow_lines, args.top_lines, "log lines"),
                get_topn_section(slow_modules, args.top_modules, "modules to upgrade"),
                "Breakdown by step\n\n" + "\n".join(f"{step!r:<25} took {time}" for step, time in time_by_step.items())
                if time_by_step
                else None,
            ]
            if section
        )
    )


if __name__ == "__main__":
    main(get_args())
