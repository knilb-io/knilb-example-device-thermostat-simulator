# knilb-example-device-thermostat-simulator

> This repository is an example. It shows one way to build a simulated device for Knilb. It is not a finished product, it is not maintained on a schedule, and it may change or be archived without notice. Fork it and adapt it to your bench.

This is demonstration code for the [Knilb](https://www.knilb.com) test platform: a simulated thermostat that answers over HTTP with readings from a fixed equation. Every run of a test plan against it reads the same values as the same run did last time, so a series of runs builds the same history every time you repeat it. No hardware is needed. It is not on PyPI; the wheel is attached to each GitHub Release.

The repository holds four things:

- **The simulator**, `thermostat-simulator`, a small FastAPI service.
- **The Thermostat API**, [`thermostat.openapi.yaml`](src/thermostat_simulator/openapi/thermostat.openapi.yaml) (OpenAPI 3.1): two reads, a setpoint and a reset. This file is the source of truth. The simulator serves it unchanged, and a test fails if the simulator's routes would describe anything different.
- **Four Arazzo files** in [`src/thermostat_simulator/arazzo/`](src/thermostat_simulator/arazzo/), each one a Knilb test plan: a temperature check, a setpoint sweep, a setpoint hold and a temperature soak. They ship with the simulator, which serves them at `/arazzo/<file>` and draws its explanation page from them.
- **This README.**

Contents: [Try it](#try-it) · [Theory of operation](#theory-of-operation) · [The readings](#the-readings) · [API](#api) · [Simulator controls](#simulator-controls) · [Knilb set-up](#knilb-set-up) · [Install on a Raspberry Pi](#install-on-a-raspberry-pi) · [Configuration](#configuration) · [Development](#development)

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
curl -s -X PUT localhost:8000/simulator/run -H 'Content-Type: application/json' -d '{"run": 2}'
curl -s localhost:8000/temperature                  # run 2: {"celsius":21.2}
```

Open <http://localhost:8000/> for the theory of operation of the run the simulator is on, and <http://localhost:8000/docs> for the interactive API docs.

## Theory of operation

![How a run works, run 1: the run script sets the run number, starts one run of the deployment, the test runner makes the calls its plan's Arazzo file lists, and the simulator answers each from a fixed equation](docs/theory-of-operation.svg)

In Knilb a deployment runs one plan, and each Arazzo file here is one plan. A run is one `knilb run` of the deployment. Three parties take part, and each has one job:

- **The run script** is yours, outside the simulator: a shell script, a CI job or a cron entry. [`examples/run-series.sh`](examples/run-series.sh) is one to start from. Before each `knilb run`, it tells the simulator which run this is, 1 to 40, with `PUT /simulator/run {"run": n}`. It is the only caller of the simulator's controls.
- **The test runner**, `knilb run` on the machine the deployment is assigned to, makes the calls the plan's [Arazzo file](src/thermostat_simulator/arazzo/) lists, in file order, and checks each answer against the step's success criteria. It knows nothing of the run number and never calls the controls, so the plan would run unchanged against real hardware.
- **The simulator** answers each call. Every temperature comes from one equation of three numbers, so run n of a plan reads the same values every time the series is repeated.

Forty runs of one plan give that plan forty results, a history to chart. To give each of the four plans its own history, repeat the series with the deployment on each plan in turn; the run number means the same thing for every plan.

```text
reading = setpoint + error(setpoint) + drift(run) + soak(read)
```

- **The run**, 1 to 40, set by the run script. Over the runs the room drifts slowly warmer, with a small wobble, levelling off about 1.2 °C up.
- **The setpoint.** The further it is from the room's 21 °C, the further the reading falls short of it: 0.06 °C times the square of the distance. In a sweep, the two ends read furthest from their setpoints.
- **The read**: how many times the temperature has been read at this setpoint in the case. The reading creeps up over the reads, levelling off about 0.6 °C up, so a hold or a soak moves from clause to clause. Changing the setpoint to a new value starts the count again, so every clause of a sweep is a first read.

**Every case resets first.** Each Arazzo file's Setup clause checks `GET /status`, which only reads, then calls `POST /reset`, which puts the setpoint back to 21 °C and starts counting reads again. So a reading never depends on what ran before it. If you write your own plans against the simulator, start each case the same way.

- Setting the run also puts the setpoint back to 21 °C and the read count to 0. A run outside 1 to 40 is refused with HTTP 422, so the simulator never makes up a reading.
- The simulator starts at run 1, and a restart goes back to it. A plan run by hand, with no run script, reads run 1 every time.

Each plan's calls come only from its Arazzo file. Here is run 1 of the setpoint sweep, drawn from the packaged file itself: each frame is a clause, the nine sequence clauses folded into one, then the run's readings:

![Run 1 of the setpoint sweep: a setup clause checks the status and resets the thermostat, then nine sequence clauses send 17 to 25 °C and read the temperature, and a chart plots each reading against the setpoint sent](docs/setpoint-sweep.svg)

| File | Its one case |
|---|---|
| [`knilb-plan-temperature-check.arazzo.yaml`](src/thermostat_simulator/arazzo/knilb-plan-temperature-check.arazzo.yaml) | Setup `GET /status` and `POST /reset`, then `GET /temperature`, 20 to 24 °C |
| [`knilb-plan-setpoint-sweep.arazzo.yaml`](src/thermostat_simulator/arazzo/knilb-plan-setpoint-sweep.arazzo.yaml) | Setup `GET /status` and `POST /reset`, then nine sequence clauses, 17 to 25 °C: `POST /setpoint`, then `GET /temperature` within 2.5 °C of it |
| [`knilb-plan-setpoint-hold.arazzo.yaml`](src/thermostat_simulator/arazzo/knilb-plan-setpoint-hold.arazzo.yaml) | Setup `GET /status` and `POST /reset`, then five sequence clauses: `POST /setpoint` 23 °C, then `GET /temperature` within 2.5 °C of it |
| [`knilb-plan-temperature-soak.arazzo.yaml`](src/thermostat_simulator/arazzo/knilb-plan-temperature-soak.arazzo.yaml) | Setup `GET /status` and `POST /reset`, then six sequence clauses of `GET /temperature`, 20 to 24 °C |

The page at `/` opens on a thermostat showing the room temperature and setpoint; its arrows step the setpoint to show what the room would read there, without changing the simulator. The first tab, How it works, links the OpenAPI file and shows the API's routes and the simulator's own controls with curl calls to try, the equation worked through for the run, and every plan's chart, with the run shown in blue and the other runs in gray behind it. Buttons above the charts step to the run before or after, again without changing the simulator, and keep the page at the charts. Then one tab per plan, with the same buttons: its calls, its chart and a table of every step, with the file's success criteria, the answer and the result. `/theory-of-operation.svg?run=<n>` is the image above for any run.

<details>
<summary>Every call in run 1, with the simulator's setpoint and read count after it</summary>

```calls
# Run script
 1  PUT /simulator/run {"run": 1}      -> {"run": 1, "setpoint": 21.0, "read": 0}   [setpoint 21, read 0]
# knilb-plan-temperature-check.arazzo.yaml
 2  GET /status                        -> {"online": true, "firmware_version": "2.4.1"}   [setpoint 21, read 0]
 3  POST /reset                        -> {"celsius": 21.0}   [setpoint 21, read 0]
 4  GET /temperature                   -> {"celsius": 21.2}   [setpoint 21, read 1]
# knilb-plan-setpoint-sweep.arazzo.yaml
 5  GET /status                        -> {"online": true, "firmware_version": "2.4.1"}   [setpoint 21, read 1]
 6  POST /reset                        -> {"celsius": 21.0}   [setpoint 21, read 0]
 7  POST /setpoint {"celsius": 17}     -> {"celsius": 17.0}   [setpoint 17, read 0]
 8  GET /temperature                   -> {"celsius": 18.2}   [setpoint 17, read 1]
 9  POST /setpoint {"celsius": 18}     -> {"celsius": 18.0}   [setpoint 18, read 0]
10  GET /temperature                   -> {"celsius": 18.8}   [setpoint 18, read 1]
11  POST /setpoint {"celsius": 19}     -> {"celsius": 19.0}   [setpoint 19, read 0]
12  GET /temperature                   -> {"celsius": 19.5}   [setpoint 19, read 1]
13  POST /setpoint {"celsius": 20}     -> {"celsius": 20.0}   [setpoint 20, read 0]
14  GET /temperature                   -> {"celsius": 20.3}   [setpoint 20, read 1]
15  POST /setpoint {"celsius": 21}     -> {"celsius": 21.0}   [setpoint 21, read 0]
16  GET /temperature                   -> {"celsius": 21.2}   [setpoint 21, read 1]
17  POST /setpoint {"celsius": 22}     -> {"celsius": 22.0}   [setpoint 22, read 0]
18  GET /temperature                   -> {"celsius": 22.2}   [setpoint 22, read 1]
19  POST /setpoint {"celsius": 23}     -> {"celsius": 23.0}   [setpoint 23, read 0]
20  GET /temperature                   -> {"celsius": 23.0}   [setpoint 23, read 1]
21  POST /setpoint {"celsius": 24}     -> {"celsius": 24.0}   [setpoint 24, read 0]
22  GET /temperature                   -> {"celsius": 23.7}   [setpoint 24, read 1]
23  POST /setpoint {"celsius": 25}     -> {"celsius": 25.0}   [setpoint 25, read 0]
24  GET /temperature                   -> {"celsius": 24.3}   [setpoint 25, read 1]
# knilb-plan-setpoint-hold.arazzo.yaml
25  GET /status                        -> {"online": true, "firmware_version": "2.4.1"}   [setpoint 25, read 1]
26  POST /reset                        -> {"celsius": 21.0}   [setpoint 21, read 0]
27  POST /setpoint {"celsius": 23}     -> {"celsius": 23.0}   [setpoint 23, read 0]
28  GET /temperature                   -> {"celsius": 23.0}   [setpoint 23, read 1]
29  POST /setpoint {"celsius": 23}     -> {"celsius": 23.0}   [setpoint 23, read 1]
30  GET /temperature                   -> {"celsius": 23.2}   [setpoint 23, read 2]
31  POST /setpoint {"celsius": 23}     -> {"celsius": 23.0}   [setpoint 23, read 2]
32  GET /temperature                   -> {"celsius": 23.3}   [setpoint 23, read 3]
33  POST /setpoint {"celsius": 23}     -> {"celsius": 23.0}   [setpoint 23, read 3]
34  GET /temperature                   -> {"celsius": 23.4}   [setpoint 23, read 4]
35  POST /setpoint {"celsius": 23}     -> {"celsius": 23.0}   [setpoint 23, read 4]
36  GET /temperature                   -> {"celsius": 23.4}   [setpoint 23, read 5]
# knilb-plan-temperature-soak.arazzo.yaml
37  GET /status                        -> {"online": true, "firmware_version": "2.4.1"}   [setpoint 23, read 5]
38  POST /reset                        -> {"celsius": 21.0}   [setpoint 21, read 0]
39  GET /temperature                   -> {"celsius": 21.2}   [setpoint 21, read 1]
40  GET /temperature                   -> {"celsius": 21.4}   [setpoint 21, read 2]
41  GET /temperature                   -> {"celsius": 21.5}   [setpoint 21, read 3]
42  GET /temperature                   -> {"celsius": 21.6}   [setpoint 21, read 4]
43  GET /temperature                   -> {"celsius": 21.7}   [setpoint 21, read 5]
44  GET /temperature                   -> {"celsius": 21.7}   [setpoint 21, read 6]
```

</details>

## The readings

On run 1, the plans read:

| Plan | Readings, clause by clause |
|---|---|
| Setpoint sweep, 17 to 25 °C | 18.2, 18.8, 19.5, 20.3, 21.2, 22.2, 23.0, 23.7, 24.3 |
| Setpoint hold, 23 °C | 23.0, 23.2, 23.3, 23.4, 23.4 |
| Temperature soak, 21 °C | 21.2, 21.4, 21.5, 21.6, 21.7, 21.7 |

`thermostat-simulator readings` prints the reading for every run, with `--setpoint` (repeatable) and `--read`. The first read at 21 °C, as the temperature check reads it, and at the sweep's two ends:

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
26   22.1  19.0  25.1
27   22.2  19.1  25.2
28   22.0  19.0  25.1
29   22.0  19.0  25.0
30   22.2  19.1  25.2
31   22.2  19.1  25.2
32   22.0  19.0  25.1
33   22.1  19.0  25.1
34   22.2  19.2  25.3
35   22.2  19.1  25.2
36   22.0  19.0  25.1
37   22.2  19.1  25.2
38   22.3  19.2  25.3
39   22.1  19.1  25.2
40   22.0  19.0  25.1
```

Every plan passes on every run. The equation is in [`readings.py`](src/thermostat_simulator/readings.py); change its constants to make a different history.

## API

The Thermostat API, as [`thermostat.openapi.yaml`](src/thermostat_simulator/openapi/thermostat.openapi.yaml) describes it. No authentication: bench LAN only. The running service also serves the file at `/openapi.yaml`, and as JSON at `/openapi.json`.

| Operation | Request | Response |
|---|---|---|
| `getStatus` | `GET /status` | `{"online": true, "firmware_version": "2.4.1"}`. Changes nothing |
| `getTemperature` | `GET /temperature` | `{"celsius": 21.2}`, to one decimal place |
| `setSetpoint` | `POST /setpoint` with `{"celsius": 19}` | The new setpoint, `{"celsius": 19.0}`. 422 unless `celsius` is a number from 5 to 35 |
| `resetThermostat` | `POST /reset` | `{"celsius": 21.0}`: the setpoint back to 21 °C and the read count to 0. Every plan's Setup clause calls it |

Every error has the same body, one sentence saying what to do: `{"detail": "..."}`.

## Simulator controls

These endpoints belong to the simulator itself, not the Thermostat API, so the YAML doesn't list them and no test plan calls them.

The simulator keeps three values in memory, in its one process, and writes nothing to disk:

| Value | Starts at | Changed by | Goes back when |
|---|---|---|---|
| Run | 1 | `PUT /simulator/run`, from 1 to 40: the length of the series the page's charts draw. Any other run gets a 422 | The simulator restarts |
| Setpoint | 21 °C | `POST /setpoint` | `POST /reset` or `PUT /simulator/run` |
| Read count | 0 | Each `GET /temperature` adds 1 | The setpoint changes to a new value, `POST /reset` or `PUT /simulator/run` |

The page at `/` never changes them: `?preview=` and `?setpoint=` only change what it shows.

| Request | Does |
|---|---|
| `GET /simulator` | Shows the state: `{"run": 3, "setpoint": 21.0, "read": 2}`, where `read` counts the reads at the current setpoint |
| `PUT /simulator/run` with `{"run": 3}` | Goes to that run, puts the setpoint back to 21 °C and the read count to 0, and returns the state. 422 unless `run` is a whole number from 1 to 40 |
| `GET /` | The theory of operation page for the current run. `?preview=<n>` shows another run's charts and readings and `?setpoint=<celsius>` the thermostat at another setpoint, neither changing the simulator; `?plan=<name>` opens that plan's tab instead of How it works |
| `GET /theory-of-operation.svg` | The page's image on its own; `?run=<n>` draws another run |
| `GET /arazzo/<file>` | One of the four Arazzo files, as packaged |

## Knilb set-up

1. **Import the specification.** `thermostat-simulator export -o knilb-files` writes the files Knilb needs: the OpenAPI file in `openapi/` and the four Arazzo files in `arazzo/`. It never overwrites a file. Import `openapi/thermostat.openapi.yaml` as an interface specification.
2. **Register the device.** Register a device at the simulator's address, `http://<host>:8000` (exact, no trailing slash), and add the Thermostat API to it.
3. **Point the Arazzo files at your specification.** In each of the four files in `arazzo/`, `sourceDescriptions[0].url` points at the exported OpenAPI file. Knilb needs the address of your own copy instead: on the specification's page, copy the **URL** line and paste it in as the `url`.
4. **Create the plans.** For each file, go to **Plans**, choose **New Plan**, then *"From an Arazzo file"*, pick the file and save. Knilb makes one plan per file, each starting with the Setup clause *Thermostat is online and reset*. See Knilb's [Create a plan from an Arazzo file](https://docs.knilb.com/how-to/create-a-plan-from-an-arazzo-file/).
5. **Deploy and run.** Create a deployment with one of the plans, cast the `thermostat` role onto the simulator device, and assign it to the machine that runs `knilb run` (see Knilb's [Run tests](https://docs.knilb.com/how-to/run-tests/)). For a series, run [`examples/run-series.sh`](examples/run-series.sh) on that machine. For each run, 1 to 40, it sets the run on the simulator, then calls `knilb run`:

   ```bash
   examples/run-series.sh http://<host>:8000
   ```

   For another plan's series, change the deployment's plan and run the script again.

The four plans:

| File | Plan | Case and clauses |
|---|---|---|
| [`knilb-plan-temperature-check.arazzo.yaml`](src/thermostat_simulator/arazzo/knilb-plan-temperature-check.arazzo.yaml) | *Thermostat temperature check* | *Temperature check*: read the status (`online` is true), then the temperature (20 to 24 °C) |
| [`knilb-plan-setpoint-sweep.arazzo.yaml`](src/thermostat_simulator/arazzo/knilb-plan-setpoint-sweep.arazzo.yaml) | *Thermostat setpoint sweep* | *Setpoint sweep*: a setup that reads the status, then nine sequence clauses, 17 to 25 °C, each sending its setpoint and checking the reading is within 2.5 °C of it |
| [`knilb-plan-setpoint-hold.arazzo.yaml`](src/thermostat_simulator/arazzo/knilb-plan-setpoint-hold.arazzo.yaml) | *Thermostat setpoint hold* | *Setpoint hold*: a setup that reads the status, then five sequence clauses, each sending 23 °C and checking the reading is within 2.5 °C of it |
| [`knilb-plan-temperature-soak.arazzo.yaml`](src/thermostat_simulator/arazzo/knilb-plan-temperature-soak.arazzo.yaml) | *Thermostat temperature soak* | *Temperature soak*: a setup that reads the status, then six sequence clauses that only read the temperature (20 to 24 °C) |

## Install on a Raspberry Pi

Any machine on the bench LAN will do. On a Raspberry Pi, a systemd service starts the simulator at boot and restarts it if it stops.

1. Flash *Raspberry Pi OS Lite* with [Raspberry Pi Imager](https://www.raspberrypi.com/software/), set a username and enable SSH, then connect with `ssh <user>@<pi>.local`.
2. Download the wheel from this repository's GitHub Releases and install it:

   ```bash
   sudo apt update && sudo apt install -y python3-venv gh
   mkdir -p ~/thermostat-simulator && cd ~/thermostat-simulator
   gh release download -R knilb-io/knilb-example-device-thermostat-simulator -p '*.whl'
   python3 -m venv .venv
   .venv/bin/pip install ./thermostat_simulator-*-py3-none-any.whl
   ```

   Without `gh`, download the wheel in a browser and copy it over with `scp`.
3. Install the service. With the repository, copy [`deploy/thermostat-simulator@.service`](deploy/thermostat-simulator@.service) to `/etc/systemd/system/`. Without it, create the same file on the Pi:

   ```bash
   sudo tee /etc/systemd/system/thermostat-simulator@.service >/dev/null <<'EOF'
   [Unit]
   Description=thermostat-simulator: a thermostat simulator with fixed readings
   Wants=network-online.target
   After=network-online.target

   [Service]
   Type=simple
   User=%i
   WorkingDirectory=/home/%i/thermostat-simulator
   ExecStart=/home/%i/thermostat-simulator/.venv/bin/thermostat-simulator serve
   Restart=on-failure
   RestartSec=5
   NoNewPrivileges=true

   [Install]
   WantedBy=multi-user.target
   EOF
   ```

4. Enable it and check it answers:

   ```bash
   sudo systemctl enable --now thermostat-simulator@$USER
   curl -s localhost:8000/simulator
   ```

   Logs: `journalctl -u thermostat-simulator@$USER -f`. A restart of the service goes back to run 1.

## Configuration

Settings are read in this order, later sources overriding earlier ones: defaults, `./.env`, the file given by `--env-file`, then the process environment. Empty values count as unset. [`.env.example`](.env.example) lists them.

| Variable | Default | Meaning |
|---|---|---|
| `THERMOSTAT_SIMULATOR_HOST` | `0.0.0.0` | Bind address |
| `THERMOSTAT_SIMULATOR_PORT` | `8000` | Bind port |
| `THERMOSTAT_SIMULATOR_LOG_LEVEL` | `INFO` | Python log level |

`serve --host`, `--port` and `--log-level` override them. Other commands: `thermostat-simulator export` writes the OpenAPI and Arazzo files to a folder, `thermostat-simulator readings` prints the reading for every run, and `thermostat-simulator version` prints the version.

## Development

```bash
pipenv install --dev     # creates .venv and Pipfile.lock
make check               # ruff, mypy --strict, pytest with 95% branch coverage
make docs                # redraw the README's images and call list
make wheel               # build dist/thermostat_simulator-<version>-py3-none-any.whl
```

Layout:

```text
src/thermostat_simulator/
  readings.py      the equation behind the readings
  thermostat.py    the run, the setpoint and the read count
  api.py           the FastAPI app and its models
  cli.py           the thermostat-simulator command
  config.py        the settings
  openapi/         the Thermostat API
  arazzo/          the four test plans
  page/            the theory of operation page and images, drawn from arazzo/
examples/          a run script to start from
deploy/            the systemd unit
docs/              the README's images, and the script that draws them
tests/             unit/ and contract/
```

The OpenAPI and Arazzo files are inside the package because the simulator serves them and draws its page from them, also when it is installed from the wheel.

Two contract tests keep the files honest, and unit tests check the README's images and call list are what `explain.py` draws for run 1 (`make docs` regenerates them):

- [`test_openapi_contract.py`](tests/contract/test_openapi_contract.py) generates the OpenAPI document from the FastAPI routes and models and fails on any difference from the YAML's paths and schemas, then checks every response the simulator gives against the YAML's schemas. To change the API, change the YAML and the code together.
- [`test_arazzo.py`](tests/contract/test_arazzo.py) checks that the Arazzo files name only operations in the YAML and keep to what Knilb's [Arazzo import accepts](https://docs.knilb.com/reference/arazzo-files/), then plays every plan against the simulator over all 40 runs: every plan passes on every run, a reading never depends on what ran before it, the sweep reads furthest from its setpoints at the ends, the hold and the soak creep up from clause to clause, and the theory of operation page plays the same calls and readings as the files.

CI (`.github/workflows/continuous-integration.yml`) runs the checks on every pull request and on `main`, builds the wheel, installs it in a clean environment, serves it and checks the served YAML matches the committed one. Versions and GitHub Releases come from [python-semantic-release](https://python-semantic-release.readthedocs.io/) on `main`, driven by Conventional Commits: `feat:` bumps the minor version, `fix:` the patch. The release workflow chains off a green `main` run, tags the version, writes `CHANGELOG.md` and attaches the wheel and sdist to the GitHub Release. The version lives only in `pyproject.toml`.

## License

MIT. See [LICENSE](LICENSE).
