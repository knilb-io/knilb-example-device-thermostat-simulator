# CHANGELOG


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
