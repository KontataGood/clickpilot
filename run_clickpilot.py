import sys
from pathlib import Path


def main() -> None:
    if not getattr(sys, "frozen", False):
        sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

    from clickpilot.main import main as start

    start()


if __name__ == "__main__":
    main()
