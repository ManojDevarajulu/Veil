"""Zero-dependency stdio MCP server for Veil (JSON-RPC 2.0).

Exposes four local tools:
- ``veil_detect``  — detect PHI/PII spans with offsets and ``needs_review`` flags
- ``veil_redact``  — fail-closed reversible redaction returning ``redacted_text`` + local ``token_map``
- ``veil_restore`` — single-pass byte-exact restoration of placeholders from ``token_map``
- ``veil_audit``   — PHI-free SHA-256 digest and counts by category

Run with:
    python -m veil.mcp_server
"""

from __future__ import annotations

import json
import sys
from typing import Any, Callable

from veil.reversible import audit_summary, redact_reversible, restore
from veil.rules import detect_rules
from veil.service import Pipeline

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "veil-mcp", "version": "0.2.0"}


def _load_pipeline() -> tuple[Pipeline, str]:
    """Prefer rules + local clinical NER model; fall back cleanly to rules-only."""
    try:
        from veil.model import detect_model, local_model_path

        local_model_path()
        return Pipeline(detect_rules, detect_model), "rules+model"
    except Exception:
        return Pipeline(detect_rules, lambda _text: []), "rules-only"


TOOLS: list[dict[str, Any]] = [
    {
        "name": "veil_detect",
        "description": (
            "Detect PHI/PII spans in clinical or administrative text. Returns character offsets, "
            "categories, sources, and needs_review flags without storing or transmitting text."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Input text to scan for identifiers."},
            },
            "required": ["text"],
        },
    },
    {
        "name": "veil_redact",
        "description": (
            "Fail-closed reversible redaction. Replaces detected identifiers with numbered "
            "placeholders (e.g. [NAME_1], [MRN_1]) and returns a local token_map for restoration. "
            "Set strict_review=true to block output when any ambiguous span requires human review."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Input text to redact."},
                "strict_review": {
                    "type": "boolean",
                    "description": "If true, block returning redacted_text when needs_review_count > 0.",
                    "default": False,
                },
            },
            "required": ["text"],
        },
    },
    {
        "name": "veil_restore",
        "description": (
            "Restore placeholders (e.g. [NAME_1], [ID_1]) in an LLM reply back to their original "
            "values using the local token_map returned by veil_redact. Single-pass and byte-exact."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Text containing placeholders to restore."},
                "token_map": {
                    "type": "object",
                    "additionalProperties": {"type": "string"},
                    "description": "Mapping of placeholder tokens to original values.",
                },
            },
            "required": ["text", "token_map"],
        },
    },
    {
        "name": "veil_audit",
        "description": (
            "Return a PHI-free audit summary (SHA-256 digest, total findings, needs_review_count, "
            "and counts by category). Never includes raw identifier text."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Input text to audit."},
            },
            "required": ["text"],
        },
    },
]


def call_tool(
    name: str,
    arguments: dict[str, Any],
    pipeline_loader: Callable[[], tuple[Pipeline, str]] = _load_pipeline,
) -> tuple[dict[str, Any], bool]:
    """Execute one MCP tool and return ``(payload, is_error)``."""
    pipeline, mode = pipeline_loader()
    try:
        if name == "veil_detect":
            text = arguments.get("text")
            if not isinstance(text, str):
                return {"error": "argument 'text' must be a string"}, True
            findings = pipeline.find(text)
            return {
                "detector_mode": mode,
                "findings": [
                    {
                        "id": f.id,
                        "start": f.start,
                        "end": f.end,
                        "category": f.category.value,
                        "needs_review": f.needs_review,
                        "reason": f.reason,
                        "sources": list(f.sources),
                    }
                    for f in findings
                ],
                "total": len(findings),
                "needs_review_count": sum(1 for f in findings if f.needs_review),
            }, False

        if name == "veil_redact":
            text = arguments.get("text")
            if not isinstance(text, str):
                return {"error": "argument 'text' must be a string"}, True
            strict_review = bool(arguments.get("strict_review", False))
            findings = pipeline.find(text)
            result = redact_reversible(text, findings)
            if strict_review and result.needs_review_count > 0:
                return {
                    "blocked": True,
                    "reason": "strict_review is enabled and ambiguous spans require human review",
                    "needs_review_count": result.needs_review_count,
                    "sha256": result.sha256,
                    "counts_by_category": result.counts,
                    "detector_mode": mode,
                }, True
            return {
                "redacted_text": result.redacted_text,
                "token_map": result.token_map,
                "sha256": result.sha256,
                "counts_by_category": result.counts,
                "needs_review_count": result.needs_review_count,
                "detector_mode": mode,
            }, False

        if name == "veil_restore":
            text = arguments.get("text")
            token_map = arguments.get("token_map")
            if not isinstance(text, str) or not isinstance(token_map, dict):
                return {"error": "arguments 'text' (string) and 'token_map' (object) are required"}, True
            clean_map = {str(k): str(v) for k, v in token_map.items()}
            restored_text, replaced_count = restore(text, clean_map)
            return {
                "restored_text": restored_text,
                "replaced_count": replaced_count,
            }, False

        if name == "veil_audit":
            text = arguments.get("text")
            if not isinstance(text, str):
                return {"error": "argument 'text' must be a string"}, True
            findings = pipeline.find(text)
            summary = audit_summary(text, findings)
            summary["detector_mode"] = mode
            return summary, False

        return {"error": f"Unknown tool: {name}"}, True
    except Exception as exc:
        # Fail closed: never return raw input text on detector error.
        return {"blocked": True, "error": f"{type(exc).__name__}: {exc}"}, True


def handle_message(
    msg: dict[str, Any],
    pipeline_loader: Callable[[], tuple[Pipeline, str]] = _load_pipeline,
) -> dict[str, Any] | None:
    """Process one JSON-RPC 2.0 message and return a response dict (or None for notifications)."""
    msg_id = msg.get("id")
    method = msg.get("method")
    params = msg.get("params") or {}

    if method == "notifications/initialized" or msg_id is None:
        return None
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        name = params.get("name", "")
        arguments = params.get("arguments") or {}
        payload, is_error = call_tool(name, arguments, pipeline_loader=pipeline_loader)
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "content": [{"type": "text", "text": json.dumps(payload)}],
                "isError": is_error,
            },
        }
    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            sys.stdout.write(json.dumps(err) + "\n")
            sys.stdout.flush()
            continue
        reply = handle_message(msg)
        if reply is not None:
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
