# Runs a calc script with a fixture config taking precedence over the user's
# own config.py:  python3 tests/_run.py <fixture_dir> <script>

import runpy
import sys
from pathlib import Path

fixture_dir, script = sys.argv[1], Path(sys.argv[2]).resolve()
sys.path[:0] = [fixture_dir, str(script.parent)]
sys.argv = [str(script)]
runpy.run_path(str(script), run_name="__main__")
