"""Run the generator from a checkout: `python tools/generate.py --help`.

The generator lives in the package (src/agent_launchpad/generate.py); this keeps the
commands in CI and the docs working without installing anything.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agent_launchpad.generate import main

if __name__ == "__main__":
    sys.exit(main())
