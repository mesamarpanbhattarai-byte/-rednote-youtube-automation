"""Editing styles with FEEL (user rule, Dec 27-29).

Flat one-preset grading has no feel and plays no role in retention.
Styles are complete recipes: filterchain + auto-exposure target +
punch-zoom mode + audio mix (narration + Numbers only) + captions.
STRICT SOURCE MUTE (user rule, Dec 30): orig_gain is 0.0 in EVERY style -
the downloaded RedNote video's own audio never enters the mix.
Routed per channel by resolve_style(); per-item hints win (satisfying/horror).
"""

STYLES = {
    "cinematic_realistic": {
        "preset": (
            "crop=iw*0.94:ih*0.94:(iw-iw*0.94)/2:(ih-ih*0.94)/2\n"
            "eq=brightness=0.0:contrast=1.10:saturation=1.06:gamma=1.02\n"
            "colorbalance=rs=-0.04:gs=0.01:bs=0.06:rm=-0.02:gm=0:bm=0.03:rh=0.03:gh=0:bh=-0.01\n"
            "curves=all='0/0.03 0.25/0.22 0.5/0.50 0.75/0.79 1/1'\n"
            "hue=h=0:s=1.0\n"
            "unsharp=5:5:0.6\n"
            "vignette=PI/3\n"
            "noise=alls=2:allf=t"
        ),
        "exposure_target": 0.44, "zoom_mode": "hooks", "caption_accent": "white",
        "orig_gain": 0.0, "music": True, "narration": True, "captions": "burned",
    },
    "pop_ranking": {
        "preset": (
            "crop=iw*0.92:ih*0.92:(iw-iw*0.92)/2:(ih-ih*0.92)/2\n"
            "eq=brightness=0.0:contrast=1.18:saturation=1.30:gamma=0.98\n"
            "curves=all='0/0 0.25/0.20 0.5/0.50 0.75/0.84 1/1'\n"
            "hue=h=0:s=1.10\n"
            "unsharp=5:5:1.0\n"
            "vignette=PI/4\n"
            "noise=alls=3:allf=t"
        ),
        "exposure_target": 0.48, "zoom_mode": "every", "caption_accent": "yellow",
        "orig_gain": 0.0, "music": True, "narration": True, "captions": "burned",
    },
    "horror_dark": {
        "preset": (
            "crop=iw*0.94:ih*0.94:(iw-iw*0.94)/2:(ih-ih*0.94)/2\n"
            "eq=brightness=0.0:contrast=1.22:saturation=0.72:gamma=0.92\n"
            "colorbalance=rs=-0.06:gs=0.0:bs=0.12:rm=-0.04:gm=0:bm=0.02:rh=0:gh=0:bh=0.06\n"
            "curves=all='0/0 0.25/0.14 0.5/0.42 0.75/0.74 1/1'\n"
            "hue=h=0:s=0.95\n"
            "unsharp=5:5:0.7\n"
            "vignette=PI/5\n"
            "noise=alls=10:allf=t"
        ),
        "exposure_target": 0.34, "zoom_mode": "hooks", "caption_accent": "white",
        "orig_gain": 0.0, "music": True, "narration": True, "captions": "burned",
    },
    "satisfying_clean": {
        # Skill rule: footage passes through untouched - grade on purpose only.
        "preset": (
            "crop=iw*1.0:ih*1.0:0:0\n"
            "eq=brightness=0.0:contrast=1.03:saturation=1.05:gamma=1.0\n"
            "unsharp=5:5:0.3"
        ),
        "exposure_target": 0.46, "zoom_mode": "none", "caption_accent": "white",
        "orig_gain": 0.0, "music": False, "narration": False, "captions": "none",
    },
}

# Channel defaults (locked): main real-film feel, ch2 pop energy, ch3 by item kind.
CHANNEL_STYLE = {"main": "cinematic_realistic", "ch2": "pop_ranking", "ch3": "cinematic_realistic"}
HINTS = [
    (("satisfying", "asmr", "oddly"), "satisfying_clean"),
    (("horror", "scary", "ghost", "vampire", "haunted"), "horror_dark"),
    (("ranking", "ranked", "fails", "funny"), "pop_ranking"),
]


def resolve_style(channel: str = "main", hint_text: str = "") -> str:
    h = (hint_text or "").lower()
    for keys, style in HINTS:
        if any(k in h for k in keys) and (channel or "main") != "main":
            return style
    if (channel or "main") == "main" and any(k in h for k in ("horror", "scary", "ghost", "vampire", "haunted")):
        return "horror_dark"  # roblox horror stories still feel horror (vampire town)
    return CHANNEL_STYLE.get(channel or "main", "cinematic_realistic")


def get_style(name: str) -> dict:
    return STYLES[name]


def zoom_windows_for(style_name: str, script) -> list:
    """Punch-zoom windows from script segments per style zoom_mode."""
    if not script or style_name not in STYLES:
        return []
    mode = STYLES[style_name]["zoom_mode"]
    if mode == "none":
        return []
    if mode == "every":
        return [(float(s.start), float(s.end)) for s in script]
    idx = sorted({0, len(script) // 2, len(script) - 1})
    return [(float(script[i].start), float(script[i].end)) for i in idx]
