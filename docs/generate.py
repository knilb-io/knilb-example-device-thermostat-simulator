"""Redraw the README's images and the list of calls: ``make docs``.

Run it after changing the readings, the Arazzo files or how the images are drawn.
The tests fail while the committed files differ from what this writes.
"""

from pathlib import Path

from thermostat_simulator.page.arazzo import plan_named
from thermostat_simulator.page.images import plan_svg, svg
from thermostat_simulator.page.walk import sequence_text

DOCS = Path(__file__).resolve().parent

(DOCS / "theory-of-operation.svg").write_text(svg(1), encoding="utf-8")
for name in ("setpoint-sweep", "fan-grid"):
    image = plan_svg(1, plan_named(name))
    (DOCS / f"{name}.svg").write_text(image, encoding="utf-8")
(DOCS / "calls-in-run-1.txt").write_text(sequence_text(1), encoding="utf-8")
