# knilb-example-device-thermostat-simulator

> This repository is an example. It shows one way to build a simulated device for Knilb. It is not a finished product, it is not maintained on a schedule, and it may change or be archived without notice. Fork it and adapt it to your bench.

This is demonstration code for the [Knilb](https://www.knilb.com) test platform: a simulated thermostat, with a fan, that answers over HTTP with readings from two fixed equations: one for the temperature, one for the airflow. Every run of a test plan against it reads the same values as the same run did last time, so a series of runs builds the same history every time you repeat it. No hardware is needed. It is not on PyPI; the wheel is attached to each GitHub Release.

The repository holds four things:

- **The simulator**, `thermostat-simulator`, a small FastAPI service.
- **The Thermostat Simulator API**, [`thermostat-simulator.openapi.yaml`](src/thermostat_simulator/openapi/thermostat-simulator.openapi.yaml) (OpenAPI 3.1): read the status, the temperature and the airflow, change the setpoint and the fan, and reset. This file is the source of truth. The simulator serves it unchanged, and a test fails if the simulator's routes would describe anything different.
- **Ten Arazzo files** in [`src/thermostat_simulator/arazzo/`](src/thermostat_simulator/arazzo/), each one a Knilb test plan: two read the temperature, six change the setpoint and two read the airflow. [The plans](#the-plans) lists them. They ship with the simulator, which serves them at `/arazzo/<file>` and draws its explanation page from them.
- **This README.**

Contents: [Try it](#try-it) · [Theory of operation](#theory-of-operation) · [The plans](#the-plans) · [The readings](#the-readings) · [API](#api) · [Simulator controls](#simulator-controls) · [Knilb set-up](#knilb-set-up) · [Configuration](#configuration) · [Development](#development)

## Try it

The simulator runs on macOS, Linux or a Raspberry Pi. Python 3.11 or newer.

```bash
python3 -m venv .venv
.venv/bin/pip install thermostat_simulator-<version>-py3-none-any.whl      # or: pip install .
.venv/bin/thermostat-simulator serve
```

`serve` runs in that terminal until you press Ctrl+C. In another terminal:

```bash
curl -s localhost:8000/status                       # {"online":true,"firmware_version":"2.4.1"}
curl -s localhost:8000/temperature                  # run 1: {"celsius":21.2}
curl -s 'localhost:8000/airflow?vent=1'             # run 1: {"cfm":120}
curl -s -X PUT localhost:8000/simulator -H 'Content-Type: application/json' -d '{"run": 2}'
curl -s localhost:8000/temperature                  # run 2: {"celsius":21.2}
curl -s 'localhost:8000/airflow?vent=1'             # run 2: {"cfm":118}
```

Open <http://localhost:8000/> for the theory of operation of the run the simulator is on, and <http://localhost:8000/docs> for the interactive API docs.

To put the simulator on another machine, such as a Raspberry Pi, install it and run `serve` there. Use `http://<that machine>:8000` as the device's address.

## Theory of operation

![How a run works, run 1: the run script sets the run number, starts one run of the deployment, the test runner makes the calls its plan's Arazzo file lists, and the simulator answers each one](docs/theory-of-operation.svg)

In Knilb a deployment runs one plan, and each Arazzo file here is one plan. A run is one `knilb run` of the deployment. Three parties take part, and each has one job:

- **The run script** is yours, outside the simulator: a shell script, a CI job or a cron entry. [`examples/run-your-deployment-many-times.sh`](examples/run-your-deployment-many-times.sh) is one to start from. Before each `knilb run`, it tells the simulator which run this is, 1 to 25, with `PUT /simulator {"run": n}`. It is the only caller of the simulator's controls.
- **The test runner**, `knilb run` on the machine the deployment is assigned to, makes the calls the plan's [Arazzo file](src/thermostat_simulator/arazzo/) lists, in file order, and checks each answer against the step's success criteria. It knows nothing of the run number and never calls the controls, so the plan would run unchanged against real hardware.
- **The simulator** answers each call. Every temperature comes from one fixed equation and every airflow from another, so run n of a plan reads the same values every time the series is repeated.

Twenty-five runs of one plan give that plan 25 results, a history to chart. Repeat the series to add 25 more: they read the same values again, from run 1. To give each plan its own history, repeat the series with the deployment on each plan in turn; the run number means the same thing for every plan.

### The temperature

```text
temperature = setpoint + setpoint error + drift(run) + creep(count)
```

- **The run**, 1 to 25, set by the run script. Over the runs the room drifts about 1 °C warmer, more slowly towards the end, with a small wobble.
- **The setpoint.** The further it is from the room's 21 °C, the further the reading falls short of it: 0.06 °C times the square of the distance. In a sweep, the two ends read furthest from their setpoints.
- **The count**: how many times the temperature has been read at this setpoint. The reading creeps up with the count, levelling off about 0.6 °C up, so a hold or a soak moves from clause to clause. Changing the setpoint to a new value puts the count back to 0, so every clause of a sweep reads at count 1.

### The airflow

```text
airflow = vent × mode × speed × damper × filter(run)
```

- **The vent.** After a reset, vent 1 gives 120 cubic feet per minute (cfm), vent 2 gives 90 and vent 3 gives 60.
- **The fan**, as `POST /fan` sets it:
  - **Mode**: `supply` sends all the air to the vents, `recirculate` 80% of it and `exhaust` half.
  - **Speed**: `rpm` divided by 900, so half the speed is half the airflow.
  - **Damper**: the sine of its angle in degrees. Open 90, it lets all the air through; at 30, half.
- **The run.** The filter clogs over the runs, so the airflow falls about 9% from run 1 to run 25, with a small wobble.

The temperature and the airflow have nothing to do with each other: no fan setting changes a temperature, and no setpoint changes the airflow.

### Where a reading starts from

**Every case resets first.** Its Setup clause checks `GET /status`, which changes nothing, then calls `POST /reset`, which puts the setpoint back to 21 °C, the count to 0 and the fan to supply, 900 rpm, damper 90. So a reading never depends on what ran before it. If you write your own plans against the simulator, start each case the same way.

- Setting the run does the same as a reset. A run outside 1 to 25 is refused with HTTP 422, so the simulator never makes up a reading.
- The simulator starts at run 1, and a restart goes back to it. A plan run by hand, with no run script, reads run 1 every time.

## The plans

| File | Plan | What it does, after its setup |
|---|---|---|
| [`knilb-plan-temperature-check.arazzo.yaml`](src/thermostat_simulator/arazzo/knilb-plan-temperature-check.arazzo.yaml) | *Thermostat temperature check* | Reads the temperature once, 20 to 24 °C |
| [`knilb-plan-temperature-soak.arazzo.yaml`](src/thermostat_simulator/arazzo/knilb-plan-temperature-soak.arazzo.yaml) | *Thermostat temperature soak* | Six clauses that each read the temperature, 20 to 24 °C |
| [`knilb-plan-setpoint-hold.arazzo.yaml`](src/thermostat_simulator/arazzo/knilb-plan-setpoint-hold.arazzo.yaml) | *Thermostat setpoint hold* | Five clauses that each send 23 °C and read the temperature, within 2.5 °C of it |
| [`knilb-plan-setpoint-sweep.arazzo.yaml`](src/thermostat_simulator/arazzo/knilb-plan-setpoint-sweep.arazzo.yaml) | *Thermostat setpoint sweep* | Nine clauses, 17 to 25 °C: each sends its setpoint and reads the temperature, within 2.5 °C of it |
| [`knilb-plan-fine-sweep.arazzo.yaml`](src/thermostat_simulator/arazzo/knilb-plan-fine-sweep.arazzo.yaml) | *Thermostat fine sweep* | Fifty clauses, 16.2 to 26 °C in steps of 0.2: each sends its setpoint and reads the temperature, 16 to 28 °C for all of them |
| [`knilb-plan-sweep-with-room-checks.arazzo.yaml`](src/thermostat_simulator/arazzo/knilb-plan-sweep-with-room-checks.arazzo.yaml) | *Thermostat sweep with room checks* | The setpoint sweep, between two clauses that reset the thermostat and read the room at 21 °C. Its setup reads the room too |
| [`knilb-plan-setpoint-step.arazzo.yaml`](src/thermostat_simulator/arazzo/knilb-plan-setpoint-step.arazzo.yaml) | *Thermostat setpoint step* | Four clauses, 18, 20, 22 and 24 °C: each reads the temperature, sends its setpoint and reads again, each read within 2.5 °C of the setpoint it was taken at |
| [`knilb-plan-guard-band.arazzo.yaml`](src/thermostat_simulator/arazzo/knilb-plan-guard-band.arazzo.yaml) | *Thermostat guard band* | Five clauses, 19 to 23 °C: each sends its setpoint and reads the temperature, within 2.5 °C of it and, the guard limit, no more than 1 °C below it |
| [`knilb-plan-airflow-check.arazzo.yaml`](src/thermostat_simulator/arazzo/knilb-plan-airflow-check.arazzo.yaml) | *Thermostat airflow check* | Three cases that each read the airflow three times: at each vent, in each mode, and at 600, 900 and 1200 rpm |
| [`knilb-plan-fan-grid.arazzo.yaml`](src/thermostat_simulator/arazzo/knilb-plan-fan-grid.arazzo.yaml) | *Thermostat fan grid* | Nine clauses: the fan at 600, 900 and 1200 rpm with its damper at 30, 60 and 90 degrees, then the airflow at vent 1 |

Every case's setup checks that the thermostat is online and resets it. Each plan's calls come only from its Arazzo file. Here is run 1 of the setpoint sweep, drawn from the packaged file itself: each frame is a clause, the nine sequence clauses folded into one, then the run's readings:

![Run 1 of the setpoint sweep: a setup clause checks the status and resets the thermostat, then nine sequence clauses send 17 to 25 °C and read the temperature, and a chart plots each reading against the setpoint](docs/setpoint-sweep.svg)

And run 1 of the fan grid, which sends the fan's speed and its damper in one call:

![Run 1 of the fan grid: a setup clause checks the status and resets the thermostat, then nine sequence clauses set the fan and read the airflow at vent 1, and a chart plots the airflow against the fan speed, one line for each damper angle](docs/fan-grid.svg)

[`docs/calls-in-run-1.txt`](docs/calls-in-run-1.txt) lists every call all ten plans make in run 1, with its answer and the simulator's state after it.

The page at `/` opens on a thermostat showing the room temperature and setpoint; its arrows step the setpoint to show what the room would read there, without changing the simulator. Under it are links to How it works and to each plan:

- **How it works** links the OpenAPI file and shows the API's routes and the simulator's own controls with curl calls to try, both equations worked through for the run, and every plan's charts, with the run shown in color and the other runs in gray behind it. Buttons above the charts step to the run before or after, again without changing the simulator, and keep the page at the charts.
- **Each plan's page** has the same buttons, then the plan's calls, its charts and a table of every step, with the file's success criteria, the answer and the result.

`/theory-of-operation.svg?run=<n>` is the first image above for any run.

## The readings

On run 1, the plans read:

| Plan | Readings in order |
|---|---|
| Temperature soak, 21 °C | 21.2, 21.4, 21.5, 21.6, 21.7, 21.7 |
| Setpoint hold, 23 °C | 23.0, 23.2, 23.3, 23.4, 23.4 |
| Setpoint sweep, 17 to 25 °C | 18.2, 18.8, 19.5, 20.3, 21.2, 22.2, 23.0, 23.7, 24.3 |
| Sweep with room checks, at 21 °C, 17 to 25 °C, and 21 °C again | 21.2, 18.2, 18.8, 19.5, 20.3, 21.2, 22.2, 23.0, 23.7, 24.3, 21.2 |
| Setpoint step, before and after 18, 20, 22 and 24 °C | 21.2, 18.8, 18.9, 20.3, 20.5, 22.2, 22.3, 23.7 |
| Guard band, 19 to 23 °C | 19.5, 20.3, 21.2, 22.2, 23.0 |
| Airflow check, vents 1, 2 and 3, in cfm | 120, 90, 60 |
| Airflow check, supply, recirculate and exhaust | 120, 96, 60 |
| Airflow check, 600, 900 and 1200 rpm | 80, 120, 160 |
| Fan grid, 600, 900 and 1200 rpm at damper 30, then 60, then 90 | 40, 60, 80, 69, 104, 138, 80, 120, 160 |

The temperature check takes one reading, 21.2 °C. The fine sweep takes 50, from 17.8 to 24.7 °C.

`thermostat-simulator readings` prints the temperature for every run, with `--setpoint` (repeatable) and `--count`. At count 1, the default, for 21 °C, as the temperature check reads it, and for the sweep's two ends:

```text
run  21    17    25
1    21.2  18.2  24.3
2    21.2  18.1  24.2
3    21.2  18.1  24.2
4    21.4  18.4  24.4
5    21.5  18.5  24.5
6    21.4  18.3  24.4
7    21.5  18.4  24.5
8    21.7  18.6  24.7
9    21.7  18.6  24.7
10   21.6  18.5  24.6
11   21.7  18.7  24.7
12   21.9  18.8  24.9
13   21.8  18.7  24.8
14   21.7  18.7  24.7
15   21.9  18.9  24.9
16   22.0  18.9  25.0
17   21.8  18.8  24.9
18   21.8  18.8  24.9
19   22.0  19.0  25.1
20   22.0  19.0  25.1
21   21.9  18.8  24.9
22   22.0  18.9  25.0
23   22.1  19.1  25.2
24   22.0  19.0  25.1
25   21.9  18.9  25.0
```

Every plan passes on every run. The equations are in [`readings.py`](src/thermostat_simulator/readings.py) and [`airflow.py`](src/thermostat_simulator/airflow.py); change their constants to make a different history.

## API

The Thermostat Simulator API, as [`thermostat-simulator.openapi.yaml`](src/thermostat_simulator/openapi/thermostat-simulator.openapi.yaml) describes it. No authentication: bench LAN only. The running service also serves the file at `/openapi.yaml`, and as JSON at `/openapi.json`.

| Operation | Request | Response |
|---|---|---|
| `getStatus` | `GET /status` | `{"online": true, "firmware_version": "2.4.1"}`. Changes nothing |
| `getTemperature` | `GET /temperature` | `{"celsius": 21.2}`, to one decimal place |
| `setSetpoint` | `POST /setpoint` with `{"celsius": 19}` | The new setpoint, `{"celsius": 19.0}`. 422 unless `celsius` is a number from 5 to 35 |
| `getAirflow` | `GET /airflow?vent=1` | `{"cfm": 120}`, a whole number of cubic feet per minute. 422 unless `vent` is 1, 2 or 3 |
| `setFan` | `POST /fan` with `{"mode": "supply", "rpm": 900, "damper": 90}` | The new settings, the same three. 422 unless all three are there: `mode` is `supply`, `recirculate` or `exhaust`, `rpm` a whole number from 300 to 1500 and `damper` a whole number of degrees from 10 to 90 |
| `resetThermostat` | `POST /reset` | `{"celsius": 21.0}`: the setpoint back to 21 °C, the count to 0 and the fan to supply, 900 rpm, damper 90. Every plan's Setup clause calls it |

Every error has the same body, one sentence saying what to do: `{"detail": "..."}`.

## Simulator controls

These endpoints control the simulation, as the run script does before each run. They are not part of the Thermostat Simulator API that you import into Knilb: the YAML doesn't list them and no test plan calls them.

The simulator keeps four values in memory, in its one process, and writes nothing to disk:

| Value | Starts at | Changed by | Goes back when |
|---|---|---|---|
| Run | 1 | `PUT /simulator`, from 1 to 25: the length of the series the page's charts draw. Any other run gets a 422 | The simulator restarts |
| Setpoint | 21 °C | `POST /setpoint` | `POST /reset` or `PUT /simulator` |
| Count | 0 | Each `GET /temperature` adds 1 | The setpoint changes to a new value, `POST /reset` or `PUT /simulator` |
| Fan | supply, 900 rpm, damper 90 | `POST /fan`, all three settings at once | `POST /reset` or `PUT /simulator` |

The page at `/` never changes them: `?preview=` and `?setpoint=` only change what it shows.

| Request | Does |
|---|---|
| `GET /simulator` | Shows the state: `{"run": 3, "setpoint": 21.0, "count": 2, "fan": {"mode": "supply", "rpm": 900, "damper": 90}}`, where `count` is how many times the temperature has been read at the current setpoint |
| `PUT /simulator` with `{"run": 3}` | Goes to the start of that run, with the setpoint, the count and the fan as a reset leaves them, and returns the state. 422 unless the body is only `run`, a whole number from 1 to 25 |
| `GET /` | The theory of operation page for the current run. `?preview=<n>` shows another run's charts and readings and `?setpoint=<celsius>` the thermostat at another setpoint, neither changing the simulator; `?plan=<name>` opens that plan instead of How it works |
| `GET /theory-of-operation.svg` | The page's image on its own; `?run=<n>` draws another run |
| `GET /arazzo/<file>` | One of the Arazzo files, as packaged |

## Knilb set-up

1. **Import the specification.** `thermostat-simulator export -o knilb-files` writes the files Knilb needs: the OpenAPI file in `openapi/` and the ten Arazzo files in `arazzo/`. It never overwrites a file. Import `openapi/thermostat-simulator.openapi.yaml` as an interface specification.
2. **Register the device.** Register a device at the simulator's address, `http://<host>:8000` (exact, no trailing slash), and add the Thermostat Simulator API to it.
3. **Point the Arazzo files at your specification.** In each of the files in `arazzo/`, `sourceDescriptions[0].url` points at the exported OpenAPI file. Knilb needs the address of your own copy instead. On the specification's page, use the copy button on the **URL** line, then give that URL to [`examples/update-plans-with-your-specification-url.sh`](examples/update-plans-with-your-specification-url.sh), which sets it in all of them:

   ```bash
   examples/update-plans-with-your-specification-url.sh <specification URL> knilb-files
   ```

4. **Create the plans.** For each plan you want, go to **Plans**, choose **New Plan**, then *"From an Arazzo file"*, pick its file and save. Knilb makes one plan per file. See Knilb's [Create a plan from an Arazzo file](https://docs.knilb.com/how-to/create-a-plan-from-an-arazzo-file/).
5. **Deploy and run.** Create a deployment with one of the plans, cast the `thermostat` role onto the simulator device, and assign it to the machine that runs `knilb run` (see Knilb's [Run tests](https://docs.knilb.com/how-to/run-tests/)). For a series, sign in with `knilb auth login` on that machine, then run [`examples/run-your-deployment-many-times.sh`](examples/run-your-deployment-many-times.sh) there. For each run, 1 to 25, it sets the run on the simulator, then calls `knilb run`:

   ```bash
   examples/run-your-deployment-many-times.sh http://<host>:8000
   ```

   The script shows the deployment's plan and how long the series takes, and asks before it starts. It waits between runs to stay within the rate limits of the Knilb API: 5 minutes, about 2 hours in all, and 20 minutes for the fine sweep, about 8 hours in all, because it makes many more calls than the others. It knows the plans by their names, so a plan you renamed gets the 20 minutes. `--fast` leaves the waits out: if the series then reaches the rate limits, some runs may be missing from your results.

   For another plan's series, change the deployment's plan and run the script again. To run part of a series, add the first and last run: `examples/run-your-deployment-many-times.sh http://<host>:8000 1 3`.

## Configuration

Settings are read in this order, later sources overriding earlier ones: defaults, `./.env`, the file given by `--env-file`, then the process environment. Empty values count as unset. [`.env.example`](.env.example) lists them.

| Variable | Default | Meaning |
|---|---|---|
| `THERMOSTAT_SIMULATOR_HOST` | `0.0.0.0` | Bind address |
| `THERMOSTAT_SIMULATOR_PORT` | `8000` | Bind port |
| `THERMOSTAT_SIMULATOR_LOG_LEVEL` | `INFO` | Python log level |

`serve --host`, `--port` and `--log-level` override them. Other commands: `thermostat-simulator export` writes the OpenAPI and Arazzo files to a folder, `thermostat-simulator readings` prints the temperature for every run, and `thermostat-simulator version` prints the version.

## Development

```bash
pipenv install --dev     # creates .venv and Pipfile.lock
make check               # ruff, mypy --strict, pytest with 95% branch coverage
make docs                # redraw the README's images and the list of calls
make wheel               # build dist/thermostat_simulator-<version>-py3-none-any.whl
```

Layout:

```text
src/thermostat_simulator/
  readings.py      the equation behind the temperature
  airflow.py       the equation behind the airflow
  thermostat.py    the run, the setpoint, the count and the fan
  api.py           the FastAPI app and its models
  cli.py           the thermostat-simulator command
  config.py        the settings
  openapi/         the Thermostat Simulator API
  arazzo/          the ten test plans
  page/            the theory of operation page and images, drawn from arazzo/
examples/          two scripts for the Knilb set-up above
  update-plans-with-your-specification-url.sh
  run-your-deployment-many-times.sh
docs/              the README's images, the calls in run 1, and the script that
                   draws them
tests/             unit/ and contract/
```

The OpenAPI and Arazzo files are inside the package because the simulator serves them and draws its page from them, also when it is installed from the wheel.

Two contract tests keep the files honest, and unit tests check the images and the list of calls in `docs/` are what the code in `page/` draws for run 1 (`make docs` regenerates them):

- [`test_openapi_contract.py`](tests/contract/test_openapi_contract.py) generates the OpenAPI document from the FastAPI routes and models and fails on any difference from the YAML's paths and schemas, then checks every response the simulator gives against the YAML's schemas. To change the API, change the YAML and the code together.
- [`test_arazzo.py`](tests/contract/test_arazzo.py) checks that the Arazzo files name only operations in the YAML and keep to what Knilb's [Arazzo import accepts](https://docs.knilb.com/reference/arazzo-files/), then plays every plan against the simulator over all 25 runs: every plan passes on every run, a reading never depends on what ran before it, the sweep reads furthest from its setpoints at the ends, the hold and the soak creep up from clause to clause, the temperatures of runs 1 and 25 are the ones published before the fan was added, and the theory of operation page plays the same calls and readings as the files.

CI (`.github/workflows/continuous-integration.yml`) runs the checks on every pull request and on `main`, builds the wheel, installs it in a clean environment, serves it and checks the served YAML matches the committed one. Versions and GitHub Releases come from [python-semantic-release](https://python-semantic-release.readthedocs.io/) on `main`, driven by Conventional Commits: `feat:` bumps the minor version, `fix:` the patch. The release workflow chains off a green `main` run, tags the version, writes `CHANGELOG.md` and attaches the wheel and sdist to the GitHub Release. The version lives only in `pyproject.toml`.

## License

MIT. See [LICENSE](LICENSE).
