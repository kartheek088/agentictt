"""Security, SSRF protection, formula-injection escaping, and audit logging for Placement."""

from __future__ import annotations

import ipaddress
import re
import socket
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from backend.placement.models import PlacementAuditLog

ALLOWED_UPLOAD_EXTENSIONS = {".xlsx", ".xls", ".csv", ".pdf", ".docx", ".txt", ".md", ".png", ".jpg", ".jpeg", ".webp"}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB

CONFIDENTIAL_FIELDS = {"email", "phone"}

ALLOWED_EXTERNAL_HOSTS = {
    "github.com",
    "www.github.com",
    "api.github.com",
    "raw.githubusercontent.com",
    "linkedin.com",
    "www.linkedin.com",
}

_PRIVATE_NETS = [
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
]

_INJECTION_PATTERNS = [
    re.compile(r"(?i)ignore\s+(all\s+)?previous\s+instructions"),
    re.compile(r"(?i)system\s*prompt"),
    re.compile(r"(?i)execute\s+(sql|shell|bash|command)"),
    re.compile(r"(?i)bypass\s+(security|auth|constraint|validation)"),
    re.compile(r"(?i)override\s+(system|policy|rules)"),
]


def validate_upload(filename: str, content: bytes) -> Optional[str]:
    """Return an error string if upload is invalid, else None."""
    if not filename:
        return "Filename is required."
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_UPLOAD_EXTENSIONS:
        return f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(ALLOWED_UPLOAD_EXTENSIONS))}."
    if len(content) == 0:
        return "Uploaded file is empty."
    if len(content) > MAX_UPLOAD_BYTES:
        return f"File exceeds maximum allowed size ({MAX_UPLOAD_BYTES // (1024 * 1024)} MB)."
    return None


def sanitize_spreadsheet_cell(value: Any) -> Any:
    """Prevent CSV/Excel formula injection by prefixing dangerous leading characters."""
    if not isinstance(value, str):
        return value
    if value and value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def sanitize_untrusted_text(text: str, max_chars: int = 20000) -> str:
    """Neutralize prompt-injection directives in uploaded docs or external profiles."""
    if not text:
        return ""
    cleaned = text[:max_chars]
    for pat in _INJECTION_PATTERNS:
        cleaned = pat.sub("[UNTRUSTED_DIRECTIVE_REDACTED]", cleaned)
    return cleaned


def validate_external_url(url: str, allowed_hosts: Optional[Iterable[str]] = None) -> tuple[bool, str]:
    """Validate an external URL against SSRF, private IPs, and host allowlists."""
    raw = (url or "").strip()
    if not raw:
        return False, "Empty URL."
    try:
        parsed = urlparse(raw)
    except Exception:
        return False, "Malformed URL."

    if parsed.scheme.lower() != "https":
        return False, "Only HTTPS URLs are permitted for external retrieval."

    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False, "URL missing hostname."

    if host in {"localhost", "0.0.0.0"} or host.endswith(".local") or host.endswith(".internal"):
        return False, f"Blocked internal/local host: {host}"

    hosts_allow = set(allowed_hosts) if allowed_hosts is not None else ALLOWED_EXTERNAL_HOSTS
    if host not in hosts_allow:
        return False, f"Host '{host}' is not in the permitted external host allowlist."

    # Check literal IP addresses
    try:
        ip_obj = ipaddress.ip_address(host)
        if any(ip_obj in net for net in _PRIVATE_NETS) or ip_obj.is_private or ip_obj.is_loopback:
            return False, f"Blocked private/loopback IP address: {host}"
    except ValueError:
        # Hostname: resolve DNS if possible, fail closed if it resolves to private IP
        try:
            infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
            for info in infos:
                addr = info[4][0]
                ip_obj = ipaddress.ip_address(addr)
                if any(ip_obj in net for net in _PRIVATE_NETS) or ip_obj.is_private or ip_obj.is_loopback:
                    return False, f"Host '{host}' resolved to restricted IP '{addr}'."
        except socket.gaierror:
            # Offline/test environment: allowlist check already passed
            pass

    return True, "ok"


def redact_confidential_fields(
    row: Dict[str, Any],
    include_confidential: bool = False,
) -> Dict[str, Any]:
    """Remove confidential contact fields unless explicitly authorized."""
    if include_confidential:
        return dict(row)
    return {k: v for k, v in row.items() if k not in CONFIDENTIAL_FIELDS}


def record_audit(
    db: Session,
    actor: str,
    action: str,
    target_type: str = "",
    target_id: Any = "",
    details: Optional[Dict[str, Any]] = None,
) -> None:
    """Write an immutable audit log entry for placement operations."""
    log = PlacementAuditLog(
        actor=actor or "faculty",
        action=action,
        target_type=target_type,
        target_id=str(target_id or ""),
        details=details or {},
        created_at=datetime.now(timezone.utc),
    )
    db.add(log)
