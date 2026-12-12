<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# aioappkettle

[![CI](https://github.com/OleksiyAntonov/aioappkettle/actions/workflows/ci.yml/badge.svg)](https://github.com/OleksiyAntonov/aioappkettle/actions/workflows/ci.yml)

> [!IMPORTANT]
> This project is not made by, endorsed by or connected to iFavine, the
> former maker of AppKettle. See
> [NOTICE](https://github.com/OleksiyAntonov/aioappkettle/blob/main/NOTICE).
> You use it at your own risk; it is provided "AS IS" under the
> [Apache License 2.0](https://github.com/OleksiyAntonov/aioappkettle/blob/main/LICENSE).

Asynchronous, local-only Python client for the AppKettle Wi-Fi kettle. It
talks to the kettle over the local network (TCP 6002, UDP 15103) without a
cloud account and uses only the Python standard library.

Used by: [`ha-appkettle`](https://github.com/OleksiyAntonov/ha-appkettle).

> [!WARNING]
> Only switch the kettle on when it contains water, and stay close by
> while it is heating.

## Features

- Persistent TCP session with pushed status (`KettleStatus`) and serialised
  commands: boil, stop, keep-warm start, standby. Standalone
  `async_keep_warm_start(keep_warm_min)` accepts 1–30 minutes, without
  automatic wake or fallback; `async_stop()` stops heating or keep-warm.
  API 4A is supported by a third-party source only and has not been tested
  on the owner's kettle. Commands are never retried or replayed.
- The kettle's identity (IMEI) is checked in every TCP session before any
  request; another device is never controlled.
- UDP discovery (`async_discover`) and unicast probe (`async_probe_host`)
  with `KettleInfo` (firmware, Wi-Fi network, on-base flag, raw water level).
- `VolumeCalibration` converts the raw water level into millilitres from
  user-measured points.
- Wi-Fi, configuration and firmware requests are not implemented
  ([unsupported commands](https://oleksiyantonov.github.io/aioappkettle/unsupported-commands.html)).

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

- [API reference](https://oleksiyantonov.github.io/aioappkettle/api.html)
- [Protocol specification](https://oleksiyantonov.github.io/aioappkettle/protocol.html)
- [Design](https://oleksiyantonov.github.io/aioappkettle/design.html)
- [Requirements](https://oleksiyantonov.github.io/aioappkettle/requirements/index.html)
  and [traceability](https://oleksiyantonov.github.io/aioappkettle/requirements/traceability.html)
- [Versioning](https://oleksiyantonov.github.io/aioappkettle/versioning.html)
  and [changelog](https://github.com/OleksiyAntonov/aioappkettle/blob/main/CHANGELOG.md)
- [Contributing](https://github.com/OleksiyAntonov/aioappkettle/blob/main/CONTRIBUTING.md)
  and [security policy](https://github.com/OleksiyAntonov/aioappkettle/blob/main/SECURITY.md)

## License

Apache License 2.0, see [LICENSE](https://github.com/OleksiyAntonov/aioappkettle/blob/main/LICENSE)
and [NOTICE](https://github.com/OleksiyAntonov/aioappkettle/blob/main/NOTICE).
