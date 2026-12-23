"""Start VISR from source. Windows: double-click this file (runs with pythonw, no console window).
Linux: start.sh runs it inside VISR's .venv.

The first start (and the first after an update that changes requirements) installs the
Python packages VISR needs; that can take a minute.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

if sys.version_info < (3, 10):
    import visr_bootstrap
    visr_bootstrap.tell("VISR needs Python 3.10 or newer (python.org).")
    sys.exit(1)

import visr_bootstrap  # noqa: E402

problem = visr_bootstrap.folder_problem(HERE)
if problem:
    visr_bootstrap.tell(problem)
    sys.exit(1)
problem = visr_bootstrap.ensure_deps(HERE)
if problem:
    visr_bootstrap.tell("VISR couldn't install its Python packages, so hotkeys may not work:\n\n"
                        f"{problem}\n\nIt will try again next start.")

import visr  # noqa: E402

visr.main(sys.argv[1:])
