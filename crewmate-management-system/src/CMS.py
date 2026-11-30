#!/usr/bin/env python3
import ast
import sys
from types import SimpleNamespace

# key -> label shown in the record view
PARAMETERS = {
    "callsign":        "Callsign",
    "age":             "Age (yrs)",
    "rank":            "Rank",
    "department":      "Department",
    "deployment_time": "Deployment time (days)",
    "avg_task_time":   "Avg task time (s)",
    "tasks_completed": "Tasks completed",
    "station":         "Assigned station",
    "clearance":       "Clearance level",
    "status":          "Status",
}

# Every field is stored as text, exactly as the console returns it.
RECORDS = {
    "red": {
        "callsign": "RD-01", "age": "34", "rank": "captain",
        "department": "command", "deployment_time": "412",
        "avg_task_time": "18.4", "tasks_completed": "1287",
        "station": "navigation", "clearance": "5", "status": "active",
    },
    "blue": {
        "callsign": "BL-02", "age": "29", "rank": "lieutenant",
        "department": "engineering", "deployment_time": "365",
        "avg_task_time": "22.7", "tasks_completed": "1043",
        "station": "upper engine", "clearance": "4", "status": "active",
    },
    "green": {
        "callsign": "GR-03", "age": "41", "rank": "chief medic",
        "department": "xenobiology", "deployment_time": "298",
        "avg_task_time": "31.2", "tasks_completed": "764",
        "station": "medbay", "clearance": "4", "status": "active",
    },
    "yellow": {
        "callsign": "YL-04", "age": "26", "rank": "technician",
        "department": "maintenance", "deployment_time": "187",
        "avg_task_time": "15.9", "tasks_completed": "902",
        "station": "electrical", "clearance": "2", "status": "active",
    },
    "orange": {
        "callsign": "OR-05", "age": "38", "rank": "quartermaster",
        "department": "logistics", "deployment_time": "240",
        "avg_task_time": "27.3", "tasks_completed": "655",
        "station": "storage", "clearance": "3", "status": "on leave",
    },
    "lime": {
        "callsign": "LM-06", "age": "23", "rank": "cadet",
        "department": "security", "deployment_time": "12",
        "avg_task_time": "47.5", "tasks_completed": "9",
        "station": "cafeteria/admin", "clearance": "1",
        "status": "under review",
    },
}

CREW = {color: SimpleNamespace(**record) for color, record in RECORDS.items()}

ALLOWED_NAMES = {"open", *CREW}

ALLOWED_NODES = (
    ast.Expression,
    ast.Call,
    ast.Attribute,
    ast.Subscript,
    ast.Slice,
    ast.Load,
    ast.BinOp,
    ast.Add,
    ast.Name,
    ast.Constant,
)

BANNER = r"""
         .-----.
        / .---. \         Crewmate Management System
        | |   | |\        central personnel console
        | '---' | |
        |       | |       crew           list crewmates
        |  ___  |/        <crewmate>     show a crewmate's record
        | |   | |         <crewmate>.<parameter>
        | |   | |                        query a single parameter
        '-'   '-'         help           show this screen
                          exit           close the session

    For debugging purposes function open() is allowed
"""


def validate(tree: ast.AST):
    for node in ast.walk(tree):
        if not isinstance(node, ALLOWED_NODES):
            return f"node type {type(node).__name__}"
        if isinstance(node, ast.Name) and node.id not in ALLOWED_NAMES:
            return f"name {node.id!r}"
        if isinstance(node, ast.Attribute) and node.attr.startswith("_"):
            return f"attribute {node.attr!r}"
        if isinstance(node, ast.Constant) and not isinstance(node.value, int):
            return "only integer literals are allowed"
    return None


def run_line(code: str, env=None) -> str:
    try:
        tree = ast.parse(code, mode="eval")
    except SyntaxError as e:
        return f"[!] SyntaxError: {e.msg}"

    reason = validate(tree)
    if reason is not None:
        return f"[!] not allowed: {reason}"

    if env is None:
        env = {"__builtins__": {}, "open": open, **CREW}

    try:
        return repr(eval(compile(tree, "<cms>", "eval"), env))
    except Exception as e:
        return f"[!] {type(e).__name__}: {e}"


def show_crew() -> str:
    lines = ["", "  Crewmates on file:"]
    for color, record in RECORDS.items():
        lines.append(f"    {color:<8}{record['callsign']:<8}{record['rank']}")
    lines.append("")
    lines.append("  Type a crewmate's name to open their record.")
    return "\n".join(lines)


def show_record(color: str) -> str:
    width = 66
    lines = ["", f"  .--[ {color} ]" + "-" * (width - 6 - len(color)) + "."]
    for key, label in PARAMETERS.items():
        name = f"{color}.{key}"
        row = f"  {name:<24}{label:<24}{RECORDS[color][key]}"
        lines.append(f"  |{row:<{width}}|")
    lines.append("  '" + "-" * width + "'")
    lines.append(f"  Query a parameter with e.g. {color}.department")
    return "\n".join(lines)


def handle(line: str) -> str:
    command = line.lower()
    if command == "help":
        return BANNER
    if command == "crew":
        return show_crew()
    if command in RECORDS:
        return show_record(command)
    return run_line(line)


def main():
    print(BANNER)
    print(show_crew())
    sys.stdout.flush()
    while True:
        try:
            line = input("\nඞ> ").strip()
        except EOFError:
            break
        if not line:
            continue
        if line.lower() == "exit":
            break
        print(handle(line))
        sys.stdout.flush()
    print("\n  Session closed.")
    sys.stdout.flush()


if __name__ == "__main__":
    main()
