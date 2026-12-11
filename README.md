<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# aioappkettle

[![CI](https://github.com/OleksiyAntonov/aioappkettle/actions/workflows/ci.yml/badge.svg)](https://github.com/OleksiyAntonov/aioappkettle/actions/workflows/ci.yml)

> [!IMPORTANT]
> This project is not made by, endorsed by or connected to iFavine, the
> former maker of AppKettle. See [NOTICE](NOTICE). You use it at your own
> risk; it is provided "AS IS" under the [Apache License 2.0](LICENSE).

Asynchronous, local-only Python client for the AppKettle Wi-Fi kettle. It
talks to the kettle over the local network (TCP 6002, UDP 15103) without a
cloud account and uses only the Python standard library.

Used by: [`ha-appkettle`](https://github.com/OleksiyAntonov/ha-appkettle).

> [!WARNING]
> Never boil an empty kettle and stay nearby while it heats.

## Features

- Persistent TCP session with pushed status (`KettleStatus`) and serialised
  commands: boil, stop, keep warm on/off, standby. Commands are never
  retried or replayed.
- The kettle's identity (IMEI) is checked in every TCP session before any
  request; another device is never controlled.
- UDP discovery (`async_discover`) and unicast probe (`async_probe_host`)
  with `KettleInfo` (firmware, Wi-Fi network, on-base flag, raw water level).
- `VolumeCalibration` converts the raw water level into millilitres from
  user-measured points.
- Wi-Fi, configuration and firmware requests are not implemented
  ([unsupported commands](docs/unsupported-commands.md)).

## Installation

```bash
pip install aioappkettle
```

Requires Python 3.14.2 or newer. The library is not yet published on PyPI;
until then install it from a checkout (`pip install .`).

## Usage

```python
import asyncio

from aioappkettle import AppKettleClient, AppKettleError, KettleStatus


def on_status(status: KettleStatus) -> None:
    print(status.state, status.temperature_c)


def on_disconnect(error: AppKettleError) -> None:
    print("disconnected:", error)


async def main() -> None:
    async with AppKettleClient("192.0.2.10", "GD0-00000-abcd") as client:
        await client.async_connect(on_status, on_disconnect)
        await asyncio.sleep(30)


asyncio.run(main())
```

The kettle accepts a single TCP client: disconnect other controllers before
using the library.
Discovery replies are broadcast by the kettle, so they arrive only within its
broadcast domain. Enable the `aioappkettle` logger at debug level for
troubleshooting; remove your IMEI and addresses before sharing logs.

## Documentation

- [API reference](docs/api.md)
- [Protocol and design](docs/design.md)
- [Requirements](docs/requirements/index.md) and
  [traceability](docs/requirements/traceability.md)
- [Versioning](docs/versioning.md) and [changelog](CHANGELOG.md)
- [Contributing](CONTRIBUTING.md) and [security policy](SECURITY.md)

## License

Apache License 2.0, see [LICENSE](LICENSE) and [NOTICE](NOTICE).
