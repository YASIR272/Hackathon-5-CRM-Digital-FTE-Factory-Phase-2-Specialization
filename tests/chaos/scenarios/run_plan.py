"""
T086 — 24-Hour Chaos Gate scenario runner.

Validates and executes the planned-chaos schedule in `24h_plan.yaml`. The runner
is the piece the T086 acceptance clause refers to:

    "scenario runner validates schedule file; events fire exactly on time
     during a 15-min dry run"

It does three things:

1. **Validate** the schedule file (structure, durations, event shapes, that no
   event is scheduled past the run horizon, that every named injector exists on
   disk). `--validate` exits 0/non-zero without touching the cluster.

2. **Dry run** on a scaled clock (`--dry-run --speedup N`): replays the entire
   24h schedule in 24h/N wall-clock and prints each event as it "fires", so an
   operator can confirm ordering and timing in ~15 minutes (speedup 96 → 15m).
   Nothing is executed; injector commands are printed, not run.

3. **Live run** (`--enable`): fires each injector's documented command at its
   scheduled offset via subprocess. This is operator-gated (T088) and refuses
   to run without `--enable`.

Design choices (match house style):
    - stdlib + PyYAML only (PyYAML already used by the contract tests).
    - The runner NEVER invents injector flags. It executes the exact `command:`
      string recorded in the schedule for each event. That keeps the schedule
      file the single source of truth and the runner a dumb, auditable executor.
    - Durations are Go-style ("0h", "30m", "12h", "90s", "1h30m"); parsed by a
      small local parser so the schedule stays human-readable.

Usage:
    # Validate only (CI-safe, no cluster)
    python tests/chaos/scenarios/run_plan.py --validate

    # 15-minute scaled dry run (24h compressed 96x), prints firing order
    python tests/chaos/scenarios/run_plan.py --dry-run --speedup 96

    # Live 24h execution (operator only)
    python tests/chaos/scenarios/run_plan.py --enable --namespace staging-24h

Exit codes:
    0  success (validate ok / dry-run completed / live run completed)
    1  validation failed (bad schedule, missing injector, event past horizon)
    2  refused to run live without --enable
    3  argparse / usage error
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

try:
    import yaml
except ImportError:  # pragma: no cover - operator environment always has it
    print("ERROR: PyYAML is required (pip install pyyaml).", file=sys.stderr)
    sys.exit(3)

# Windows consoles default to cp1252, which can't encode the status glyphs used
# below. Force UTF-8 on the streams when the interpreter supports it (3.7+),
# so the runner behaves identically on Linux CI and a Windows operator laptop.
for _stream in (sys.stdout, sys.stderr):
    _reconfig = getattr(_stream, "reconfigure", None)
    if _reconfig is not None:
        try:
            _reconfig(encoding="utf-8")
        except Exception:  # pragma: no cover - best-effort
            pass


REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PLAN = Path(__file__).resolve().parent / "24h_plan.yaml"

# Go-style duration tokens: 1h30m, 90s, 12h, 0h, 5m
_DURATION_RE = re.compile(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?$")


def parse_duration(text: str) -> int:
    """Parse a Go-style duration string into whole seconds.

    Accepts combinations of h/m/s, e.g. "0h", "30m", "12h", "1h30m", "90s".
    Raises ValueError on anything that doesn't fully match.
    """
    if text is None:
        raise ValueError("duration is required (got None)")
    raw = str(text).strip()
    if not raw:
        raise ValueError("duration is empty")
    m = _DURATION_RE.fullmatch(raw)
    if not m or not any(m.groups()):
        raise ValueError(f"invalid duration: {text!r} (use forms like '12h', '30m', '90s')")
    hours, minutes, seconds = (int(g) if g else 0 for g in m.groups())
    return hours * 3600 + minutes * 60 + seconds


def fmt_offset(seconds: int) -> str:
    """Render seconds as T+<H>h<M>m for log lines."""
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    if s and not m and not h:
        return f"T+{s}s"
    if h and m:
        return f"T+{h}h{m:02d}m"
    if h:
        return f"T+{h}h"
    return f"T+{m}m"


@dataclass
class ScheduledEvent:
    """A single firing of one injector at a concrete offset from T+0."""

    event_id: str
    offset_s: int
    injector: str
    command: str
    description: str
    kind: str  # "oneshot" | "continuous-start"


@dataclass
class Plan:
    name: str
    duration_s: int
    events: List[ScheduledEvent] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def load_plan(path: Path) -> Plan:
    """Parse and validate the schedule file into a Plan.

    Validation collected (not fail-fast) so the operator sees every problem at
    once. Returns a Plan whose `.errors` is non-empty on any validation failure.
    """
    errors: List[str] = []

    if not path.exists():
        return Plan(name="", duration_s=0, errors=[f"schedule file not found: {path}"])

    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:  # malformed YAML
        return Plan(name="", duration_s=0, errors=[f"YAML parse error: {exc}"])

    if not isinstance(doc, dict):
        return Plan(name="", duration_s=0, errors=["top-level YAML must be a mapping"])

    name = str(doc.get("name", "unnamed"))

    try:
        horizon = parse_duration(doc.get("duration", ""))
    except ValueError as exc:
        errors.append(f"plan.duration: {exc}")
        horizon = 0

    raw_events = doc.get("events")
    if not isinstance(raw_events, list) or not raw_events:
        errors.append("plan.events must be a non-empty list")
        raw_events = []

    scheduled: List[ScheduledEvent] = []
    seen_ids: set[str] = set()

    for idx, ev in enumerate(raw_events):
        where = f"events[{idx}]"
        if not isinstance(ev, dict):
            errors.append(f"{where}: must be a mapping")
            continue

        ev_id = str(ev.get("id", "")).strip()
        if not ev_id:
            errors.append(f"{where}: missing 'id'")
            ev_id = f"<event-{idx}>"
        elif ev_id in seen_ids:
            errors.append(f"{where}: duplicate id {ev_id!r}")
        seen_ids.add(ev_id)

        kind = str(ev.get("type", "")).strip()
        if kind not in ("oneshot", "continuous"):
            errors.append(f"{ev_id}: type must be 'oneshot' or 'continuous' (got {kind!r})")

        injector = str(ev.get("injector", "")).strip()
        if not injector:
            errors.append(f"{ev_id}: missing 'injector'")
        elif not (REPO_ROOT / injector).exists():
            errors.append(f"{ev_id}: injector not found on disk: {injector}")

        command = str(ev.get("command", "")).strip()
        if not command:
            errors.append(f"{ev_id}: missing 'command'")

        description = str(ev.get("description", "")).strip()

        # Resolve the firing offset(s).
        if kind == "oneshot":
            try:
                off = parse_duration(ev.get("at", ""))
                if horizon and off > horizon:
                    errors.append(f"{ev_id}: 'at' {ev.get('at')} is past plan horizon {doc.get('duration')}")
                scheduled.append(ScheduledEvent(ev_id, off, injector, command, description, "oneshot"))
            except ValueError as exc:
                errors.append(f"{ev_id}.at: {exc}")
        elif kind == "continuous":
            try:
                start = parse_duration(ev.get("start", "0h"))
                stop = parse_duration(ev.get("stop", doc.get("duration", "0h")))
                _ = parse_duration(ev.get("interval", "5m"))  # validated, not expanded here
                if stop <= start:
                    errors.append(f"{ev_id}: continuous stop ({ev.get('stop')}) must be after start ({ev.get('start')})")
                if horizon and stop > horizon:
                    errors.append(f"{ev_id}: 'stop' {ev.get('stop')} is past plan horizon {doc.get('duration')}")
                # We schedule the START of a continuous event; the injector itself
                # owns its internal --duration/--interval loop.
                scheduled.append(ScheduledEvent(ev_id, start, injector, command, description, "continuous-start"))
            except ValueError as exc:
                errors.append(f"{ev_id}: {exc}")

    scheduled.sort(key=lambda e: e.offset_s)
    return Plan(name=name, duration_s=horizon, events=scheduled, errors=errors)


def print_validation(plan: Plan) -> None:
    print("=" * 78)
    print(f"24h chaos plan: {plan.name}  (horizon {fmt_offset(plan.duration_s)})")
    print("=" * 78)
    if plan.events:
        print(f"{len(plan.events)} scheduled event(s):")
        for e in plan.events:
            print(f"  {fmt_offset(e.offset_s):>10}  {e.kind:<16}  {e.event_id}")
    if plan.errors:
        print("\nVALIDATION ERRORS:")
        for err in plan.errors:
            print(f"  ❌ {err}")
        print(f"\n❌ INVALID — {len(plan.errors)} problem(s)")
    else:
        print("\n✅ VALID — schedule is well-formed and every injector exists")


def run(plan: Plan, *, enable: bool, dry_run: bool, speedup: float, namespace: str) -> int:
    """Replay the plan on a (possibly scaled) clock.

    dry_run -> print "FIRE" lines, never execute.
    enable  -> actually subprocess each command at its scaled offset.
    """
    if not plan.ok:
        print_validation(plan)
        return 1

    if not dry_run and not enable:
        print("❌ Refusing to run live without --enable (use --dry-run to rehearse).", file=sys.stderr)
        return 2

    mode = "DRY RUN" if dry_run else "LIVE"
    real_horizon = plan.duration_s / speedup
    print("=" * 78)
    print(f"24h chaos plan: {plan.name}  [{mode}]  speedup={speedup}x  namespace={namespace}")
    print(f"Compressed horizon: {real_horizon/60:.1f} min wall-clock for {fmt_offset(plan.duration_s)} planned")
    print("=" * 78)

    t0 = time.monotonic()
    for e in plan.events:
        target_wall = e.offset_s / speedup
        # Sleep until this event's scaled offset.
        while True:
            elapsed = time.monotonic() - t0
            remaining = target_wall - elapsed
            if remaining <= 0:
                break
            time.sleep(min(remaining, 1.0))

        stamp = fmt_offset(e.offset_s)
        if dry_run:
            print(f"  {stamp:>10}  WOULD FIRE  {e.event_id}")
            print(f"             └─ {e.command}")
        else:
            cmd = e.command.replace("crm-staging", namespace)
            print(f"  {stamp:>10}  FIRING      {e.event_id}")
            print(f"             └─ {cmd}")
            try:
                subprocess.Popen(cmd, shell=True, cwd=str(REPO_ROOT))  # noqa: S602 (operator-gated)
            except Exception as exc:  # pragma: no cover - operator path
                print(f"             └─ ❌ failed to launch: {exc}", file=sys.stderr)

    print("=" * 78)
    print(f"✅ {mode} complete — {len(plan.events)} event(s) processed")
    print("=" * 78)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="T086 — 24-hour chaos gate scenario runner")
    parser.add_argument("--plan", default=str(DEFAULT_PLAN), help="path to schedule YAML (default: 24h_plan.yaml)")
    parser.add_argument("--validate", action="store_true", help="validate the schedule and exit")
    parser.add_argument("--dry-run", action="store_true", help="rehearse on a scaled clock without firing injectors")
    parser.add_argument("--enable", action="store_true", help="LIVE: actually fire injectors (operator-gated)")
    parser.add_argument("--speedup", type=float, default=96.0,
                        help="clock compression for dry-run/live (96 = 24h in 15m; default 96)")
    parser.add_argument("--namespace", default="staging-24h", help="target namespace for live run")
    args = parser.parse_args()

    if args.speedup <= 0:
        print("❌ --speedup must be > 0", file=sys.stderr)
        return 3

    plan = load_plan(Path(args.plan))

    if args.validate or (not args.dry_run and not args.enable):
        print_validation(plan)
        return 0 if plan.ok else 1

    return run(plan, enable=args.enable, dry_run=args.dry_run, speedup=args.speedup, namespace=args.namespace)


if __name__ == "__main__":
    sys.exit(main())
