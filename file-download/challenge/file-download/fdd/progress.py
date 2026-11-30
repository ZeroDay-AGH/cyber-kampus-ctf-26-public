import sys


def render(done, total, width=30):
    if not total:
        return f"{done} bytes"
    frac = min(done / total, 1.0)
    fill = int(width * frac)
    return f"[{'#' * fill}{'.' * (width - fill)}] {frac * 100:5.1f}%"


def show(done, total):
    sys.stderr.write("\r" + render(done, total))
    sys.stderr.flush()
