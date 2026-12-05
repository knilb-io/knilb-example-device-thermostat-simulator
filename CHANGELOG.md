# CHANGELOG


## v0.2.0 (2026-12-05)

### Features

- Reset the thermostat with POST /reset
  ([`2c865c9`](https://github.com/knilb-io/knilb-example-device-thermostat-simulator/commit/2c865c91ca7afec8abe6d96e2cc8faca2077363a))

### Breaking Changes

- GET /status no longer resets the setpoint or the read count. Plans that relied on it must call
  POST /reset in their setup.


## v0.1.0 (2026-12-05)

- Initial Release
