"""
Safe reconnaissance tools exposed to the LLM via function calling.

Every active (network-touching) tool checks the target against
AUTHORIZED_TARGETS from .env. If SAFE_MODE=true (default) and the
target is not authorized, the tool refuses.

Tools implemented:
- http_fetch        : GET a URL (passive)
- dns_lookup        : resolve A/AAAA/MX/TXT/NS records
- whois_lookup      : whois on a domain
- nmap_scan         : run nmap (requires `nmap` binary, target must be authorized)
- port_check        : single-port TCP connect test
"""
from __future__ import annotations

import ipaddress
import json
import os
import shutil
import socket
import subprocess
from typing import Any
from urllib.parse import urlparse

# ---------------------------------------------------------------------------
# Authorization / safe mode
# ---------------------------------------------------------------------------


def _load_authorized() -> list[str]:
    raw = os.getenv("AUTHORIZED_TARGETS", "")
    return [t.strip().lower() for t in raw.split(",") if t.strip()]


def _safe_mode() -> bool:
    return os.getenv("SAFE_MODE", "true").lower() in ("1", "true", "yes")


def _host_from_target(target: str) -> str:
    t = target.strip()
    if "://" in t:
        t = urlparse(t).hostname or t
    if ":" in t and not t.count(":") > 1:  # strip :port for ipv4/hostname
        t = t.split(":", 1)[0]
    return t.lower()


def _target_authorized(target: str) -> tuple[bool, str]:
    """Return (authorized, reason)."""
    if not _safe_mode():
        return True, "SAFE_MODE disabled"

    authorized = _load_authorized()
    if not authorized:
        return False, "AUTHORIZED_TARGETS is empty. Add targets to .env."

    host = _host_from_target(target)
    # resolve to ip for CIDR checks
    try:
        ip = socket.gethostbyname(host)
    except Exception:
        ip = None

    for entry in authorized:
        # exact hostname / suffix match
        if host == entry or host.endswith("." + entry):
            return True, f"matched host '{entry}'"
        # CIDR match
        try:
            net = ipaddress.ip_network(entry, strict=False)
            if ip and ipaddress.ip_address(ip) in net:
                return True, f"IP {ip} is in authorized CIDR {entry}"
        except ValueError:
            pass
        # exact IP
        if ip and ip == entry:
            return True, f"IP {ip} explicitly authorized"

    return (
        False,
        f"Target '{host}' (resolved {ip}) is NOT in AUTHORIZED_TARGETS. "
        "Refusing to avoid illegal scanning.",
    )


def _deny(reason: str) -> dict[str, Any]:
    return {"ok": False, "error": "unauthorized_target", "reason": reason}


# ---------------------------------------------------------------------------
# Passive tools
# ---------------------------------------------------------------------------


