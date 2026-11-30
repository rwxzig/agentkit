"""`python -m agentkit <command>`, with the core's folder on the path (a pinned checkout, or an install)."""
import sys

from .cli import main

sys.exit(main())
