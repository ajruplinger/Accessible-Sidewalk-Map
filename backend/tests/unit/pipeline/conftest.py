"""Make `backend/pipeline` importable when tests are started with a bare `pytest` command.

`pip install -e .` only exposes the `app` package, because the pipeline runs from `backend/`
as a script. `python -m pipeline...` finds it through the working directory; pytest does not.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
