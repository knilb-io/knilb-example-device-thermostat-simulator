"""The FastAPI application: the Thermostat Simulator API, plus the simulator's controls.

The contract is the committed ``thermostat-simulator.openapi.yaml``. The service serves
it unchanged at ``/openapi.yaml`` (and as JSON at ``/openapi.json``, which ``/docs``
reads), and the contract test fails if the routes and models below would generate
anything different.

The simulator's controls, ``GET /simulator`` and ``PUT /simulator``, are not
part of the Thermostat Simulator API. They are left out of the contract on purpose: a
test plan reads the thermostat, and the run script sets the run before each run
of the deployment. The page at ``/`` explains the whole arrangement for the
current run, and ``/arazzo/<file>`` serves the four Arazzo files it draws from.
"""

from __future__ import annotations

from importlib.resources import files
from typing import Any

import yaml
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from thermostat_simulator import __version__
from thermostat_simulator.page import arazzo
from thermostat_simulator.page.explain import page, plan_named, svg
from thermostat_simulator.readings import DEFAULT_SETPOINT, RUNS
from thermostat_simulator.thermostat import FIRMWARE_VERSION, State, Thermostat

CONTRACT_NAME = "thermostat-simulator.openapi.yaml"
MIN_SETPOINT = 5.0
MAX_SETPOINT = 35.0
SETPOINT_ERROR = (
    f"The setpoint must be a JSON object with celsius, a number from "
    f"{MIN_SETPOINT:g} to {MAX_SETPOINT:g}."
)
RUN_ERROR = f"Send a JSON object with only run, a whole number from 1 to {RUNS}."
PREVIEW_ERROR = (
    f"The run to preview must be a whole number from 1 to {RUNS}, and the "
    f"setpoint a number from {MIN_SETPOINT:g} to {MAX_SETPOINT:g}."
)


def contract_text() -> str:
    """Return the Thermostat Simulator API document, exactly as committed."""
    return (
        files("thermostat_simulator")
        .joinpath("openapi", CONTRACT_NAME)
        .read_text(encoding="utf-8")
    )


def load_contract() -> dict[str, Any]:
    """Return the Thermostat Simulator API document, parsed."""
    document: dict[str, Any] = yaml.safe_load(contract_text())
    return document


class Status(BaseModel):
    """Whether the thermostat is online, and its firmware version."""

    model_config = ConfigDict(extra="forbid")

    online: bool = Field(
        description="True while the thermostat is answering.", examples=[True]
    )
    firmware_version: str = Field(
        description="The thermostat's firmware version.", examples=[FIRMWARE_VERSION]
    )


class Temperature(BaseModel):
    """The room temperature the thermostat reads."""

    model_config = ConfigDict(extra="forbid")

    celsius: float = Field(
        description="Room temperature in degrees Celsius, to one decimal place.",
        examples=[21.6],
    )


class Setpoint(BaseModel):
    """The temperature the thermostat aims for."""

    model_config = ConfigDict(extra="forbid")

    celsius: float = Field(
        ge=MIN_SETPOINT,
        le=MAX_SETPOINT,
        description="Setpoint in degrees Celsius.",
        examples=[21.0],
    )


class Error(BaseModel):
    """An error, explained in one sentence."""

    model_config = ConfigDict(extra="forbid")

    detail: str = Field(
        description="What went wrong and what to do about it.",
        examples=[SETPOINT_ERROR],
    )


class Run(BaseModel):
    """The run to give readings for."""

    model_config = ConfigDict(extra="forbid")

    run: int = Field(ge=1, le=RUNS, strict=True)


class SimulatorState(BaseModel):
    """The simulator's controls: the run, the setpoint and the count."""

    run: int
    setpoint: float
    count: int

    @classmethod
    def of(cls, state: State) -> SimulatorState:
        """Build the response from a :class:`State` snapshot."""
        return cls(
            run=state.run,
            setpoint=state.setpoint,
            count=state.count,
        )


