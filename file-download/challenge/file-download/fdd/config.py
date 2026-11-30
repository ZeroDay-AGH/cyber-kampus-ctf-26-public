import os

DEFAULT_DIR = os.environ.get("FDD_DIR", os.path.expanduser("~/Downloads/fdd"))
TIMEOUT = int(os.environ.get("FDD_TIMEOUT", "30"))
USER_AGENT = "fdd/0.2 (+https://zero-day.agh)"
