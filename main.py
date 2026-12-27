"""make.fun sandbox entrypoint: copy PREDICTED.json to /output.

The grader runs this offline twice and expects byte-identical output.
Paths can be overridden with BOT_DIR / OUTPUT_DIR for local testing;
the defaults are the sandbox layout (/bot in, /output out).
"""

import os
import shutil
import sys


def main():
    bot_dir = os.environ.get("BOT_DIR", "/bot")
    output_dir = os.environ.get("OUTPUT_DIR", "/output")
    source = os.path.join(bot_dir, "PREDICTED.json")
    if not os.path.isfile(source):
        # Local run from the repository root.
        source = os.path.join(os.path.dirname(os.path.abspath(__file__)), "PREDICTED.json")
    if not os.path.isfile(source):
        print("PREDICTED.json not found", file=sys.stderr)
        return 1
    os.makedirs(output_dir, exist_ok=True)
    shutil.copyfile(source, os.path.join(output_dir, "PREDICTED.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
