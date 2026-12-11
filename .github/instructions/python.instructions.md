---
applyTo: "**/*.py"
---
<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Python rules

- Start every file with the two SPDX comment lines, then a module docstring.
- Use `from __future__ import annotations`, full type hints (mypy strict) and
  timezone-aware datetimes.
- Keep lines within 100 characters; let `ruff format` decide formatting.
- Catch specific exceptions and map them to the `AppKettleError` hierarchy;
  no broad `except Exception`.
