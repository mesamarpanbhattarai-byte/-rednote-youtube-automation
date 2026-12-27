"""Channel lock (user strict rule): SB_Robloxy = Roblox Shorts only.

Uploads are refused unless style == roblox (and channel == main).
Override only when the user explicitly allows it for that run
(ALLOW_NON_ROBLOX=1). Kept separate from the Shorts format gate.
"""
import os

LOCKED_CHANNEL = "main"
LOCKED_STYLE = "roblox"


def evaluate(style: str, channel: str = "main", allow: bool | None = None) -> tuple[bool, str]:
    if allow is None:
        allow = os.environ.get("ALLOW_NON_ROBLOX", "").lower() in ("1", "true", "yes")
    if allow:
        return True, "non-roblox allowed by user (ALLOW_NON_ROBLOX=1)"
    if (channel or "main") != LOCKED_CHANNEL:
        return False, f"channel locked to {LOCKED_CHANNEL}, got {channel!r}"
    if (style or "").lower() != LOCKED_STYLE:
        return False, f"style locked to '{LOCKED_STYLE}', got {style!r} (ret-tag the queue line [roblox] or say ALLOW_NON_ROBLOX)"
    return True, "roblox shorts lock ok"
