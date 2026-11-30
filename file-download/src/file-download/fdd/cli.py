import argparse
import sys
from . import downloader
from .checksum import verify


def main():
    p = argparse.ArgumentParser(prog="fdd")
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("get")
    g.add_argument("url")
    g.add_argument("-o", "--out")
    g.add_argument("--sha256")
    g.add_argument("--no-resume", action="store_true")
    args = p.parse_args()

    if args.cmd == "get":
        kwargs = {"resume": not args.no_resume}
        if args.out:
            kwargs["dest_dir"] = args.out
        path = downloader.download(args.url, **kwargs)
        print(f"\nsaved: {path}")
        if args.sha256 and not verify(path, args.sha256):
            print("checksum MISMATCH", file=sys.stderr)
            sys.exit(2)
