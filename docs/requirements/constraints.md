<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Constraints and assumptions

| Item | Value |
| --- | --- |
| Document | Constraints and assumptions |
| Product | `aioappkettle` library |
| Version | 0.1 (draft) |
| Author | Oleksiy Antonov |
| Related | [Requirements overview](index.md), [Design](../design.md) |

- The kettle firmware cannot be modified; the protocol is undocumented by the
  manufacturer, which no longer exists.
- The library supports only kettles that have already joined a Wi-Fi
  network. Wi-Fi pairing (provisioning) of a new or reset kettle is not
  implemented; see the independent
  [AppKettle Revival pairing guide](https://github.com/narthexfire/appkettle-revival/blob/main/docs/re-pairing.md).
- The kettle accepts one TCP client at a time; the original app, Home
  Assistant and any other client cannot be connected simultaneously.
- The local protocol has no authentication or encryption (see the
  [security policy](https://github.com/OleksiyAntonov/aioappkettle/blob/main/SECURITY.md)).
- The kettle answers every discovery probe, unicast or broadcast, with a
  broadcast to UDP 15103 of its own subnet. Routers normally do not forward
  such broadcasts, so discovery and the unicast probe only work when the
  caller is in the kettle's broadcast domain (same VLAN), unless a UDP
  broadcast relay or proxy forwards the reply. No such relay has been
  tested. See [Network segments](#network-segments).
- Requirements marked Open depend on the open points listed in the
  [design](../design.md#open-points).

## Network segments

The library can be used by different products; each product must make sure
that the caller is in the kettle's segment before it relies on discovery.

| Operation | Transport | Same segment as the caller required |
| --- | --- | --- |
| `async_discover`, `async_probe_host`, `async_get_info` | UDP 15103 probe, broadcast reply | Yes |
| `async_set_name` | TCP 6002 write (API 45), then UDP read-back | Yes (the write alone can be applied without verification) |
| `async_read_imei`, `async_connect`, status, commands, `async_get_device_info` | TCP 6002, initiated by the caller | No; a firewall must allow the caller → kettle connection and return traffic |
