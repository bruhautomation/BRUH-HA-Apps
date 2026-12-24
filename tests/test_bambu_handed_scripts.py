"""A design script from outside is checked before the app runs it.

`add_part` takes Python from Claude over the internet (brAIn's Claude
connector) and the app runs it beside the printers' access codes, so a script
that reaches a file, a process or the interpreter must be refused, and the
make-a-thing skill's own scripts must not be.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

PANEL = Path(__file__).resolve().parents[1] / "bruh-bambu-studio" / "panel"


@pytest.fixture(scope="module")
def handed():
    before, path = dict(sys.modules), list(sys.path)
    for name in ("design", "library", "prefs", "bambu", "bambu_atomic"):
        for loaded in [m for m in sys.modules if m.split(".")[0] == name]:
            del sys.modules[loaded]
    sys.path.insert(0, str(PANEL))
    try:
        from design import handed as module
        yield module
    finally:
        sys.path[:] = path
        for name in set(sys.modules) - set(before):
            del sys.modules[name]
        sys.modules.update(before)


@pytest.mark.parametrize("line", [
    "import os",
    "import numpy.f2py",
    "from numpy import loadtxt",
    "np.fromfile('/data/secrets/codes.json')",
    "np.savetxt('/config/x', [1])",
    "cq.exporters.export(1, '/config/x')",
    "cq.cqgi.parse('x')",
    "cadkit.os.system('x')",
    "typing.get_type_hints(NAME)",
    "().__class__",
    "open('/data/secrets/codes.json')",
    "x = 1; import sys; sys.exit()",
])
def test_a_script_that_reaches_past_geometry_is_refused(handed, line):
    script = f"import cadquery as cq, cadkit, typing\nimport numpy as np\nNAME = 'x'\n{line}\n"
    assert handed.refused(handed.prepare(script))


def test_the_make_a_thing_skills_script_is_taken_as_it_is_written(handed):
    script = handed.prepare('''"""A plate."""
import math, sys
sys.path.insert(0, "/tmp/create-a-thing/scripts")  # build.py also adds this
import cadquery as cq
from cadkit import (thread_spec, validate,
                    print_report, export_all)
NAME = "Plate"  # kept
PARTS = {"Plate": cq.Workplane("XY").box(10, 10, 2, centered=(True, True, False))}
if __name__ == "__main__":
    print_report(validate(PARTS))
''')
    assert handed.refused(script) == ""
    assert script == '''"""A plate."""
import math
import cadquery as cq
from cadkit import thread_spec
NAME = "Plate"  # kept
PARTS = {"Plate": cq.Workplane("XY").box(10, 10, 2, centered=(True, True, False))}
'''