def create_app(thermostat: Thermostat | None = None) -> FastAPI:
    """Build the application around one thermostat (one worker only)."""
    thermostat = thermostat or Thermostat()
    contract = load_contract()
    text = contract_text()

    app = FastAPI(
        title=contract["info"]["title"],
        version=__version__,
        redoc_url=None,
    )
    app.state.thermostat = thermostat
    app.openapi = lambda: contract  # type: ignore[method-assign]

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        detail = {
            "/setpoint": SETPOINT_ERROR,
            "/simulator": RUN_ERROR,
        }.get(request.url.path, PREVIEW_ERROR)
        return JSONResponse({"detail": detail}, status_code=422)

    @app.get(
        "/status",
        operation_id="getStatus",
        summary="Read the status",
        description=(
            "Whether the thermostat is online, and its firmware version. "
            "Changes nothing."
        ),
        response_model=Status,
    )
    def get_status() -> Status:
        return Status(online=True, firmware_version=FIRMWARE_VERSION)

    @app.get(
        "/temperature",
        operation_id="getTemperature",
        summary="Read the room temperature",
        description="The reading for the current run at the current setpoint.",
        response_model=Temperature,
    )
    def get_temperature() -> Temperature:
        return Temperature(celsius=thermostat.temperature())

    @app.post(
        "/setpoint",
        operation_id="setSetpoint",
        summary="Change the setpoint",
        description=(
            "The setpoint holds until it is changed again or POST /reset is called."
        ),
        response_model=Setpoint,
        responses={
            422: {
                "model": Error,
                "description": "The setpoint is missing or out of range",
            },
        },
    )
    def set_setpoint(setpoint: Setpoint) -> Setpoint:
        return Setpoint(celsius=thermostat.set_setpoint(setpoint.celsius))

    @app.post(
        "/reset",
        operation_id="resetThermostat",
        summary="Reset the thermostat",
        description="Puts the setpoint back to 21 °C and the count of temperature "
        "reads to 0.",
        response_model=Setpoint,
    )
    def reset() -> Setpoint:
        return Setpoint(celsius=thermostat.reset())

    @app.get("/simulator", include_in_schema=False)
    def get_simulator() -> SimulatorState:
        return SimulatorState.of(thermostat.state())

    @app.put("/simulator", include_in_schema=False)
    def set_run(run: Run) -> SimulatorState:
        return SimulatorState.of(thermostat.set_run(run.run))

    @app.get("/", include_in_schema=False)
    def home(
        request: Request,
        preview: int | None = Query(default=None, ge=1, le=RUNS),
        plan: str | None = None,
        setpoint: float = Query(
            default=DEFAULT_SETPOINT, ge=MIN_SETPOINT, le=MAX_SETPOINT
        ),
    ) -> Response:
        current = thermostat.state().run
        try:
            chosen = None if plan is None else plan_named(plan)
        except KeyError:
            names = ", ".join(p.name for p in arazzo.plans())
            return JSONResponse(
                {"detail": f"No plan {plan}. The plans are: {names}."}, status_code=404
            )
        base = str(request.base_url).rstrip("/")
        return HTMLResponse(page(preview or current, current, chosen, base, setpoint))

    @app.get("/theory-of-operation.svg", include_in_schema=False)
    def theory(run: int | None = Query(default=None, ge=1, le=RUNS)) -> Response:
        return Response(svg(run or thermostat.state().run), media_type="image/svg+xml")

    @app.get("/arazzo/{name}", include_in_schema=False)
    def arazzo_file(name: str) -> Response:
        try:
            return Response(arazzo.text(name), media_type="application/yaml")
        except KeyError:
            raise HTTPException(
                404, f"No Arazzo file {name}. The files are: {', '.join(arazzo.FILES)}."
            ) from None

    @app.get("/openapi.yaml", include_in_schema=False)
    def openapi_yaml() -> Response:
        return Response(text, media_type="application/yaml")

    return app
