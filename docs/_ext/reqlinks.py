# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Link requirement IDs in documentation tables to their definition rows.

A table whose first header cell is ``ID`` defines requirements: each body row
whose first cell is a requirement ID gets that ID (lower case) as its HTML
anchor. In every table, requirement IDs become links to their definition row,
or to ``reqlinks_external`` pages for IDs owned by another repository; existing
page links whose text is a single ID are pointed at the row. IDs and
single-ID cells carry the ``req-id`` class so they never wrap.
"""

from __future__ import annotations

import re
from typing import Any

from docutils import nodes
from sphinx.application import Sphinx
from sphinx.environment import BuildEnvironment

ID_PATTERN = re.compile(r"\b(?:FR-(?:LIB|INT)|NFR-[A-Z0-9]+|SR|STK|UI)-\d{3}\b")
_ENV_KEY = "reqlinks_definitions"


def _definitions(env: BuildEnvironment) -> dict[str, str]:
    if not hasattr(env, _ENV_KEY):
        setattr(env, _ENV_KEY, {})
    result: dict[str, str] = getattr(env, _ENV_KEY)
    return result


def _first_header_text(table: nodes.table) -> str:
    for thead in table.findall(nodes.thead):
        for entry in thead.findall(nodes.entry):
            return entry.astext().strip()
    return ""


def _collect(app: Sphinx, doctree: nodes.document) -> None:
    definitions = _definitions(app.env)
    for table in doctree.findall(nodes.table):
        if _first_header_text(table) != "ID":
            continue
        for thead in table.findall(nodes.thead):
            for row in thead.findall(nodes.row):
                headers = [child.astext().strip() for child in row.children]
                if "Rationale" in headers:
                    index = headers.index("Rationale")
                    for table_row in table.findall(nodes.row):
                        entries = [
                            child for child in table_row.children if isinstance(child, nodes.entry)
                        ]
                        if index < len(entries):
                            entries[index]["classes"].append("rationale-cell")
        for tbody in table.findall(nodes.tbody):
            for row in tbody.findall(nodes.row):
                entries = [child for child in row.children if isinstance(child, nodes.entry)]
                if not entries:
                    continue
                req_id = entries[0].astext().strip()
                if ID_PATTERN.fullmatch(req_id):
                    row["ids"].append(req_id.lower())
                    definitions[req_id] = app.env.docname


def _purge(_app: Sphinx, env: BuildEnvironment, docname: str) -> None:
    definitions = _definitions(env)
    for req_id in [key for key, value in definitions.items() if value == docname]:
        del definitions[req_id]


def _merge(
    _app: Sphinx, env: BuildEnvironment, _docnames: set[str], other: BuildEnvironment
) -> None:
    _definitions(env).update(_definitions(other))


def _target(app: Sphinx, fromdocname: str, req_id: str) -> tuple[str, bool] | None:
    docname = _definitions(app.env).get(req_id)
    if docname is not None:
        uri = "" if docname == fromdocname else app.builder.get_relative_uri(fromdocname, docname)
        return f"{uri}#{req_id.lower()}", True
    external: dict[str, str] = app.config.reqlinks_external
    for prefix in sorted(external, key=len, reverse=True):
        if req_id.startswith(prefix):
            return f"{external[prefix]}#{req_id.lower()}", False
    return None


def _skip(node: nodes.Node) -> bool:
    parent = node.parent
    while parent is not None:
        if isinstance(parent, (nodes.literal, nodes.reference, nodes.FixedTextElement)):
            return True
        parent = parent.parent
    return False


def _link(app: Sphinx, fromdocname: str, source: str) -> list[nodes.Node]:
    result: list[nodes.Node] = []
    position = 0
    for match in ID_PATTERN.finditer(source):
        if match.start() > position:
            result.append(nodes.Text(source[position : match.start()]))
        req_id = match.group(0)
        target = _target(app, fromdocname, req_id)
        if target is None:
            result.append(nodes.inline(req_id, req_id, classes=["req-id"]))
        else:
            uri, internal = target
            result.append(
                nodes.reference(req_id, req_id, refuri=uri, internal=internal, classes=["req-id"])
            )
        position = match.end()
    if position < len(source):
        result.append(nodes.Text(source[position:]))
    return result


def _resolve(app: Sphinx, doctree: nodes.document, fromdocname: str) -> None:
    for table in doctree.findall(nodes.table):
        for entry in table.findall(nodes.entry):
            if ID_PATTERN.fullmatch(entry.astext().strip()):
                entry["classes"].append("req-id")
        for reference in table.findall(nodes.reference):
            req_id = reference.astext().strip()
            if not ID_PATTERN.fullmatch(req_id) or "#" in reference.get("refuri", "#"):
                continue
            target = _target(app, fromdocname, req_id)
            if target is not None:
                reference["refuri"] = target[0]
                reference["classes"].append("req-id")
        for text in list(table.findall(nodes.Text)):
            if _skip(text) or not ID_PATTERN.search(text.astext()):
                continue
            parent = text.parent
            index = parent.index(text)
            parent.remove(text)
            for offset, new_node in enumerate(_link(app, fromdocname, text.astext())):
                parent.insert(index + offset, new_node)


def setup(app: Sphinx) -> dict[str, Any]:
    """Register the requirement link handlers."""
    app.add_config_value("reqlinks_external", {}, "env")
    app.connect("doctree-read", _collect)
    app.connect("env-purge-doc", _purge)
    app.connect("env-merge-info", _merge)
    app.connect("doctree-resolved", _resolve)
    return {"version": "1", "parallel_read_safe": True, "parallel_write_safe": True}
