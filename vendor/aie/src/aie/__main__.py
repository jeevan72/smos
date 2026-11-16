"""Allow running `python -m aie`."""

from __future__ import annotations

import sys

from aie.assistant import main

sys.exit(main())
