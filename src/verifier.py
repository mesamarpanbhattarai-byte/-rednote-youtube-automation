"""System checklist verifier.

Checks the whole automation for glitches before a run: secrets present
(names only, never values), keeper/state consistency, duplicate locks,
ffmpeg rubberband support, queue entries that would be skipped, and
provider quotas/balances where a free endpoint exists. Exit code 1 if
any check FAILs. Run: python -m src.verifier [--out docs/channel-checklist.md]
"""
import argparse
import json
import os
import statistics
import subprocess
from pathlib import Path

REQUIRED_SECRETS = ["GEMINI_API_KEY", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN"]
OPTIONAL_SECRETS = [
    "FISH_API_KEY", "FISH_VOICE_ID", "CLEANVOICE_API_KEY", "OPENROUTER_API_KEY",
    "NVIDIA_API_KEY", "GROQ_API_KEY", "ORCAROUTER_API_KEY",
]


def check_env_presence(env, names) -> dict:
    return {n: bool(env.get(n)) for n in names}


def keeper_consistency(data) -> list[str]:
    issues: list[str] = []
    links = (data or {}).get("links", {})
    seen: dict[str, str] = {}
    for key, e in links.items():
        if not isinstance(e, dict):
            issues.append(f"entry {key}: not an object")
            continue
        if e.get("status") == "uploaded" and not e.get("youtube_id"):
            issues.append(f"entry {key}: status uploaded but no youtube_id")
        yid = e.get("youtube_id")
        if yid:
            if yid in seen:
                issues.append(f"duplicate youtube_id {yid}: entries {seen[yid]} and {key}")
            seen[yid] = key
    return issues


def _load_dotenv(path: Path) -> dict:
    out = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    return out


def _check(name, status, detail):
    return {"name": name, "status": status, "detail": detail}


def run_checks(env=None, keeper_path="links-keeper.json", state_path="state/processed.json", queue_path="queue.txt") -> dict:
    checks = []
    effective = {}
    effective.update(_load_dotenv(Path(".env")))
    effective.update(os.environ if env is None else env)

    presence = check_env_presence(effective, REQUIRED_SECRETS + OPTIONAL_SECRETS)
    # Local Google credentials may live in work/google_creds.json instead of env vars.
    _gc = Path("work/google_creds.json")
    if _gc.exists():
        try:
            _d = json.loads(_gc.read_text(encoding="utf-8"))
            if _d.get("client_id"):
                presence["GOOGLE_CLIENT_ID"] = True
            if _d.get("client_secret"):
                presence["GOOGLE_CLIENT_SECRET"] = True
            if _d.get("refresh_token_real") or _d.get("refresh_token"):
                presence["GOOGLE_REFRESH_TOKEN"] = True
        except Exception:
            pass
    missing_req = [n for n in REQUIRED_SECRETS if not presence[n]]
    missing_opt = [n for n in OPTIONAL_SECRETS if not presence[n]]
    checks.append(
        _check(
            "required secrets",
            "pass" if not missing_req else "fail",
            "all present" if not missing_req else f"missing: {', '.join(missing_req)}",
        )
    )
    checks.append(
        _check(
            "optional provider secrets",
            "pass" if not missing_opt else "warn",
            "all present" if not missing_opt else f"missing (features degraded): {', '.join(missing_opt)}",
        )
    )
    fallbacks = [n for n in ["OPENROUTER_API_KEY", "GROQ_API_KEY", "NVIDIA_API_KEY", "ORCAROUTER_API_KEY"] if presence.get(n)]
    checks.append(
        _check(
            "Gemini quota fallback",
            "pass" if fallbacks else "warn",
            f"fallback critics available: {fallbacks}" if fallbacks else "no fallback provider keys; Gemini 20/day/model quota is a hard stop",
        )
    )

    # Keeper + state consistency
    keeper_data = {}
    kp = Path(keeper_path)
    if kp.exists():
        try:
            keeper_data = json.loads(kp.read_text(encoding="utf-8"))
            issues = keeper_consistency(keeper_data)
            checks.append(_check("link keeper consistency", "fail" if issues else "pass", "; ".join(issues) if issues else f"{len(keeper_data.get('links', {}))} entries, no duplicates"))
        except Exception as exc:
            checks.append(_check("link keeper consistency", "fail", f"invalid JSON: {exc}"))
    else:
        checks.append(_check("link keeper consistency", "warn", "no keeper file yet (created on first upload)"))

    sp = Path(state_path)
    if sp.exists():
        try:
            state = json.loads(sp.read_text(encoding="utf-8"))
            keeper_ids = {e.get("youtube_id") for e in keeper_data.get("links", {}).values() if e.get("youtube_id")}
            state_ids = {v.get("youtube_id") for v in state.values() if isinstance(v, dict) and v.get("youtube_id")}
            only_keeper = keeper_ids - state_ids
            only_state = state_ids - keeper_ids
            if only_keeper or only_state:
                checks.append(_check("keeper/state sync", "warn", f"only in keeper: {sorted(only_keeper)}; only in state: {sorted(only_state)}"))
            else:
                checks.append(_check("keeper/state sync", "pass", "keeper and state agree on uploaded videos"))
        except Exception as exc:
            checks.append(_check("keeper/state sync", "fail", f"invalid state JSON: {exc}"))
    else:
        checks.append(_check("keeper/state sync", "warn", "no state file yet"))

    # Queue entries that would be skipped as already handled
    qp = Path(queue_path)
    if qp.exists() and keeper_data:
        from .keeper import Keeper

        k = Keeper(path=keeper_path)
        blocked = []
        for line in qp.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if k.is_blocked(line):
                blocked.append(line)
        checks.append(_check("queue duplicates", "warn" if blocked else "pass", f"{len(blocked)} queued link(s) already locked (will be skipped)" if blocked else "no queued link is locked"))

    # Channels registry (multi-channel readiness)
    chp = Path("channels.json")
    if chp.exists():
        try:
            chans = json.loads(chp.read_text(encoding="utf-8")).get("channels", [])
            unconfigured = [
                c.get("id")
                for c in chans
                if c.get("id") not in (None, "main") and not effective.get(f"GOOGLE_REFRESH_TOKEN_{str(c.get('id')).upper()}")
            ]
            checks.append(
                _check(
                    "channels registry",
                    "pass" if not unconfigured else "warn",
                    f"{len(chans)} channel(s) registered, all configured" if not unconfigured else f"{len(chans)} channel(s); not configured yet: {unconfigured}",
                )
            )
        except Exception as exc:
            checks.append(_check("channels registry", "fail", f"invalid channels.json: {exc}"))
    else:
        checks.append(_check("channels registry", "warn", "no channels.json (single main channel mode)"))

    # ffmpeg + rubberband
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True, timeout=60)
        has_rb = "rubberband" in (r.stdout + r.stderr)
        checks.append(_check("ffmpeg rubberband (pitch)", "pass" if has_rb else "warn", "available" if has_rb else "MISSING: pitch-shift steps will be skipped"))
    except Exception as exc:
        checks.append(_check("ffmpeg rubberband (pitch)", "fail", f"ffmpeg not runnable: {exc}"))

    # Cleanvoice balance (free GET, no spend)
    cv_key = effective.get("CLEANVOICE_API_KEY")
    if cv_key:
        try:
            import urllib.request

            req = urllib.request.Request("https://api.cleanvoice.ai/v1/account", headers={"X-API-Key": cv_key})
            with urllib.request.urlopen(req, timeout=30) as resp:
                credit = json.loads(resp.read().decode()).get("credit", {})
                total = credit.get("total")
                status = "pass" if (total or 0) >= 6 else "warn"
                checks.append(_check("cleanvoice balance", status, f"{total} minutes left"))
        except Exception as exc:
            checks.append(_check("cleanvoice balance", "warn", f"could not check: {type(exc).__name__}"))
    else:
        checks.append(_check("cleanvoice balance", "warn", "no key configured (voice polish disabled)"))

    summary = {
        "pass": sum(1 for c in checks if c["status"] == "pass"),
        "warn": sum(1 for c in checks if c["status"] == "warn"),
        "fail": sum(1 for c in checks if c["status"] == "fail"),
    }
    return {"checks": checks, "summary": summary}


def to_markdown(report: dict) -> str:
    lines = ["# System Checklist", ""]
    s = report["summary"]
    lines.append(f"**Result: {s['pass']} pass, {s['warn']} warn, {s['fail']} fail**")
    lines.append("")
    lines.append("| Check | Status | Detail |")
    lines.append("|---|---|---|")
    for c in report["checks"]:
        lines.append(f"| {c['name']} | {c['status'].upper()} | {c['detail']} |")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Automation system checklist verifier")
    p.add_argument("--keeper", default="links-keeper.json")
    p.add_argument("--state", default="state/processed.json")
    p.add_argument("--queue", default="queue.txt")
    p.add_argument("--out", default="")
    args = p.parse_args(argv)
    report = run_checks(keeper_path=args.keeper, state_path=args.state, queue_path=args.queue)
    md = to_markdown(report)
    print(md)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(md, encoding="utf-8")
        print(f"written: {args.out}")
    return 1 if report["summary"]["fail"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
