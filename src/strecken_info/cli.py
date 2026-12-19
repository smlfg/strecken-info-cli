import argparse
import sys

from . import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="strecken-info",
        description="DB-InfraGO-Infrastruktur-Lage von strecken-info.de im Terminal.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"strecken-info {__version__}",
    )
    return parser


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    parser.parse_args(argv)
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
