import logging
from typing import Any, Dict, List, Union

logger = logging.getLogger("approval-service")

# A set of case-insensitive substrings that identify sensitive fields
SENSITIVE_PATTERNS = {
    "secret",
    "token",
    "password",
    "key",
    "email",
    "url",
    "signed_url",
    "storage_key",
    "provider_url",
    "payload",
    "credential",
    "authorization"
}


def scrub_secrets(data: Any) -> Any:
    """
    Recursively scrubs sensitive keys from dictionaries and lists.
    Replaces their values with "[REDACTED]".
    """
    if isinstance(data, dict):
        scrubbed = {}
        for k, v in data.items():
            key_lower = k.lower()
            if any(pattern in key_lower for pattern in SENSITIVE_PATTERNS):
                scrubbed[k] = "[REDACTED]"
            else:
                scrubbed[k] = scrub_secrets(v)
        return scrubbed
    elif isinstance(data, list):
        return [scrub_secrets(item) for item in data]
    return data
