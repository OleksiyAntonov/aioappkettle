<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# aioappkettle

Asynchronous, local-only Python library for the AppKettle Wi-Fi kettle. It
uses asyncio and the Python standard library only; no cloud account or extra
service is needed.

The protocol implementation used public sources including
[AppKettle Revival](https://github.com/narthexfire/appkettle-revival/) for
API 4A. See the [protocol specification](protocol.md) for
the references and the distinction between external reports and this
project's observations.

```{important}
This project is not made by, endorsed by or connected to iFavine, the former
maker of AppKettle. You use it at your own risk; it is provided "AS IS" under
the Apache License 2.0.
```

```{toctree}
:caption: Getting started
:maxdepth: 2

installation
usage
```

```{toctree}
:caption: Reference
:maxdepth: 2

api
protocol
unsupported-commands
```

```{toctree}
:caption: Development
:maxdepth: 2

requirements/index
design
live-verification
development
versioning
```