def http_fetch(url: str, timeout: int = 15) -> dict[str, Any]:
    """GET a URL. Passive, allowed in safe mode but still checks authorized list."""
    import requests

    ok, reason = _target_authorized(url)
    if not ok:
        return _deny(reason)

    try:
        r = requests.get(
            url,
            timeout=timeout,
            headers={"User-Agent": "PentestAI/0.1 (+authorized-testing)"},
            allow_redirects=True,
        )
        body = r.text
        if len(body) > 20_000:
            body = body[:20_000] + "\n...[truncated]..."
        return {
            "ok": True,
            "status": r.status_code,
            "url": r.url,
            "headers": dict(r.headers),
            "body": body,
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


def dns_lookup(domain: str, record_type: str = "A") -> dict[str, Any]:
    """Resolve DNS records. Passive — always allowed."""
    try:
        import dns.resolver

        answers = dns.resolver.resolve(domain, record_type, lifetime=5)
        return {
            "ok": True,
            "domain": domain,
            "type": record_type,
            "records": [r.to_text() for r in answers],
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


def whois_lookup(domain: str) -> dict[str, Any]:
    """Whois on a domain. Passive — always allowed."""
    try:
        import whois  # python-whois

        w = whois.whois(domain)
        return {"ok": True, "data": {k: str(v) for k, v in dict(w).items() if v}}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# ---------------------------------------------------------------------------
# Active tools
# ---------------------------------------------------------------------------


def port_check(host: str, port: int, timeout: float = 3.0) -> dict[str, Any]:
    """Single TCP connect test. Requires authorized target."""
    ok, reason = _target_authorized(host)
    if not ok:
        return _deny(reason)
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return {"ok": True, "host": host, "port": port, "open": True}
    except (socket.timeout, ConnectionRefusedError, OSError) as e:
        return {"ok": True, "host": host, "port": port, "open": False, "error": str(e)}


def nmap_scan(target: str, options: str = "-sV -T4 --top-ports 100") -> dict[str, Any]:
    """Run nmap. Requires `nmap` installed and target authorized."""
    ok, reason = _target_authorized(target)
    if not ok:
        return _deny(reason)
    if not shutil.which("nmap"):
        return {"ok": False, "error": "nmap binary not found in PATH"}

    # allow-list of option flags we accept, reject shell metacharacters
    if any(c in options for c in ";|&`$><\n"):
        return {"ok": False, "error": "unsafe characters in options"}

    cmd = ["nmap", *options.split(), target]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=300, check=False
        )
        return {
            "ok": True,
            "cmd": " ".join(cmd),
            "stdout": proc.stdout[-10_000:],
            "stderr": proc.stderr[-2_000:],
            "returncode": proc.returncode,
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "nmap timed out after 300s"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# ---------------------------------------------------------------------------
# OpenAI-style tool schemas
# ---------------------------------------------------------------------------

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "http_fetch",
            "description": "HTTP GET a URL. Use for web recon, reading docs, grabbing "
                           "target HTML/headers. Target must be authorized.",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "Absolute URL"},
                    "timeout": {"type": "integer", "default": 15},
                },
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "dns_lookup",
            "description": "Resolve DNS records (A/AAAA/MX/TXT/NS/CNAME). Passive, always allowed.",
            "parameters": {
                "type": "object",
                "properties": {
                    "domain": {"type": "string"},
                    "record_type": {
                        "type": "string",
                        "enum": ["A", "AAAA", "MX", "TXT", "NS", "CNAME", "SOA"],
                        "default": "A",
                    },
                },
                "required": ["domain"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "whois_lookup",
            "description": "Whois information for a domain. Passive.",
            "parameters": {
                "type": "object",
                "properties": {"domain": {"type": "string"}},
                "required": ["domain"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "port_check",
            "description": "Single-port TCP connect test. Target must be authorized.",
            "parameters": {
                "type": "object",
                "properties": {
                    "host": {"type": "string"},
                    "port": {"type": "integer"},
                },
                "required": ["host", "port"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "nmap_scan",
            "description": "Run nmap against an authorized target. Default: -sV -T4 --top-ports 100.",
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {"type": "string"},
                    "options": {
                        "type": "string",
                        "description": "nmap flags, no shell metacharacters",
                        "default": "-sV -T4 --top-ports 100",
                    },
                },
                "required": ["target"],
            },
        },
    },
]

TOOL_FUNCTIONS = {
    "http_fetch": http_fetch,
    "dns_lookup": dns_lookup,
    "whois_lookup": whois_lookup,
    "port_check": port_check,
    "nmap_scan": nmap_scan,
}


def call_tool(name: str, arguments: str | dict) -> str:
    """Dispatch a tool call. Returns a JSON string (for LLM consumption)."""
    if name not in TOOL_FUNCTIONS:
        return json.dumps({"ok": False, "error": f"unknown tool '{name}'"})
    try:
        args = json.loads(arguments) if isinstance(arguments, str) else (arguments or {})
    except json.JSONDecodeError:
        return json.dumps({"ok": False, "error": "invalid JSON arguments"})
    try:
        result = TOOL_FUNCTIONS[name](**args)
    except TypeError as e:
        return json.dumps({"ok": False, "error": f"bad arguments: {e}"})
    except Exception as e:
        return json.dumps({"ok": False, "error": f"tool crashed: {e}"})
    return json.dumps(result, default=str)[:15_000]
