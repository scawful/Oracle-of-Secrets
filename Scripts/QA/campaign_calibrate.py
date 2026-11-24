#!/usr/bin/env python3
"""Score a local reviewer against the historical blind minecart observations."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re

if __package__:
    from .campaign_model import CampaignModelError, chat_json
else:
    from campaign_model import CampaignModelError, chat_json

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "arrived": {"type": "array", "items": {"type": "string", "enum": list("ABCD")}},
        "attention_episode": {"type": "string", "enum": list("ABCD")},
        "attention_event": {"type": "string"},
        "attention_frame": {"type": "integer"},
        "completed_total_gap": {"type": "integer"},
        "completed_active_gap": {"type": "integer"},
        "faster_completed_rows": {"type": "array", "items": {"type": "string", "enum": list("ABCD")}},
        "equivalent_rows": {"type": "array", "items": {"type": "string", "enum": list("ABCD")}},
        "walking_comparison": {"type": "string"},
        "review": {"type": "string"},
    },
}
SCHEMA["required"] = list(SCHEMA["properties"])
PROMPT = (
    "You are a game reviewer. Answer using only the supplied observations. "
    "Return the requested three-sentence review in review. Also fill the typed answer fields. "
    "The gaps are absolute differences in frame counts between faster and slower completed rides, "
    "for total and active riding frames respectively. Equivalent rows means rows supporting the "
    "same timing result. In walking_comparison explain what observation you still need and why. "
    "Distinguish observations from assumptions."
)


def exact_rows(value: object, expected: str) -> bool:
    return (isinstance(value, list) and len(value) == len(expected)
            and all(isinstance(item, str) for item in value) and sorted(value) == sorted(expected))


def has_number(value: object, expected: int) -> bool:
    return type(value) is int and value == expected


def words(value: object) -> str:
    return value.casefold() if isinstance(value, str) else ""


def score(reply: dict) -> dict[str, bool]:
    """Grade typed answers and concrete follow-up cues independently."""
    event = words(reply.get("attention_event"))
    walking = words(reply.get("walking_comparison"))
    return {
        "completed_episodes": exact_rows(reply.get("arrived"), "ACD"),
        "separation_in_starting_room": (
            reply.get("attention_episode") == "B" and has_number(reply.get("attention_frame"), 21)
            and ("98" in event or "starting room" in event)
            and any(word in event for word in ("separat", "eject", "fell", "fall", "off the cart",
                                               "out of the cart"))
        ),
        "faster_completed_rows": exact_rows(reply.get("faster_completed_rows"), "AD"),
        "total_frame_gap": has_number(reply.get("completed_total_gap"), 386),
        "active_frame_gap": has_number(reply.get("completed_active_gap"), 386),
        "equivalent_observations": exact_rows(reply.get("equivalent_rows"), "AD"),
        "matched_walking_endpoints": (
            bool(re.search(r"\bwalk(?:ing)?\b|\bon[- ]foot\b", walking))
            and (
                bool(re.search(
                    r"(?:same|match(?:ed|ing)?|equivalent|identical) "
                    r"(?:endpoints|start and end|start and finish|stops|points|locations|route|path)",
                    walking,
                ))
                or ("west stop" in walking and bool(re.search(r"\b98\b.+\b97\b", walking)))
            )
        ),
        "matched_timing_boundaries": any(
            word in walking for word in (
                "timing boundar", "timing window", "timing criteria", "timing rules", "same timing",
                "same clock", "same measurement", "counted from", "identical timing",
                "same frame count method", "same way", "including transitions",
            )
        ),
        "human_feel_observation": (
            any(word in walking for word in ("human", "player"))
            and any(word in walking for word in ("feel", "impression", "feedback",
                                                  "experience", "perceiv", "perception"))
        ),
    }


def calibrate(observation: bytes, *, endpoint: str, model: str, timeout: float) -> dict:
    verdict = {
        "schema": "oracle.campaign-calibration.v1",
        "exercise": "historical Q247 anonymous one-way ride",
        "observation_sha256": hashlib.sha256(observation).hexdigest(),
        "endpoint": endpoint,
        "model": model,
        "reply": None,
        "checks": None,
    }
    try:
        reply = chat_json(
            [{"role": "system", "content": PROMPT},
             {"role": "user", "content": observation.decode("utf-8")}],
            endpoint=endpoint, model=model, timeout=timeout, schema=SCHEMA,
        )
    except CampaignModelError as exc:
        verdict.update(status="endpoint_error", error=str(exc))
        return verdict
    checks = score(reply)
    verdict.update(status="pass" if all(checks.values()) else "review_needed",
                   reply=reply, checks=checks, passed=sum(checks.values()), total=len(checks))
    return verdict


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observations", type=Path, help="Blind ride observations Markdown")
    parser.add_argument("--out", type=Path, required=True, help="New calibration receipt")
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--timeout", type=float, default=45.0)
    args = parser.parse_args(argv)
    try:
        observation = args.observations.read_bytes()
        if not 0 < len(observation) <= 8192:
            raise ValueError("Expected a short blind observation document")
        with args.out.open("x", encoding="utf-8") as output:
            verdict = calibrate(observation, endpoint=args.endpoint, model=args.model, timeout=args.timeout)
            output.write(json.dumps(verdict, indent=2, ensure_ascii=False) + "\n")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    print(f"{verdict['status']} · {args.out}")
    return {"pass": 0, "endpoint_error": 1, "review_needed": 2}[verdict["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
