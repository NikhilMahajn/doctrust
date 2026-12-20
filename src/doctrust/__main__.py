"""Allow running DocTrust as ``python -m doctrust``."""

from doctrust.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
