# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Sphinx configuration for the aioappkettle documentation site."""

from __future__ import annotations

from pathlib import Path
import sys

from aioappkettle import __version__

sys.path.insert(0, str(Path(__file__).parent / "_ext"))

project = "aioappkettle"
author = "Oleksiy Antonov"
copyright = "2026, Oleksiy Antonov"  # noqa: A001
release = __version__
version = __version__

extensions = [
    "myst_parser",
    "sphinx.ext.autodoc",
    "sphinx.ext.viewcode",
    "sphinxcontrib.mermaid",
    "reqlinks",
]

# System-owned stakeholder needs and safety requirements are defined in the
# ha-appkettle documentation.
_SYSTEM_DOCS = "https://oleksiyantonov.github.io/ha-appkettle/requirements"
reqlinks_external = {
    "STK-": f"{_SYSTEM_DOCS}/stakeholder.html",
    "SR-": f"{_SYSTEM_DOCS}/safety.html",
}

source_suffix = {".md": "markdown"}
root_doc = "index"
exclude_patterns = ["_build", "diagrams"]

myst_heading_anchors = 3
myst_fence_as_directive = ["mermaid"]

autodoc_member_order = "bysource"
autodoc_typehints = "description"

html_theme = "furo"
html_title = f"aioappkettle v{release}"
html_show_sourcelink = False
html_copy_source = False
html_static_path = ["_static"]
html_css_files = ["custom.css"]
