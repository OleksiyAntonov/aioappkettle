<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# aioappkettle

![AppKettle Python library](https://raw.githubusercontent.com/OleksiyAntonov/aioappkettle/main/docs/_static/appkettle-pypi-readme-banner-1200x600.png)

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
  `async_keep_warm_start(keep_warm_min)` accepts 1–30 minutes, checks status,
  and rejects standby or unknown or sub-60 °C temperature without sending
  4A. It does not wake the kettle or use a fallback; `async_stop()` stops
  heating or keep-warm.
  API 4A was documented by a third party and a three-minute keep-warm cycle
  was observed on the owner's kettle. Commands are never retried or replayed.
- The kettle's identity (IMEI) is checked in every TCP session before any
  request; another device is never controlled.
- UDP discovery (`async_discover`) and unicast probe (`async_probe_host`)
  with `KettleInfo` (firmware, Wi-Fi network, on-base flag, raw water level).
- `KettleInfo.name` reads the literal setup AP name from UTF-8 discovery.
  `async_set_name(name)` changes it once and returns `KettleInfo` only after
  a matching API/serial acknowledgement and exact discovery read-back.
  Names use 1–32 UTF-8 bytes of printable text, without edge whitespace;
  no prefix or truncation is applied. This is our application limit, not
  the firmware maximum. The new operation awaits owner-run library testing.
- `async_get_device_info()` explicitly requests API 33 and decodes the observed
  Wi-Fi name, MCU firmware version and nominal power in watts; the Wi-Fi
  version remains uninterpreted. Power is a rating, not a live measurement.
  `async_get_device_info_raw()` returns the full reply including its
  acknowledgement; callers must protect the private information it may contain.
  A manual diagnostic received a reply; the library operations await live
  verification.
- `VolumeCalibration` converts the raw water level into millilitres from
  user-measured points.
- Apart from the explicit name-only operation, Wi-Fi, configuration and
  firmware requests are not implemented
  ([unsupported commands](https://oleksiyantonov.github.io/aioappkettle/unsupported-commands.html)).
  The Across encoder explicitly refuses MCU update (`47`) and device
  identity write (`35`) requests, with no override.
  It also rejects `46`, `3F`, `52`, `53` and `3E`; the external last-resort
  re-pairing procedure is not implemented. No factory-reset operation is provided.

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
broadcast domain (see [Network requirements](#network-requirements)).
Enable the `aioappkettle` logger at debug level for troubleshooting;
remove your IMEI and addresses before sharing logs.

Reading or verifying a kettle name also requires discovery replies to reach
the controlling host. A name write needs one read-back after a one-second
settling interval, under the same client lock. If acknowledgement or read-back
fails, the write may already have taken effect: read fresh discovery before
deciding on another explicit change. The library never retries or restores
the name. Names are excluded from library debug logs and protocol events.

## Network requirements

The library can be embedded in different products; whichever host runs it is
the *caller*. Discovery-based functions are supported only when the caller is
in the same network segment (IPv4 subnet, broadcast domain) as the kettle.
TCP functions also work across routed segments.

| Port | Protocol | Direction | Used by | Across routed segments |
| --- | --- | --- | --- | --- |
| 6002 | TCP | Caller → kettle, return traffic allowed (stateful) | `async_read_imei`, `async_connect`, status, commands, `async_get_device_info` (API 33), the API 45 write of `async_set_name` | Yes, with a firewall rule |
| 15103 | UDP | Caller → kettle probe; the kettle replies with a **broadcast** to port 15103 of its own subnet | `async_discover`, `async_probe_host`, `async_get_info`, the read-back of `async_set_name` | No; only from the kettle's segment or through a UDP broadcast relay |

The kettle replies to a unicast probe with a broadcast too, so a unicast UDP
firewall rule is not enough. When the kettle is in another segment,
`async_set_name` may apply the name but always fails its read-back: products
should check that the caller has an address in the kettle's subnet before
offering discovery, naming or calibration. The kettle never needs to open a
connection to the caller or to the internet; allow nothing in that direction.
No UDP broadcast relay has been tested.

## Network isolation

The kettle's local protocol has no authentication or encryption. Place it in
an isolated network, block its internet access over IPv4 and IPv6 as
applicable, and prevent other clients from reaching it. Allow the controlling
host to initiate TCP connections to port 6002, with return traffic, and keep
necessary local services such as DHCP available. When discovery is needed,
allow UDP 15103 broadcasts within the kettle's segment; routed discovery
requires a relay or a client in that segment. Do not expose port 6002 to the
internet. Check the firewall policy and logs, and recheck after network changes.

[AppKettle Revival](https://github.com/narthexfire/appkettle-revival/blob/main/docs/protocol.md#12-the-vendor-cloud)
reports an attempt by its kettle to contact `query.jingxuncloud.com`; we have
not independently verified that traffic or the service's current state.
Blocking one hostname or a previously observed address is not a substitute
for blocking internet access. This library uses the configured endpoint but
does not validate that it is local, verify isolation, or control the kettle's
own traffic.

## Protocol references

The library's protocol implementation used public documentation from
[Michael-Hutchinson/appkettle](https://github.com/Michael-Hutchinson/appkettle)
and, for APIs 33, 45 and 4A,
[AppKettle Revival](https://github.com/narthexfire/appkettle-revival/).
See the [protocol specification](https://oleksiyantonov.github.io/aioappkettle/protocol.html)
for sources and observed behavior. No code was copied from these projects.

## Documentation

- [API reference](https://oleksiyantonov.github.io/aioappkettle/api.html)
- [Protocol specification](https://oleksiyantonov.github.io/aioappkettle/protocol.html)
- [Design](https://oleksiyantonov.github.io/aioappkettle/design.html)
- [Requirements](https://oleksiyantonov.github.io/aioappkettle/requirements/index.html)
  and [traceability](https://oleksiyantonov.github.io/aioappkettle/requirements/traceability.html)
- [Versioning](https://oleksiyantonov.github.io/aioappkettle/versioning.html)
  and [changelog](https://github.com/OleksiyAntonov/aioappkettle/blob/main/CHANGELOG.md)
- [Contributing](https://github.com/OleksiyAntonov/aioappkettle/blob/main/CONTRIBUTING.md),
  [code of conduct](https://github.com/OleksiyAntonov/aioappkettle/blob/main/CODE_OF_CONDUCT.md),
  [security policy](https://github.com/OleksiyAntonov/aioappkettle/blob/main/SECURITY.md)
  and [accessibility](https://github.com/OleksiyAntonov/aioappkettle/blob/main/ACCESSIBILITY.md)

## License

Apache License 2.0, see [LICENSE](https://github.com/OleksiyAntonov/aioappkettle/blob/main/LICENSE)
and [NOTICE](https://github.com/OleksiyAntonov/aioappkettle/blob/main/NOTICE).
