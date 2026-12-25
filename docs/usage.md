<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Usage

```{warning}
Only switch the kettle on when it contains water, and stay close by
while it is heating.
```

Install the package using the [installation guide](installation.md).
The following example listens for status updates without starting heating.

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

Standby (code 2) does not report whether the kettle is on its base; the
client keeps the last confirmed position. A new client starts with an unknown
position, so standby temperature and level stay `None` until a status confirms
it. To keep readings across a short restart, pass the position you confirmed
just before as `AppKettleClient(..., on_base=True)`. Only do so when the
restart was shorter than the base's standby delay (about 180 s observed):
otherwise the kettle may have been lifted meanwhile and the readings would be
stale. The position holds only within one session: standalone calls and a
reconnected persistent session start unknown again; the seed applies only
until the first session ends or the push watchdog detects silence.
`async_boil` requires a confirmed on-base position before waking or heating.
On a fresh standalone or reconnected persistent session, standby alone
cannot establish that position. Without a confirmed position, the call
raises `AppKettleCommandRejectedError` before sending wake (API 41) or boil
(API 39). If the kettle is seated but reports only standby, reseat it and
wait for status to confirm the position before requesting boil again.

If a push with another serial completes a recovery probe or an explicit
status read, or an explicit read times out, and no frame with the request
serial has arrived since, the next operation that requests API 36
(`async_get_status`, `async_boil`, or `async_keep_warm_start`) opens a new
connection before reading status.
This keeps a late reply from satisfying the new request. A successful replacement
is silent; a failed or cancelled replacement notifies `on_disconnect`.
If a discarded reply conflicts with the status used to authorize heating,
the operation rejects any remaining wake or heating command. Stop does
not read status first and can still use the existing connection. No
command is replayed.
A Stop queued during replacement can open a fresh connection if the new
session drops after its handshake, before Stop is sent. A call started
after disconnection still requires `async_connect` first.
Once an operation acquires the client lock, waiting for a running probe,
reconnecting, and sending requests and receiving replies all share its
configured `timeout`. Timing out while waiting does not stop the probe.
Explicitly cancelling the operation while it waits for a probe closes the
persistent session and calls `on_disconnect`.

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

See the [API reference](api.md) for client methods and their error conditions,
and [unsupported commands](unsupported-commands.md) for deliberate exclusions.
