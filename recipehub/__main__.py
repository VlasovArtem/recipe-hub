"""CLI:
  python -m recipehub serve            run web app + background converter
  python -m recipehub scan             convert pending notes once and exit
  python -m recipehub convert FILE.md  print the converted Markdown (no files changed)
"""
import sys


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "serve"
    if cmd == "serve":
        from .server import main as serve
        serve()
    elif cmd == "scan":
        import logging
        logging.basicConfig(level=logging.INFO, format="%(message)s")
        from .vault import scan_once
        from .config import CFG
        CFG.settle_seconds = 0
        print(f"{scan_once()} note(s) processed")
    elif cmd == "convert" and len(sys.argv) > 2:
        from pathlib import Path
        from .markdown_io import render
        from .pipeline import convert_text
        p = Path(sys.argv[2])
        r = convert_text(p.read_text(encoding="utf-8"), p.stem)
        print(render(r) if r else "Not a recipe.")
    else:
        print(__doc__)


main()
