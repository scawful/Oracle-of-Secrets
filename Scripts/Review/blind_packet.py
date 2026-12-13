#!/usr/bin/env python3
"""Build author-context-free blind review packets for Oracle of Secrets visual QA.

A blind packet contains ONLY:
  - opaque candidate image(s) (and optional opaque donor/baseline reference image(s)),
  - broad domain tag ("dungeon", "overworld", "sprite", or "general"),
  - a neutral, fixed visual-QA rubric and structured output schema.

It strips author identity, model/lane names, git branches/commits, design
rationale, self-critiques, review-board metadata, captions, source paths,
original filenames, and prior verdicts. It also provides an automated leak
auditor (`audit_packet_for_leaks`) that fails if any forbidden metadata or
identifying token survives into `packet.json` or `prompt.md`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Sequence

try:
    from PIL import Image
except ImportError:  # pragma: no cover - Pillow is standard in this repo env
    Image = None  # type: ignore[assignment]

PACKET_SCHEMA = "oos.blind_review_packet.v1"
VALID_DOMAINS = ("dungeon", "overworld", "sprite", "general")

# Fixed neutral visual-QA rubric covering the canonical Oracle of Secrets
# defect taxonomy. Every blind packet receives the same full rubric, and every
# cue is written as a general visual-QA check applicable to any room or screen
# without paraphrasing any individual golden case.
DEFAULT_RUBRIC_CLASSES: dict[str, dict[str, Any]] = {
    "door_readability": {
        "title": "Portal and exit readability",
        "cues": [
            "Verify exits, portals, and interactive barriers have crisp silhouettes, clear framing, and unambiguous open versus closed states.",
        ],
    },
    "bg2_wall_palette": {
        "title": "Multi-tier architectural depth hierarchy",
        "cues": [
            "Verify recessed or lower architectural tiers maintain a consistent tonal step relative to primary surfaces instead of clashing or flattening depth.",
        ],
    },
    "stray_object_placement": {
        "title": "Unanchored or stray object placement",
        "cues": [
            "Inspect walkable interiors and navigation corridors for detached or unanchored elements left awkwardly in open space.",
        ],
    },
    "water_edge_readability": {
        "title": "Fluid boundary clarity and traversal cues",
        "cues": [
            "Inspect transitions between walkable ground and water or hazards for unambiguous traversal boundaries and intact surface styling.",
        ],
    },
    "room_layout_design": {
        "title": "Spatial composition and navigation flow",
        "cues": [
            "Evaluate overall room or area composition for balanced negative space, clear focal structure, and purposeful route pacing.",
        ],
    },
    "donor_art_alignment": {
        "title": "Reference graphic alignment and proportion",
        "cues": [
            "When a visual reference is attached, verify that pixel registration, proportions, and edge joins match the reference cleanly.",
        ],
    },
    "terrain_seam_and_entrance": {
        "title": "Elevation seams and transition edges",
        "cues": [
            "Inspect elevation edges, walkways, and structural entry points for abrupt truncation, open gaps, or broken tile joins.",
        ],
    },
    "repetitive_prop_clutter": {
        "title": "Environmental prop variety and spacing",
        "cues": [
            "Inspect environmental dressing for unnatural repetition, mechanical grid spacing, or visual overcrowding.",
        ],
    },
    "tile16_construction": {
        "title": "Composite tile geometry and integrity",
        "cues": [
            "Inspect composite structures and repeated architectural surfaces for warped proportions, scrambled sub-tiles, or irregular seams.",
        ],
    },
    "style_biome_mismatch": {
        "title": "Visual style and regional cohesion",
        "cues": [
            "Verify regional motifs, architectural style, and ground materials remain cohesive across the scene without jarring foreign elements or unmotivated aesthetic shifts.",
        ],
    },
    "layer_priority_and_scale": {
        "title": "Relative scale and draw-order layering",
        "cues": [
            "Verify prop proportions against character scale and check foreground-versus-background draw priority so sprites do not clip incorrectly.",
        ],
    },
    "palette_and_detail_fidelity": {
        "title": "Surface fidelity and palette harmony",
        "cues": [
            "Inspect detailed surfaces for degraded visual clarity or abrupt clipping, and verify sprite and effect hues harmonize cleanly with the environment.",
        ],
    },
}

FORBIDDEN_METADATA_KEYS = frozenset(
    {
        "author",
        "branch",
        "commit",
        "worktree",
        "rationale",
        "why",
        "tldr",
        "changes",
        "self_critique",
        "verdict",
        "status",
        "status_reason",
        "verbatim_quote",
        "quote_kind",
        "expected_signals",
        "defect_box",
        "defect_class",
        "secondary_classes",
        "source_path",
        "playtest",
        "factory_gate",
        "proposal_ids",
        "baseline_sha256",
        "caption",
        "notes",
        "case_id",
        "board_id",
        "label",
        "baked_text",
        "whole_sheet_label",
        "match_keywords",
        "description",
    }
)

RUBRIC_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "but",
        "by",
        "for",
        "from",
        "has",
        "have",
        "he",
        "her",
        "him",
        "his",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "me",
        "my",
        "no",
        "not",
        "of",
        "on",
        "or",
        "our",
        "out",
        "so",
        "than",
        "that",
        "the",
        "their",
        "them",
        "there",
        "these",
        "they",
        "this",
        "to",
        "too",
        "up",
        "us",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "with",
        "would",
        "you",
        "your",
    }
)

FORBIDDEN_TEXT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "agent_or_author_name",
        re.compile(
            r"\b(claude|gemini|argon|carbon|hydrogen|neon|opus|sonnet|codex|scawful|coordinator)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "prior_outcome_or_pass_tag",
        re.compile(
            r"\b(rejected|approved|looks_good|needs_changes|landed|stale_decided|pass3b|pass-3b|pass2|pass-2)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "git_or_branch_ref",
        re.compile(
            r"(\bworktree\b|refs/heads/|\bcommit\s+[0-9a-f]{7,40}\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "unblinded_local_path",
        re.compile(
            r"(/Users/|\.yazeproj|review_boards|scratchpad/handoffs|golden_rejections)",
            re.IGNORECASE,
        ),
    ),
)

# Short or generic tokens that appear naturally in a neutral rubric/schema and
# should not cause false positives when extracted from filenames.
NEUTRAL_STEM_ALLOWLIST = frozenset(
    {
        "image",
        "img",
        "media",
        "panel",
        "sheet",
        "render",
        "coast",
        "shore",
        "homes",
        "door",
        "doors",
        "sand",
        "water",
        "wall",
        "walls",
        "room",
        "map",
        "tile",
        "tiles",
        "donor",
        "candidate",
        "source",
        "before",
        "after",
        "live",
        "north",
        "south",
        "east",
        "west",
        "high",
        "low",
        "png",
        "json",
    }
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def image_dimensions(path: Path) -> tuple[int | None, int | None]:
    if Image is None:
        return None, None
    try:
        with Image.open(path) as im:
            return int(im.size[0]), int(im.size[1])
    except Exception:
        return None, None


def load_rubric(rubric_path: Path | None = None, manifest_classes: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """Return a neutral rubric dictionary keyed by defect class id."""
    if rubric_path is not None:
        raw = rubric_path.read_text(encoding="utf-8")
        if rubric_path.suffix.lower() == ".json":
            data = json.loads(raw)
            if isinstance(data, dict) and "defect_classes" in data and isinstance(data["defect_classes"], dict):
                return _normalize_rubric_classes(data["defect_classes"])
            if isinstance(data, dict):
                return _normalize_rubric_classes(data)
            raise ValueError(f"Unsupported rubric JSON shape in {rubric_path}")
        return {
            "custom_rubric": {
                "title": "Custom visual QA rubric",
                "cues": [line.strip() for line in raw.splitlines() if line.strip()],
            }
        }
    if manifest_classes:
        return _normalize_rubric_classes(manifest_classes)
    return _normalize_rubric_classes(DEFAULT_RUBRIC_CLASSES)


def _normalize_rubric_classes(raw_classes: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for cls_id, info in sorted(raw_classes.items()):
        if not isinstance(info, dict):
            continue
        cues = info.get("cues") or info.get("rubric_cues") or []
        out[str(cls_id)] = {
            "title": str(info.get("title") or cls_id),
            "cues": [str(c) for c in cues],
        }
    return out


def extract_distinctive_trigrams(text: str) -> set[tuple[str, str, str]]:
    """Return normalized contiguous 3-word phrases containing at least one non-stopword."""
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    trigrams: set[tuple[str, str, str]] = set()
    for i in range(len(tokens) - 2):
        tri = (tokens[i], tokens[i + 1], tokens[i + 2])
        if any(w not in RUBRIC_STOPWORDS for w in tri):
            trigrams.add(tri)
    return trigrams


def find_rubric_case_overlaps(
    rubric_classes: dict[str, dict[str, Any]],
    cases: Sequence[dict[str, Any]],
) -> list[dict[str, str]]:
    """Detect any distinctive 3-word phrase shared between rubric cues/titles and case quotes/notes."""
    normalized = _normalize_rubric_classes(rubric_classes)
    overlaps: list[dict[str, str]] = []
    for cls_id, spec in normalized.items():
        cue_texts = [spec["title"], *spec.get("cues", [])]
        for cue in cue_texts:
            cue_tris = extract_distinctive_trigrams(cue)
            if not cue_tris:
                continue
            for case in cases:
                cid = str(case.get("id") or "<unknown>")
                for field in ("verbatim_quote", "notes"):
                    val = str(case.get(field) or "")
                    if not val:
                        continue
                    shared = sorted(cue_tris & extract_distinctive_trigrams(val))
                    for tri in shared:
                        overlaps.append(
                            {
                                "defect_class": cls_id,
                                "case_id": cid,
                                "field": field,
                                "phrase": " ".join(tri),
                                "cue": cue,
                            }
                        )
    return overlaps


def compute_opaque_packet_id(media_hashes: Sequence[str], domain: str) -> str:
    h = hashlib.sha256()
    h.update(domain.encode("utf-8"))
    for digest in media_hashes:
        h.update(b":")
        h.update(digest.encode("utf-8"))
    return f"pkt_{h.hexdigest()[:12]}"


def render_blind_prompt(packet: dict[str, Any]) -> str:
    """Render a strictly author-free prompt from a blind packet dictionary."""
    lines: list[str] = [
        "# Blind Visual QA Review",
        "",
        f"Packet ID: `{packet['packet_id']}`",
        f"Domain: `{packet['domain']}`",
        "",
        "You are an independent visual QA reviewer for an ALTTP-style SNES game.",
        "Inspect ONLY the attached image(s) below. Do not assume the candidate is",
        "flawed or clean — judge strictly from what is visible in the pixels.",
        "",
        "## Attached Media",
    ]
    for item in packet["media"]:
        role = item["role"]
        slot = item["slot"]
        rel = item["file"]
        dims = ""
        if item.get("width") and item.get("height"):
            dims = f" ({item['width']}x{item['height']})"
        desc = "Candidate render to evaluate" if role == "candidate" else "Donor / baseline visual reference"
        lines.append(f"- `{slot}` ({role}): `{rel}`{dims} — {desc}")

    lines.extend(
        [
            "",
            "## Visual QA Rubric",
            "The default verdict is `pass`. Most candidates that reach review are",
            "acceptable; a wrong reject costs as much as a missed defect. Check the",
            "candidate against the defect categories below and reject only when you can",
            "point at the exact place where something is broken.",
            "",
        ]
    )
    for cls_id, spec in packet["rubric"]["classes"].items():
        lines.append(f"- `{cls_id}` — {spec['title']}")
        for cue in spec.get("cues", []):
            lines.append(f"  - {cue}")

    lines.extend(
        [
            "",
            "## Required Output (JSON only)",
            "Respond with a single JSON object matching this exact schema:",
            "```json",
            json.dumps(
                {
                    "packet_id": packet["packet_id"],
                    "verdict": "pass | reject",
                    "defect_classes": ["<class_id_from_rubric_if_reject>"],
                    "findings": [
                        {
                            "class": "<class_id_from_rubric>",
                            "box": ["x0", "y0", "x1", "y1"],
                            "evidence": "<what is wrong at that spot, in terms of visible pixels/tiles>",
                            "severity": "blocking | minor",
                        }
                    ],
                    "confidence": "low | medium | high",
                },
                indent=2,
            ),
            "```",
            "Rules:",
            "- `box` is integer pixel coordinates `[x0, y0, x1, y1]` in the candidate image",
            "  (origin top-left, using the candidate dimensions listed above). Draw it tightly",
            "  around the defect, not around the whole image.",
            "- Use `verdict: \"reject\"` only if at least one finding is `blocking`: a specific,",
            "  visibly broken thing at a specific place that a player or the designer would",
            "  call an error (corrupt or mismatched tiles, a broken seam, an object where it",
            "  cannot belong, an unreadable door or route).",
            "- A reject without a boxed `blocking` finding is scored as `pass`.",
            "- General unease, taste, density, composition, or \"could be more polished\" is",
            "  not a defect. If you cannot box it and name what is wrong there, return `pass`.",
            "- Do not reject for anything you cannot actually resolve at the given resolution,",
            "  or for intended design you merely would have done differently.",
            "- Small imperfections that would not block approval go in `findings` with",
            "  `severity: \"minor\"` and do not change a `pass` verdict.",
            "- For `verdict: \"pass\"`, `defect_classes` is empty.",
            "- Every `class` and every item in `defect_classes` must be a rubric class ID above.",
        ]
    )
    return "\n".join(lines) + "\n"


def _walk_keys(obj: Any, prefix: str = "") -> list[str]:
    found: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            path = f"{prefix}.{k}" if prefix else str(k)
            if str(k).lower() in FORBIDDEN_METADATA_KEYS:
                found.append(f"forbidden_key:{path}")
            found.extend(_walk_keys(v, path))
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            found.extend(_walk_keys(item, f"{prefix}[{i}]"))
    return found


def audit_packet_for_leaks(
    packet: dict[str, Any],
    prompt: str,
    forbidden_tokens: Sequence[str] = (),
) -> list[str]:
    """Return a list of leak findings (empty list means zero leaks detected)."""
    leaks: list[str] = []
    leaks.extend(_walk_keys(packet))

    # Media filenames must be strictly opaque media/candidate_NN.ext or media/donor_NN.ext
    opaque_re = re.compile(r"^media/(candidate|donor)_\d{2}\.[a-z0-9]+$")
    for idx, item in enumerate(packet.get("media", [])):
        rel = str(item.get("file") or "")
        if not opaque_re.match(rel):
            leaks.append(f"non_opaque_media_file:media[{idx}]={rel!r}")

    serialized = json.dumps(packet, sort_keys=True)
    haystack = serialized + "\n" + prompt

    for name, pattern in FORBIDDEN_TEXT_PATTERNS:
        for m in pattern.finditer(haystack):
            leaks.append(f"forbidden_pattern:{name}:{m.group(0)!r}")

    for token in forbidden_tokens:
        tok = token.strip()
        if len(tok) < 4:
            continue
        if tok.lower() in NEUTRAL_STEM_ALLOWLIST:
            continue
        if re.search(re.escape(tok), haystack, re.IGNORECASE):
            leaks.append(f"forbidden_token:{tok!r}")

    return leaks


def build_blind_packet(
    candidate_images: Sequence[Path],
    donor_images: Sequence[Path] = (),
    *,
    domain: str = "general",
    rubric: dict[str, dict[str, Any]] | None = None,
    out_dir: Path | None = None,
    hardlink: bool = False,
    packet_id: str | None = None,
    forbidden_tokens: Sequence[str] = (),
    private_metadata: dict[str, Any] | None = None,
    write_private_link: bool = False,
) -> tuple[dict[str, Any], str, dict[str, Any]]:
    """Build (and optionally materialize) a strictly blind review packet.

    Returns `(packet_dict, prompt_text, private_link_dict)`.
    Raises `ValueError` if leak auditing detects any identifying leak.
    """
    if domain not in VALID_DOMAINS:
        raise ValueError(f"Invalid domain {domain!r}; expected one of {VALID_DOMAINS}")
    if not candidate_images:
        raise ValueError("At least one candidate image is required")

    rubric_classes = rubric if rubric is not None else load_rubric()
    media_entries: list[dict[str, Any]] = []
    private_media: list[dict[str, Any]] = []
    hashes: list[str] = []
    auto_forbidden: list[str] = list(forbidden_tokens)

    def _add_media(paths: Sequence[Path], role: str) -> None:
        for i, src in enumerate(paths, start=1):
            src_path = Path(src)
            if not src_path.is_file():
                raise FileNotFoundError(f"Missing {role} image: {src_path}")
            digest = sha256_file(src_path)
            w, h = image_dimensions(src_path)
            ext = src_path.suffix.lower() or ".png"
            slot = f"{role}_{i:02d}"
            opaque_rel = f"media/{slot}{ext}"
            hashes.append(digest)
            auto_forbidden.append(src_path.name)
            if len(src_path.stem) >= 5 and src_path.stem.lower() not in NEUTRAL_STEM_ALLOWLIST:
                auto_forbidden.append(src_path.stem)
            media_entries.append(
                {
                    "role": role,
                    "slot": slot,
                    "file": opaque_rel,
                    "sha256": digest,
                    "width": w,
                    "height": h,
                    "bytes": src_path.stat().st_size,
                }
            )
            private_media.append(
                {
                    "role": role,
                    "slot": slot,
                    "opaque_file": opaque_rel,
                    "source_path": str(src_path),
                    "sha256": digest,
                }
            )

    _add_media(candidate_images, "candidate")
    _add_media(donor_images, "donor")

    pid = packet_id or compute_opaque_packet_id(hashes, domain)
    packet: dict[str, Any] = {
        "schema": PACKET_SCHEMA,
        "packet_id": pid,
        "domain": domain,
        "media": media_entries,
        "rubric": {
            "classes": rubric_classes,
        },
        "response_schema": {
            "required": ["packet_id", "verdict", "defect_classes", "findings", "confidence"],
            "verdict_enum": ["pass", "reject"],
            "confidence_enum": ["low", "medium", "high"],
        },
    }
    prompt = render_blind_prompt(packet)

    leaks = audit_packet_for_leaks(packet, prompt, forbidden_tokens=auto_forbidden)
    if leaks:
        raise ValueError(f"Blind packet leak audit failed ({len(leaks)} leaks): {leaks[:5]}")

    private_link: dict[str, Any] = {
        "schema": "oos.blind_review_private_link.v1",
        "packet_id": pid,
        "media_map": private_media,
    }
    if private_metadata:
        private_link["source_metadata"] = private_metadata

    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        media_dir = out_dir / "media"
        media_dir.mkdir(parents=True, exist_ok=True)
        for pitem in private_media:
            src = Path(pitem["source_path"])
            dst = out_dir / pitem["opaque_file"]
            if dst.exists():
                dst.unlink()
            if hardlink:
                try:
                    os.link(src, dst)  # Path.hardlink_to is py3.10+
                except OSError:
                    shutil.copy2(src, dst)
            else:
                shutil.copy2(src, dst)
        (out_dir / "packet.json").write_text(json.dumps(packet, indent=2) + "\n", encoding="utf-8")
        (out_dir / "prompt.md").write_text(prompt, encoding="utf-8")
        if write_private_link:
            (out_dir / "private_link.json").write_text(
                json.dumps(private_link, indent=2) + "\n", encoding="utf-8"
            )

    return packet, prompt, private_link


def build_packet_from_board(
    board_path: Path,
    *,
    donor_images: Sequence[Path] = (),
    domain: str | None = None,
    rubric_path: Path | None = None,
    out_dir: Path | None = None,
    hardlink: bool = False,
    write_private_link: bool = False,
) -> tuple[dict[str, Any], str, dict[str, Any]]:
    """Convert a live Yaze Review Board v2 (`board.json`) into a blind packet.

    Strips author, title, id, why, tldr, changes, status, questions, playtest,
    factory_gate, details, and media captions; retains ONLY the image files.
    """
    board_dir = board_path.parent
    data = json.loads(board_path.read_text(encoding="utf-8"))
    media = data.get("media") or []
    candidate_paths: list[Path] = []
    for item in media:
        if not isinstance(item, dict):
            continue
        rel = item.get("path")
        if not rel:
            continue
        p = (board_dir / rel).resolve() if not Path(rel).is_absolute() else Path(rel)
        if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") and p.is_file():
            candidate_paths.append(p)
    if not candidate_paths:
        raise ValueError(f"No readable image media found in board {board_path}")

    inferred_domain = domain
    if inferred_domain is None:
        group = str(data.get("group") or "").lower()
        title = str(data.get("title") or "").lower()
        if any(k in group or k in title for k in ("dungeon", "room", "d1", "d2", "d3", "d4", "d5", "d6", "d7", "d8")):
            inferred_domain = "dungeon"
        elif any(k in group or k in title for k in ("overworld", "sea", "coast", "island", "village", "sky", "swamp")):
            inferred_domain = "overworld"
        elif "sprite" in group or "npc" in title:
            inferred_domain = "sprite"
        else:
            inferred_domain = "general"

    forbidden: list[str] = []
    for key in ("id", "author", "title", "baseline_sha256"):
        val = data.get(key)
        if isinstance(val, str) and len(val.strip()) >= 4:
            forbidden.append(val.strip())

    rubric = load_rubric(rubric_path)
    return build_blind_packet(
        candidate_images=candidate_paths,
        donor_images=donor_images,
        domain=inferred_domain,
        rubric=rubric,
        out_dir=out_dir,
        hardlink=hardlink,
        forbidden_tokens=forbidden,
        private_metadata={"board_path": str(board_path), "board_id": data.get("id")},
        write_private_link=write_private_link,
    )


def build_packet_from_manifest_case(
    manifest_path: Path,
    case_id: str,
    *,
    rubric_path: Path | None = None,
    out_dir: Path | None = None,
    hardlink: bool = False,
    write_private_link: bool = False,
) -> tuple[dict[str, Any], str, dict[str, Any]]:
    """Build a blind packet for a single case from a golden rejections manifest."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    cases = manifest.get("cases") or []
    match = next((c for c in cases if c.get("id") == case_id), None)
    if match is None:
        raise KeyError(f"Case id {case_id!r} not found in {manifest_path}")

    img_path = Path(match["image"]["path"])
    donors = [Path(match["donor"]["path"])] if match.get("donor") and match["donor"].get("path") else []
    rubric = load_rubric(rubric_path, manifest_classes=manifest.get("defect_classes"))
    forbidden = [case_id]
    if match.get("verbatim_quote") and len(match["verbatim_quote"]) >= 8:
        forbidden.append(match["verbatim_quote"])

    return build_blind_packet(
        candidate_images=[img_path],
        donor_images=donors,
        domain=str(match.get("domain") or "general"),
        rubric=rubric,
        out_dir=out_dir,
        hardlink=hardlink,
        forbidden_tokens=forbidden,
        private_metadata={"manifest_path": str(manifest_path), "case_id": case_id},
        write_private_link=write_private_link,
    )


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Build an author-context-free blind visual QA review packet."
    )
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--image", action="append", type=Path, help="Candidate image PNG (repeatable)")
    src.add_argument("--board", type=Path, help="Path to a Yaze Review Board v2 board.json")
    src.add_argument("--manifest", type=Path, help="Path to golden_rejections manifest.json (requires --case-id)")

    p.add_argument("--case-id", help="Case ID inside --manifest")
    p.add_argument("--donor", action="append", default=[], type=Path, help="Optional donor/baseline image PNG (repeatable)")
    p.add_argument("--domain", choices=VALID_DOMAINS, help="Broad visual domain (default: general or inferred)")
    p.add_argument("--rubric", type=Path, help="Optional custom rubric JSON or Markdown file")
    p.add_argument("--out", required=True, type=Path, help="Output directory for blinded packet")
    p.add_argument("--hardlink", action="store_true", help="Hardlink media files instead of copying when possible")
    p.add_argument("--write-private-link", action="store_true", help="Also write private_link.json mapping opaque labels back to sources (do NOT send to reviewer)")
    p.add_argument("--json", action="store_true", help="Print packet summary as JSON")
    return p.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.manifest is not None:
        if not args.case_id:
            print("ERROR: --manifest requires --case-id", file=sys.stderr)
            return 2
        packet, prompt, _ = build_packet_from_manifest_case(
            args.manifest,
            args.case_id,
            rubric_path=args.rubric,
            out_dir=args.out,
            hardlink=args.hardlink,
            write_private_link=args.write_private_link,
        )
    elif args.board is not None:
        packet, prompt, _ = build_packet_from_board(
            args.board,
            donor_images=args.donor,
            domain=args.domain,
            rubric_path=args.rubric,
            out_dir=args.out,
            hardlink=args.hardlink,
            write_private_link=args.write_private_link,
        )
    else:
        packet, prompt, _ = build_blind_packet(
            candidate_images=args.image,
            donor_images=args.donor,
            domain=args.domain or "general",
            rubric=load_rubric(args.rubric),
            out_dir=args.out,
            hardlink=args.hardlink,
            write_private_link=args.write_private_link,
        )

    summary = {
        "packet_id": packet["packet_id"],
        "domain": packet["domain"],
        "out_dir": str(args.out),
        "media_count": len(packet["media"]),
        "rubric_classes": len(packet["rubric"]["classes"]),
        "prompt_chars": len(prompt),
        "leaks": 0,
    }
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(
            f"Built blind packet {summary['packet_id']} ({summary['domain']}, "
            f"{summary['media_count']} media, {summary['rubric_classes']} rubric classes, 0 leaks) -> {args.out}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
