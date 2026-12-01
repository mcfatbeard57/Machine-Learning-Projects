"""Five animals, five personalities, one job: keep you honest about your streaks.

Lines come from hand-written templates by default. If ``ANTHROPIC_API_KEY`` is set, Claude rewrites
each animal's top line in character from a compact facts summary (generated in the background,
cached for a few hours, templates whenever anything fails). That summary - streak counts, averages,
goal progress - is the only data sent to the Claude API.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from datetime import datetime
from typing import Any

from .db import Store
from .settings import Settings
from .streaks import Streak, nag_due

log = logging.getLogger(__name__)

COMPANIONS: dict[str, dict[str, Any]] = {
    "fox": {
        "name": "Ember",
        "species": "red fox",
        "domain": "steps",
        "model": "fox",
        "voice": {"pitch": 1.35, "rate": 1.12},
        "personality": "Cheeky, competitive trail-runner. Short punchy sentences, playful trash talk, loud celebrations.",
    },
    "flamingo": {
        "name": "Rosa",
        "species": "flamingo",
        "domain": "sleep",
        "model": "flamingo",
        "voice": {"pitch": 1.15, "rate": 0.88},
        "personality": "Serene, graceful and a touch theatrical about beauty sleep. Soft elegant phrasing, balance metaphors, calls you 'darling'.",
    },
    "parrot": {
        "name": "Pico",
        "species": "parrot",
        "domain": "duolingo",
        "model": "parrot",
        "voice": {"pitch": 1.6, "rate": 1.2},
        "personality": "Chatty polyglot. Sprinkles words from Spanish, French, German, Japanese. Repeats key phrases twice for emphasis.",
    },
    "stork": {
        "name": "Professor Quill",
        "species": "white stork",
        "domain": "reading",
        "model": "stork",
        "voice": {"pitch": 0.85, "rate": 0.92},
        "personality": "Dry-witted scholar and librarian. Measured, bookish vocabulary, understatement, the occasional footnote joke.",
    },
    "horse": {
        "name": "Atlas",
        "species": "horse",
        "domain": "vision",
        "model": "horse",
        "voice": {"pitch": 0.7, "rate": 0.9},
        "personality": "Stoic endurance coach. Thinks in weeks, not days. Calm, steady, plain-spoken encouragement for the long haul.",
    },
}

T = {
    "fox": {
        "at_risk": [
            "Oi, {addr}! {remaining} steps to go and the day's running out. Race you to the door?",
            "Streak's at {streak} days and today isn't banked. {remaining} steps. I'll wait. Impatiently.",
            "{remaining} steps between you and day {next_day}. That's one decent walk. Go, go, go!",
        ],
        "early": [
            "You're on {value} steps. Target's {target}. Plenty of daylight - let's not waste it.",
            "Warm-up phase: {value} steps. I've seen snails with more ambition. Kidding. Mostly.",
        ],
        "done": [
            "Day {streak} banked! {value} steps. I'm almost impressed.",
            "Target smashed: {value} steps. Streak's {streak}. Try keeping up with THAT tomorrow.",
            "{value} steps. {streak} days straight. You're becoming part fox.",
        ],
        "start": ["Fresh streak, fresh legs. {target} steps today makes it day one. Ready? Go!"],
        "milestone": ["{streak}-day step streak! Somebody get this human a medal. Or a snack."],
        "broke": ["Streak snapped yesterday. Happens to the best foxes. Day one starts with one step - now."],
        "no_data": ["Hook up your Fitbit Air through Google Health and I'll count every step myself."],
        "idle": ["I'm stretching. You should be stretching. Why aren't we stretching?"],
    },
    "flamingo": {
        "bedtime": [
            "Darling, aim for bed by {bedtime}. Beauty sleep waits for no one.",
            "One leg tucked, lights dimmed. Bed by {bedtime} keeps our {streak}-night streak graceful.",
        ],
        "done": [
            "{value_h} of sleep last night - exquisite. That's {streak} nights in a row.",
            "Rested and radiant: {value_h} last night, {streak} nights on target.",
        ],
        "short": [
            "Only {value_h} last night, darling. Tonight we float into bed by {bedtime}.",
            "{value_h}? Hm. Even flamingos need more than that. Early night, yes?",
        ],
        "milestone": ["{streak} restful nights in a row. I may weep, elegantly."],
        "broke": ["We wobbled - the streak fell. Balance is a practice. Tonight we begin again."],
        "not_synced": ["Last night hasn't synced yet. I'll judge your sleep once your band talks to me."],
        "no_data": ["Connect Google Health and I'll watch over your nights, darling."],
        "idle": ["Stillness is a skill. Breathe in for four, out for six."],
    },
    "parrot": {
        "at_risk": [
            "Lesson pending! Lesson pending! {streak} days on the line, {addr}!",
            "Streak {streak}, streak {streak}! Five minutes keeps it alive - allez, allez!",
            "Bonjour, bonjour! Today's lesson isn't done. Vamos - the streak, the streak!",
        ],
        "early": ["Guten Morgen! One lesson today keeps the {streak}-day streak flying. Flying!"],
        "done": [
            "Brava, brava! Day {streak} done. Your accent is improving. Probably.",
            "Streak extended to {streak}! Increíble, increíble!",
        ],
        "start": ["New streak, new streak! One lesson today makes it day one. Uno, uno!"],
        "milestone": ["{streak} days! {streak} days! Arigatou, arigatou - I'm so proud I'm molting."],
        "broke": ["Oh no, oh no - the streak flew away. New streak starts today. Today, today!"],
        "no_data": ["Tell me your Duolingo username - or let your phone whisper your streak to me. Whisper, whisper!"],
        "idle": ["Word of the day: 'tenacidad'. Tenacity! Tenacity!"],
    },
    "stork": {
        "at_risk": [
            "A gentle reminder: {remaining} more minutes of reading preserves a {streak}-day streak. The footnotes can wait; the streak cannot.",
            "Day {next_day} of reading awaits. {remaining} minutes. I have marked your page.",
        ],
        "early": ["Your book is exactly where you left it. {remaining} minutes would do nicely."],
        "done": [
            "{value} minutes today. The {streak}-day streak stands - as do I, on one leg.",
            "Reading logged: {value} minutes. Streak at {streak}. Splendid, if I may say so.",
        ],
        "start": ["Every library begins with one page. {target} minutes tonight makes day one."],
        "milestone": ["{streak} consecutive days of reading. Duly noted, with some ceremony."],
        "broke": ["The chain broke yesterday. Chapter one of a new streak begins tonight."],
        "no_data": ["No Kindle history yet. Request your data from Amazon and drop the zip in - I'll shelve every page."],
        "idle": ["A book a month is twelve new minds a year. Not a bad library."],
    },
    "horse": {
        "behind": [
            "“{goal}” is behind pace: {pct}% done, {weeks_left} weeks left. Steady, not frantic - lengthen the stride today.",
            "{weeks_left} weeks left on “{goal}” and we're at {pct}%. Long road. We adjust and keep moving.",
        ],
        "on_track": [
            "“{goal}” is on pace: {pct}% done, {weeks_left} weeks to go. Keep the rhythm.",
            "Week {week_now} of {weeks}. “{goal}” is tracking well. Nothing fancy - just repeat.",
        ],
        "harvest": ["“{goal}” - done. That's what {weeks} weeks of showing up looks like."],
        "forecast": [
            "Six weeks out, at this pace: about {steps6} steps a day and {sleep6} of sleep. Eight weeks: ~{pages8} more pages read.",
        ],
        "no_goals": ["No goals on the board. Give me something six or eight weeks out and I'll carry it the distance."],
        "idle": ["Six weeks is forty-two days. Each one only asks for today's step."],
    },
}


def _addr(settings: Settings) -> str:
    name = str(settings.config.get("avatar", {}).get("name") or "").strip()
    return name if name and name.lower() != "you" else "friend"


def _pick(animal: str, topic: str, salt: str, now: datetime) -> str:
    options = T[animal].get(topic) or T[animal]["idle"]
    bucket = f"{animal}|{topic}|{salt}|{now.date()}|{now.hour // 3}"
    idx = int(hashlib.sha1(bucket.encode()).hexdigest(), 16) % len(options)
    return options[idx]


def _fmt_h(hours: float | None) -> str:
    if hours is None:
        return "-"
    m = int(round(hours * 60))
    return f"{m // 60}h{m % 60:02d}"


def _line(animal: str, topic: str, mood: str, priority: int, now: datetime, fields: dict[str, Any], salt: str = "") -> dict[str, Any]:
    text = _pick(animal, topic, salt, now)
    try:
        text = text.format(**fields)
    except (KeyError, IndexError, ValueError):
        text = T[animal]["idle"][0]
    return {"topic": topic, "text": text, "mood": mood, "priority": priority}


def _streak_lines(animal: str, s: Streak | None, settings: Settings, now: datetime, nag_key: str, unit_fmt) -> list[dict[str, Any]]:
    addr = _addr(settings)
    if s is None or s.source is None:
        return [_line(animal, "no_data", "calm", 40, now, {"addr": addr})]
    remaining = max(0.0, s.target - (s.today_value or 0))
    fields = {
        "addr": addr,
        "streak": s.current,
        "best": s.best,
        "target": unit_fmt(s.target),
        "value": unit_fmt(s.today_value or 0),
        "remaining": unit_fmt(remaining),
        "next_day": s.current + 1,
    }
    lines = []
    if s.milestone:
        lines.append(_line(animal, "milestone", "proud", 95, now, fields))
    if s.done_today:
        lines.append(_line(animal, "done", "happy", 60, now, fields))
    elif s.current == 0:
        lines.append(_line(animal, "start", "calm", 55, now, fields))
    elif nag_due(settings, nag_key, now):
        lines.append(_line(animal, "at_risk", "urgent", 90, now, fields))
    else:
        lines.append(_line(animal, "early", "calm", 55, now, fields))
    if s.broke_yesterday:
        lines.append(_line(animal, "broke", "calm", 70, now, fields))
    return lines


def _insight_lines(animal: str, cards: list[dict[str, Any]], limit: int = 3) -> list[dict[str, Any]]:
    out = []
    for card in [c for c in cards if c["companion"] == animal][:limit]:
        out.append({"topic": f"insight:{card['id']}", "text": card["text"], "mood": "calm" if card["tone"] != "warn" else "concerned", "priority": 50 if card["tone"] == "warn" else 35})
    return out


def template_lines(settings: Settings, streaks: dict[str, Streak], insights: dict[str, Any], vision: dict[str, Any], now: datetime) -> dict[str, list[dict[str, Any]]]:
    cards = insights.get("cards", [])
    out: dict[str, list[dict[str, Any]]] = {}

    def num(v: float) -> str:
        return f"{v:,.0f}"

    out["fox"] = _streak_lines("fox", streaks.get("steps"), settings, now, "steps", num) + _insight_lines("fox", cards)

    # flamingo: sleep is judged per night, so its topics differ
    s = streaks.get("sleep")
    sleep_summary = insights.get("sleep", {})
    bedtime = sleep_summary.get("bedtime_hint") or "23:00"
    fl: list[dict[str, Any]] = []
    if s is None or s.source is None:
        fl.append(_line("flamingo", "no_data", "calm", 40, now, {}))
    else:
        fields = {"streak": s.current, "value_h": _fmt_h(s.today_value), "bedtime": bedtime}
        if s.milestone:
            fl.append(_line("flamingo", "milestone", "proud", 95, now, fields))
        if s.today_value is None:
            fl.append(_line("flamingo", "not_synced", "sleepy", 45, now, fields))
        elif s.done_today:
            fl.append(_line("flamingo", "done", "happy", 60, now, fields))
        else:
            fl.append(_line("flamingo", "short", "concerned", 75, now, fields))
        if now.hour >= 21 or now.hour < 2:
            fl.append(_line("flamingo", "bedtime", "sleepy", 85, now, fields))
        if s.broke_yesterday:
            fl.append(_line("flamingo", "broke", "calm", 65, now, fields))
    out["flamingo"] = fl + _insight_lines("flamingo", cards)

    out["parrot"] = _streak_lines("parrot", streaks.get("duolingo"), settings, now, "duolingo", lambda v: f"{v:.0f}") + _insight_lines("parrot", cards)
    out["stork"] = _streak_lines("stork", streaks.get("reading"), settings, now, "reading", lambda v: f"{v:.0f}") + _insight_lines("stork", cards)

    horse: list[dict[str, Any]] = []
    active = [g for g in vision.get("goals", []) if g["status"] == "active"]
    if not active:
        horse.append(_line("horse", "no_goals", "calm", 40, now, {}))
    for g in active:
        fields = {
            "goal": g["title"],
            "pct": round(100 * g["progress"]),
            "weeks_left": round(g["days_left"] / 7, 1),
            "weeks": g["weeks_total"],
            "week_now": min(g["weeks_total"], int(g["weeks_elapsed"]) + 1),
        }
        if g["phase"] == "harvest":
            horse.append(_line("horse", "harvest", "proud", 92, now, fields, salt=g["id"]))
        elif g["on_track"]:
            horse.append(_line("horse", "on_track", "calm", 45, now, fields, salt=g["id"]))
        else:
            horse.append(_line("horse", "behind", "concerned", 80, now, fields, salt=g["id"]))
    fc = insights.get("forecast", {})
    if fc.get("6w") and fc["6w"].get("steps_avg"):
        horse.append(
            _line(
                "horse",
                "forecast",
                "calm",
                38,
                now,
                {
                    "steps6": f"{fc['6w']['steps_avg']:,}",
                    "sleep6": _fmt_h(fc["6w"].get("sleep_avg_hours")),
                    "pages8": f"{fc.get('8w', {}).get('pages_read', 0):,}",
                },
            )
        )
    out["horse"] = horse

    for animal in out:
        out[animal].sort(key=lambda l: -l["priority"])
        if not out[animal]:
            out[animal] = [_line(animal, "idle", "calm", 10, now, {"addr": _addr(settings)})]
    return out


# ---------------------------------------------------------------------------------------------- Claude
_llm_lock = threading.Lock()
_llm_running = False

LLM_SYSTEM = (
    "You write one short spoken line for each of five animal companions that live on the user's screen and "
    "keep them honest about habit streaks. Each animal has a fixed personality and domain. Stay strictly in "
    "character, ground every line in the facts given (numbers must match), and keep each line under 26 words. "
    "Never give medical advice or diagnoses; you may suggest gentle habits. If a streak is at risk, nudge with "
    "warmth and urgency; if done, celebrate; otherwise share one insight from the facts."
)

LLM_SCHEMA = {
    "type": "object",
    "properties": {
        animal: {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "mood": {"type": "string", "enum": ["happy", "urgent", "calm", "proud", "concerned", "sleepy"]},
            },
            "required": ["text", "mood"],
            "additionalProperties": False,
        }
        for animal in COMPANIONS
    },
    "required": list(COMPANIONS),
    "additionalProperties": False,
}


def _facts(settings: Settings, streaks: dict[str, Streak], insights: dict[str, Any], vision: dict[str, Any], now: datetime) -> dict[str, Any]:
    return {
        "local_time": now.strftime("%A %H:%M"),
        "user_name": _addr(settings),
        "streaks": {
            k: {
                "current": s.current,
                "best": s.best,
                "done_today": s.done_today,
                "at_risk": s.at_risk,
                "today_value": round(s.today_value, 1) if s.today_value is not None else None,
                "target": s.target,
                "unit": s.unit,
                "connected": s.source is not None,
            }
            for k, s in streaks.items()
        },
        "insights": [{"animal": c["companion"], "text": c["text"]} for c in insights.get("cards", [])[:12]],
        "goals": [
            {"title": g["title"], "progress_pct": round(100 * g["progress"]), "days_left": g["days_left"], "on_track": g["on_track"]}
            for g in vision.get("goals", [])
            if g["status"] == "active"
        ],
        "bedtime_hint": insights.get("sleep", {}).get("bedtime_hint"),
    }


def _generate_llm(settings: Settings, store: Store, facts: dict[str, Any], key: str) -> None:
    global _llm_running
    try:
        import anthropic

        client = anthropic.Anthropic()
        personas = "\n".join(
            f"- {k} ({c['name']}, {c['species']}; domain: {c['domain']}): {c['personality']}" for k, c in COMPANIONS.items()
        )
        response = client.beta.messages.create(
            model=settings.anthropic_model,
            max_tokens=4000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": LLM_SCHEMA}},
            system=f"{LLM_SYSTEM}\n\nThe animals:\n{personas}",
            messages=[{"role": "user", "content": "Facts:\n" + json.dumps(facts, sort_keys=True)}],
        )
        if response.stop_reason == "refusal":
            log.info("Claude declined the companion prompt; keeping template lines")
            return
        text = next((b.text for b in response.content if b.type == "text"), None)
        if not text:
            return
        lines = json.loads(text)
        store.kv_set("companions.llm", {"key": key, "lines": lines, "at": datetime.now().astimezone().isoformat()})
    except Exception as exc:  # network, auth, rate limit, schema: templates keep working
        log.warning("Claude companion lines failed: %s", exc)
    finally:
        with _llm_lock:
            _llm_running = False


def _maybe_llm(settings: Settings, store: Store, facts: dict[str, Any], now: datetime, background: bool = True) -> dict[str, Any] | None:
    global _llm_running
    signature = {
        "bucket": f"{now.date()}-{now.hour // 3}",
        "streaks": {k: [v["current"], v["done_today"], v["at_risk"]] for k, v in facts["streaks"].items()},
        "goals": [[g["title"], g["progress_pct"] // 10] for g in facts["goals"]],
    }
    key = hashlib.sha1(json.dumps(signature, sort_keys=True).encode()).hexdigest()
    cached = store.kv_get("companions.llm")
    if cached and cached.get("key") == key:
        return cached["lines"]
    with _llm_lock:
        if _llm_running:
            return None
        _llm_running = True
    if background:
        threading.Thread(target=_generate_llm, args=(settings, store, facts, key), daemon=True).start()
        return None
    _generate_llm(settings, store, facts, key)
    cached = store.kv_get("companions.llm")
    return cached["lines"] if cached and cached.get("key") == key else None


def companion_messages(
    settings: Settings,
    store: Store,
    streaks: dict[str, Streak],
    insights: dict[str, Any],
    vision: dict[str, Any],
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    now = now or settings.now()
    lines = template_lines(settings, streaks, insights, vision, now)
    llm_lines = None
    if settings.llm_enabled:
        llm_lines = _maybe_llm(settings, store, _facts(settings, streaks, insights, vision, now), now)
    out = []
    for animal, meta in COMPANIONS.items():
        candidates = lines.get(animal, [])
        primary = dict(candidates[0])
        if llm_lines and llm_lines.get(animal, {}).get("text"):
            primary = {**primary, "text": llm_lines[animal]["text"], "mood": llm_lines[animal].get("mood", primary["mood"]), "by": "claude"}
        streak_key = {"steps": "steps", "sleep": "sleep", "duolingo": "duolingo", "reading": "reading"}.get(meta["domain"])
        s = streaks.get(streak_key) if streak_key else None
        out.append(
            {
                "animal": animal,
                "name": meta["name"],
                "species": meta["species"],
                "domain": meta["domain"],
                "model": meta["model"],
                "voice": meta["voice"],
                "message": primary,
                "lines": candidates[:6],
                "streak": s.current if s else None,
                "at_risk": bool(s.at_risk) if s else False,
            }
        )
    out.sort(key=lambda c: -c["message"]["priority"])
    return out
