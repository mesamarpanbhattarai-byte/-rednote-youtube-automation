"""Channel locks per channel (user strict rules).

- main (SB_Robloxy): Roblox Shorts ONLY (<=179s vertical), Numbers music.
- ch2 (Sound Goofy / SFX Rankings): funny RANKING long-form ONLY,
  RedNote sources, SFX-led editing. Long-form allowed here (mixed clips).
Override only when the user explicitly allows it for that run.
"""
import os

LOCKS = {
    "main": {"style": "roblox", "format": "shorts"},
    "ch2": {"style": "funny", "format": "ranking_long"},
    "ch3": {"style": "faceless", "format": "faceless_mix"},
}


def evaluate(style: str, channel: str = "main", allow: bool | None = None) -> tuple[bool, str]:
    if allow is None:
        allow = os.environ.get("ALLOW_NON_ROBLOX", "").lower() in ("1", "true", "yes")
    if allow:
        return True, "channel lock overridden by user (ALLOW_NON_ROBLOX=1)"
    lock = LOCKS.get(channel or "main")
    if lock is None:
        return False, f"channel {channel!r} not locked/known (known: {sorted(LOCKS)})"
    if (style or "").lower() != lock["style"]:
        return False, (f"channel {channel} locked to style '{lock['style']}' "
                       f"({lock['format']}), got {style!r}")
    return True, f"{channel} lock ok ({lock['format']})"


def format_for(channel: str) -> str:
    return LOCKS.get(channel or "main", {}).get("format", "shorts")
