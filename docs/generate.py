"""Redraw the README's images and its list of calls: ``make docs``.

Run it after changing the readings, the Arazzo files or how the images are drawn.
The tests fail while the committed files differ from what this writes.
"""

from pathlib import Path

from thermostat_simulator.page.explain import plan_named, plan_svg, sequence_text, svg

DOCS = Path(__file__).resolve().parent
README = DOCS.parent / "README.md"
CALLS = "```calls\n"

(DOCS / "theory-of-operation.svg").write_text(svg(1), encoding="utf-8")
(DOCS / "setpoint-sweep.svg").write_text(
    plan_svg(1, plan_named("setpoint-sweep")), encoding="utf-8"
)
before, rest = README.read_text(encoding="utf-8").split(CALLS, 1)
after = rest.split("```", 1)[1]
README.write_text(f"{before}{CALLS}{sequence_text(1)}```{after}", encoding="utf-8")
