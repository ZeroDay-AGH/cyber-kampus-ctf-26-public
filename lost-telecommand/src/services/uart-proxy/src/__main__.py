"""UART proxy verifier entry point."""

from __future__ import annotations

import asyncio
import logging
import sys

from config import ConfigurationError, Settings
from proxy import run_proxy


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )
    try:
        settings = Settings.from_env()
    except ConfigurationError as err:
        print(f"verifier: {err}", file=sys.stderr)
        raise SystemExit(1) from err
    try:
        asyncio.run(run_proxy(settings))
    except KeyboardInterrupt:
        raise SystemExit(0) from None


if __name__ == "__main__":
    main()
