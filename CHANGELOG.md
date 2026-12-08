# CHANGELOG


## v0.12.0 (2026-12-08)

### Features

- Add a fan with airflow readings and six more test plans
  ([`2f52009`](https://github.com/knilb-io/knilb-example-device-thermostat-simulator/commit/2f520093b9fa8b7d983389da9cd459499ab9d616))


## v0.11.0 (2026-12-07)

### Features

- Add a script to update the plans with your specification URL
  ([`e0696de`](https://github.com/knilb-io/knilb-example-device-thermostat-simulator/commit/e0696dea721fa04a33e9e151a57681522a0369c0))


## v0.10.0 (2026-12-07)

### Features

- Shorten the series to 25 runs and pace the run script
  ([`6077421`](https://github.com/knilb-io/knilb-example-device-thermostat-simulator/commit/6077421bb48c2fddea7efb5aa93f0b1bf8d6d2ab))


## v0.9.1 (2026-12-07)

### Bug Fixes

- Name the API Thermostat Simulator API
  ([`7430bb8`](https://github.com/knilb-io/knilb-example-device-thermostat-simulator/commit/7430bb8cdc50fb2925d5841abe7602fc59c93ade))

- Name the OpenAPI file thermostat-simulator.openapi.yaml
  ([`4bd35fc`](https://github.com/knilb-io/knilb-example-device-thermostat-simulator/commit/4bd35fcd135eb9d63b5776e2c3639ee3a409523d))


## v0.9.0 (2026-12-07)

### Bug Fixes

- Show the equation on the page in a code block
  ([`3c0cf46`](https://github.com/knilb-io/knilb-example-device-thermostat-simulator/commit/3c0cf4694ce9e9b991811cd201bea59bb881b115))

### Features

- Set the run with PUT /simulator
  ([`28f01ee`](https://github.com/knilb-io/knilb-example-device-thermostat-simulator/commit/28f01eedf1ddb11900dd1a45bb6283476c4ecab1))

### Breaking Changes

- PUT /simulator/run is now PUT /simulator, with the same body.


## v0.8.0 (2026-12-07)

### Features

- Call the number of reads the count everywhere
  ([`3b4badd`](https://github.com/knilb-io/knilb-example-device-thermostat-simulator/commit/3b4badd2ca199464c6fe992b474f869246a2fb7e))

### Breaking Changes

- `read` is `count` in the answers of GET /simulator and PUT /simulator/run, and
  `thermostat-simulator readings --read` is `--count`.


## v0.7.1 (2026-12-07)

### Bug Fixes

- Show the temperature plans together, then the setpoint plans
  ([`add4635`](https://github.com/knilb-io/knilb-example-device-thermostat-simulator/commit/add4635f8994d1a42a7a5dcfffbbacdf269ab22d))

### Chores

- Remove the Raspberry Pi service
  ([`b0fe15a`](https://github.com/knilb-io/knilb-example-device-thermostat-simulator/commit/b0fe15ab2cf0393716450d55f150dc5e84f168d9))


## v0.7.0 (2026-12-07)

### Features

- Give the OpenAPI and Arazzo files clearer names
  ([`e23bf60`](https://github.com/knilb-io/knilb-example-device-thermostat-simulator/commit/e23bf6017c0aa5d725a9936de95a5f93694cc696))

### Breaking Changes

- The files, plans and API are renamed. thermostat-bench-openapi.yaml is thermostat.openapi.yaml,
  and the Thermostat bench API is the Thermostat API. The Arazzo files start with knilb-plan-. The
  daily check is the temperature check, and the soak is the temperature soak.


## v0.6.0 (2026-12-07)

### Features

- Add an export command for the OpenAPI and Arazzo files
  ([`5638c09`](https://github.com/knilb-io/knilb-example-device-thermostat-simulator/commit/5638c0929fd4e896d9253ce060482c26c507f6d6))


## v0.5.0 (2026-12-07)

### Features

- Remove the contract and diagram commands
  ([`08dd9db`](https://github.com/knilb-io/knilb-example-device-thermostat-simulator/commit/08dd9db93240a13d8f0163663c2a2bc5229a3d47))

### Refactoring

- Give the page and the OpenAPI file their own folders
  ([`6447752`](https://github.com/knilb-io/knilb-example-device-thermostat-simulator/commit/6447752669b0139e82402a0d182606d8f5c22944))

### Breaking Changes

- `thermostat-simulator contract` and `thermostat-simulator diagram` are removed. Use /openapi.yaml
  and /theory-of-operation.svg?run=<n> on the running simulator.


## v0.4.0 (2026-12-07)

### Features

- Name the readings command and add an example run script
  ([`c0f3de5`](https://github.com/knilb-io/knilb-example-device-thermostat-simulator/commit/c0f3de5614abc4ae65fa103b8c8948fbe1c1dc3a))

### Breaking Changes

- `thermostat-simulator script` is now `thermostat-simulator readings`, and the module
  `thermostat_simulator.script` is now `thermostat_simulator.readings`.


## v0.3.0 (2026-12-07)

### Features

- Name the command thermostat-simulator
  ([`b95a3c6`](https://github.com/knilb-io/knilb-example-device-thermostat-simulator/commit/b95a3c65e6b38a6a1f41f65343b1b17dadcb2e10))

### Breaking Changes

- The thermostat-sim command is now thermostat-simulator, the THERMOSTAT_SIM_ variables are now
  THERMOSTAT_SIMULATOR_, and the systemd unit is now thermostat-simulator@.service, which expects
  the install in ~/thermostat-simulator.


## v0.2.0 (2026-12-05)

### Features

- Reset the thermostat with POST /reset
  ([`2c865c9`](https://github.com/knilb-io/knilb-example-device-thermostat-simulator/commit/2c865c91ca7afec8abe6d96e2cc8faca2077363a))

### Breaking Changes

- GET /status no longer resets the setpoint or the read count. Plans that relied on it must call
  POST /reset in their setup.


## v0.1.0 (2026-12-05)

- Initial Release
