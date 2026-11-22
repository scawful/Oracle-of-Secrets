#!/usr/bin/env python3
"""Manifest-driven HTML comparison atlas builder for dungeon room reviews.

Graduated from single-purpose atlas generators into a reusable, validated HTML
builder. Supports floor groups, historical/current/proposed PNG cards with PNG
IHDR header dimension validation, guarded z3ed object-plan JSON links, and
linked dungeon_route_map.html interactive audit pages.
"""

from __future__ import annotations

import argparse
from html import escape
import json
import os
from pathlib import Path
import re
import struct
import sys


class AtlasError(ValueError):
    """Raised when an atlas manifest or any referenced asset fails validation."""


def normalize_room_id(raw: int | str) -> tuple[int, str]:
    """Parse room ID from int, '0xDA', '$DA', or bare hex 'DA' into (int, hex_str)."""
    if isinstance(raw, bool):
        raise AtlasError("room_id cannot be a boolean")
    if isinstance(raw, int):
        rid = raw
    elif isinstance(raw, str):
        text = raw.strip()
        if text.startswith("$"):
            rid = int(text[1:], 16)
        elif text.lower().startswith("0x"):
            rid = int(text, 16)
        else:
            rid = int(text, 16)
    else:
        raise AtlasError(f"Invalid room_id: {raw!r}")
    if not 0 <= rid < 0x1000:
        raise AtlasError(f"room_id out of range: 0x{rid:X}")
    label = f"{rid:02X}" if rid < 0x100 else f"{rid:03X}"
    return rid, label


def rich_text(text: str) -> str:
    """Escape HTML while allowing simple **bold** emphasis spans."""
    return re.sub(r"\*\*(.*?)\*\*", r"<strong>\1</strong>", escape(text.strip(), quote=True))


def read_png_dimensions(png_path: Path) -> tuple[int, int]:
    """Validate PNG signature + IHDR chunk and return (width, height)."""
    if not png_path.is_file():
        raise AtlasError(f"Missing PNG asset: {png_path}")
    with png_path.open("rb") as handle:
        header = handle.read(24)
    if (
        len(header) < 24
        or header[:8] != b"\x89PNG\r\n\x1a\n"
        or header[12:16] != b"IHDR"
    ):
        raise AtlasError(f"Invalid PNG header (expected PNG/IHDR): {png_path}")
    width, height = struct.unpack(">II", header[16:24])
    if width <= 0 or height <= 0:
        raise AtlasError(f"Invalid PNG dimensions ({width}x{height}): {png_path}")
    return width, height


def validate_object_plan(plan_path: Path) -> dict:
    """Validate that a linked guarded object plan file exists and parses as v1 JSON."""
    if not plan_path.is_file():
        raise AtlasError(f"Missing object plan file: {plan_path}")
    try:
        data = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AtlasError(f"Invalid object plan JSON ({plan_path}): {exc}") from exc
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("edits"), list):
        raise AtlasError(f"Object plan must be version 1 with an edits list: {plan_path}")
    sha = data.get("rom_sha256")
    if not isinstance(sha, str) or len(sha) != 64:
        raise AtlasError(f"Object plan missing 64-character rom_sha256 guard: {plan_path}")
    return data


def validate_audit_page(audit_path: Path) -> None:
    """Validate that a linked dungeon_route_map.html audit page exists and is populated."""
    if not audit_path.is_file():
        raise AtlasError(f"Missing audit HTML page: {audit_path}")
    content = audit_path.read_text(encoding="utf-8")
    if not content.strip():
        raise AtlasError(f"Empty audit HTML page: {audit_path}")
    if "/*AUDIT_DATA*/" in content:
        raise AtlasError(f"Unpopulated dungeon_route_map.html template (still has /*AUDIT_DATA*/): {audit_path}")


def _resolve_local(raw_path: str, base_dir: Path) -> Path:
    candidate = Path(raw_path)
    return candidate.resolve() if candidate.is_absolute() else (base_dir / candidate).resolve()


def _rel_href(target: Path, out_dir: Path) -> str:
    return Path(os.path.relpath(target, out_dir)).as_posix()


def _format_href(raw_href: str, base_dir: Path, out_dir: Path) -> str:
    if raw_href.startswith(("http://", "https://", "#")):
        return raw_href
    resolved = _resolve_local(raw_href, base_dir)
    return _rel_href(resolved, out_dir)


def _figure_html(
    path: Path,
    out_dir: Path,
    label: str,
    alt: str,
    *,
    wide: bool = False,
) -> str:
    width, height = read_png_dimensions(path)
    rel = _rel_href(path, out_dir)
    cls = ' class="wide"' if wide else ""
    caption = f"<figcaption>{escape(label, quote=True)}</figcaption>" if label else ""
    return (
        f'<figure{cls}><a href="{escape(rel, quote=True)}">'
        f'<img src="{escape(rel, quote=True)}" width="{width}" height="{height}" '
        f'loading="lazy" alt="{escape(alt, quote=True)}"></a>{caption}</figure>'
    )


def _normalize_cards(room_entry: dict, field_names: tuple[str, ...]) -> list[dict]:
    cards: list[dict] = []
    for name in field_names:
        items = room_entry.get(name, [])
        if not isinstance(items, list):
            raise AtlasError(f"Room card field {name!r} must be a list")
        for item in items:
            if not isinstance(item, dict) or not item.get("path"):
                raise AtlasError(f"Each entry in {name!r} must be an object with 'path'")
            cards.append(item)
    return cards


def _normalize_links(raw_links: list, default_label: str) -> list[dict]:
    if not isinstance(raw_links, list):
        raise AtlasError("Link field must be a list")
    result = []
    for entry in raw_links:
        if isinstance(entry, str):
            result.append({"path": entry, "label": default_label})
        elif isinstance(entry, dict) and entry.get("path"):
            result.append({"path": entry["path"], "label": entry.get("label") or default_label})
        else:
            raise AtlasError(f"Invalid link entry: {entry!r}")
    return result


def build_atlas(
    manifest: dict,
    *,
    base_dir: Path,
    out_html: Path,
) -> tuple[str, dict]:
    """Validate all manifest entries/assets and render standalone HTML + summary."""
    if not isinstance(manifest, dict):
        raise AtlasError("Atlas manifest must be a JSON object")
    schema_version = manifest.get("schema_version", 1)
    if schema_version != 1:
        raise AtlasError(f"Unsupported atlas manifest schema_version: {schema_version!r}")

    title = manifest.get("title") or "Dungeon review atlas"
    floors = manifest.get("floors")
    if not isinstance(floors, list) or not floors:
        raise AtlasError("Atlas manifest requires a nonempty 'floors' list")

    raw_rooms = manifest.get("rooms")
    rooms_by_label: dict[str, dict] = {}
    if isinstance(raw_rooms, dict):
        for raw_key, room_obj in raw_rooms.items():
            if not isinstance(room_obj, dict):
                raise AtlasError(f"rooms[{raw_key!r}] must be an object")
            _, label = normalize_room_id(room_obj.get("room_id", raw_key))
            if label in rooms_by_label:
                raise AtlasError(f"Duplicate room entry for ${label}")
            rooms_by_label[label] = room_obj
    elif isinstance(raw_rooms, list):
        for idx, room_obj in enumerate(raw_rooms):
            if not isinstance(room_obj, dict) or "room_id" not in room_obj:
                raise AtlasError(f"rooms[{idx}] must be an object with 'room_id'")
            _, label = normalize_room_id(room_obj["room_id"])
            if label in rooms_by_label:
                raise AtlasError(f"Duplicate room entry for ${label}")
            rooms_by_label[label] = room_obj
    else:
        raise AtlasError("Atlas manifest requires 'rooms' as a dict or list")

    out_dir = out_html.resolve().parent
    stats = {
        "floors": len(floors),
        "rooms": 0,
        "images_validated": 0,
        "object_plans_linked": 0,
        "audit_pages_linked": 0,
    }

    normalized_floors: list[tuple[str, str, list[str]]] = []
    seen_in_floors: set[str] = set()
    for idx, floor in enumerate(floors):
        if not isinstance(floor, dict) or not floor.get("title"):
            raise AtlasError(f"floors[{idx}] requires 'title' and 'rooms'")
        fid = str(floor.get("id") or f"floor-{idx}")
        members: list[str] = []
        for raw_rid in floor.get("rooms", []):
            _, label = normalize_room_id(raw_rid)
            if label not in rooms_by_label:
                raise AtlasError(f"Floor {floor['title']!r} references missing room ${label}")
            if label in seen_in_floors:
                raise AtlasError(f"Room ${label} appears in multiple floor groups")
            seen_in_floors.add(label)
            members.append(label)
        if not members:
            raise AtlasError(f"floors[{idx}] ({floor['title']!r}) has no rooms")
        normalized_floors.append((fid, str(floor["title"]), members))

    missing_from_floors = set(rooms_by_label) - seen_in_floors
    if missing_from_floors:
        raise AtlasError(
            f"Rooms not assigned to any floor group: {sorted(f'${r}' for r in missing_from_floors)}"
        )

    # Top navigation & optional highlight sections.
    nav_links: list[str] = []
    sections_html: list[str] = []
    for idx, sec in enumerate(manifest.get("sections", [])):
        if not isinstance(sec, dict) or not sec.get("title"):
            raise AtlasError(f"sections[{idx}] requires 'title'")
        sec_id = str(sec.get("id") or f"section-{idx}")
        nav_links.append(f'<a href="#{escape(sec_id, quote=True)}">{escape(sec["title"])}</a>')
        paras = sec.get("paragraphs")
        if paras is None and sec.get("body"):
            paras = [sec["body"]]
        para_html = "".join(f"<p>{rich_text(str(p))}</p>" for p in (paras or []))
        figs_html = []
        for fig in sec.get("figures", []):
            fig_path = _resolve_local(fig["path"], base_dir)
            figs_html.append(
                _figure_html(
                    fig_path,
                    out_dir,
                    str(fig.get("caption", "")),
                    str(fig.get("alt") or fig.get("caption") or sec["title"]),
                    wide=bool(fig.get("wide", True)),
                )
            )
            stats["images_validated"] += 1
        sec_links = []
        for link in sec.get("links", []):
            href = _format_href(str(link["href"]), base_dir, out_dir)
            sec_links.append(f'<a href="{escape(href, quote=True)}">{escape(str(link["label"]))}</a>')
        links_p = f'<p>{" · ".join(sec_links)}</p>' if sec_links else ""
        sections_html.append(
            f'<section id="{escape(sec_id, quote=True)}">'
            f'<h2>{escape(str(sec["title"]))}</h2>'
            f'{para_html}{"".join(figs_html)}{links_p}</section>'
        )

    for fid, ftitle, _ in normalized_floors:
        nav_links.append(f'<a href="#{escape(fid, quote=True)}">{escape(ftitle)}</a>')

    refs = manifest.get("references", [])
    if refs:
        nav_links.append('<a href="#references">References</a>')

    def render_room_card(label: str) -> str:
        stats["rooms"] += 1
        room_obj = rooms_by_label[label]
        rtitle = str(room_obj.get("title") or "")
        heading = f"${label} {escape(rtitle)}".strip()

        primary_cards = _normalize_cards(
            room_obj, ("current_cards", "proposed_cards", "cards", "versions")
        )
        history_cards = _normalize_cards(room_obj, ("historical_cards", "history"))

        if not primary_cards and not history_cards:
            raise AtlasError(f"Room ${label} must include at least one image card")

        primary_html = []
        for card in primary_cards:
            cpath = _resolve_local(str(card["path"]), base_dir)
            clabel = str(card.get("label") or card.get("role") or "Render")
            alt = str(card.get("alt") or f"Room ${label}, {clabel}")
            primary_html.append(_figure_html(cpath, out_dir, clabel, alt))
            stats["images_validated"] += 1

        action_links: list[str] = []
        for plan_item in _normalize_links(room_obj.get("object_plans", []), "Guarded object plan"):
            ppath = _resolve_local(str(plan_item["path"]), base_dir)
            plan_data = validate_object_plan(ppath)
            rel = _rel_href(ppath, out_dir)
            edit_count = len(plan_data["edits"])
            action_links.append(
                f'<a class="badge-link plan-link" href="{escape(rel, quote=True)}">'
                f'{escape(str(plan_item["label"]))} ({edit_count} edits)</a>'
            )
            stats["object_plans_linked"] += 1

        for audit_item in _normalize_links(room_obj.get("audit_pages", []), "Route audit map"):
            apath = _resolve_local(str(audit_item["path"]), base_dir)
            validate_audit_page(apath)
            rel = _rel_href(apath, out_dir)
            action_links.append(
                f'<a class="badge-link audit-link" href="{escape(rel, quote=True)}">'
                f'{escape(str(audit_item["label"]))}</a>'
            )
            stats["audit_pages_linked"] += 1

        for extra in room_obj.get("links", []):
            href = _format_href(str(extra["href"]), base_dir, out_dir)
            action_links.append(
                f'<a href="{escape(href, quote=True)}">{escape(str(extra["label"]))}</a>'
            )

        links_block = f'<p class="room-links">{" · ".join(action_links)}</p>' if action_links else ""
        summary_text = room_obj.get("summary") or room_obj.get("notes") or ""
        summary_html = f"<p>{rich_text(str(summary_text))}</p>" if summary_text else ""

        history_block = ""
        proto = room_obj.get("prototypes")
        hist_text = room_obj.get("historical_summary") or room_obj.get("comparison_notes") or ""
        if history_cards or hist_text or proto:
            hist_figs = []
            for card in history_cards:
                cpath = _resolve_local(str(card["path"]), base_dir)
                clabel = str(card.get("label") or "Historical")
                alt = str(card.get("alt") or f"Room ${label}, {clabel}")
                hist_figs.append(_figure_html(cpath, out_dir, clabel, alt))
                stats["images_validated"] += 1
            proto_html = ""
            if isinstance(proto, dict):
                p_note = f"<p>{rich_text(str(proto['note']))}</p>" if proto.get("note") else ""
                p_figs = []
                for card in proto.get("cards", []):
                    cpath = _resolve_local(str(card["path"]), base_dir)
                    clabel = str(card.get("label") or "Prototype")
                    p_figs.append(_figure_html(cpath, out_dir, clabel, f"Room ${label}, {clabel}"))
                    stats["images_validated"] += 1
                p_figs_div = f'<div class="images private">{"".join(p_figs)}</div>' if p_figs else ""
                proto_html = f"<h4>Prototype evidence</h4>{p_note}{p_figs_div}"
            open_attr = " open" if room_obj.get("history_open") else ""
            hist_note = f"<p>{rich_text(str(hist_text))}</p>" if hist_text else ""
            hist_div = f'<div class="images history">{"".join(hist_figs)}</div>' if hist_figs else ""
            history_block = (
                f"<details{open_attr}><summary>Room history</summary>"
                f"{hist_div}{hist_note}{proto_html}</details>"
            )

        return (
            f'<section class="room" id="room-{label}">'
            f"<h3>{heading}</h3>"
            f'<div class="images">{"".join(primary_html)}</div>'
            f"{summary_html}{links_block}{history_block}</section>"
        )

    floor_blocks = []
    for fid, ftitle, members in normalized_floors:
        jumps = " ".join(f'<a href="#room-{r}">${r}</a>' for r in members)
        cards_html = "".join(render_room_card(r) for r in members)
        floor_blocks.append(
            f'<h2 id="{escape(fid, quote=True)}">{escape(ftitle)}</h2>'
            f'<nav aria-label="{escape(ftitle, quote=True)}">{jumps}</nav>'
            f"{cards_html}"
        )

    subtitle_items = manifest.get("subtitle") or manifest.get("intro")
    if isinstance(subtitle_items, str):
        subtitle_html = f"<p>{rich_text(subtitle_items)}</p>"
    elif isinstance(subtitle_items, list):
        subtitle_html = "".join(f"<p>{rich_text(str(s))}</p>" for s in subtitle_items)
    else:
        subtitle_html = ""

    top_links_html = ""
    if manifest.get("top_links"):
        items = [
            f'<a href="{escape(_format_href(str(l["href"]), base_dir, out_dir), quote=True)}">{escape(str(l["label"]))}</a>'
            for l in manifest["top_links"]
        ]
        top_links_html = f'<p>{" · ".join(items)}</p>'

    ref_html = ""
    if refs:
        lis = []
        for ref in refs:
            rtitle = f"<strong>{escape(str(ref['title']))}.</strong> " if ref.get("title") else ""
            desc = rich_text(str(ref.get("description", "")))
            link = (
                f' <a href="{escape(_format_href(str(ref["url"]), base_dir, out_dir), quote=True)}">'
                f'{escape(str(ref.get("link_label") or ref["url"]))}</a>'
                if ref.get("url")
                else ""
            )
            lis.append(f"<li>{rtitle}{desc}{link}</li>")
        ref_html = f'<h2 id="references">References</h2><ul>{"".join(lis)}</ul>'

    html = (
        "<!doctype html>\n"
        '<html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        f"<title>{escape(str(title))}</title>\n"
        "<style>\n"
        ":root { color-scheme: dark; font-family: system-ui, sans-serif; background: #1b1917; color: #f8eedf; }\n"
        "body { max-width: 1320px; margin: auto; padding: clamp(14px,3vw,40px); }\n"
        "h1,h2,h3 { line-height: 1.15; }\n"
        "h1 { font-size: clamp(2rem,4vw,3.2rem); margin: .2em 0; }\n"
        "h2 { border-top: 1px solid #5c5045; padding-top: 24px; margin-top: 44px; }\n"
        "h3 { font-size: 1.25rem; margin: 0 0 12px; }\n"
        "p, li { line-height: 1.5; max-width: 82ch; }\n"
        "a { color: #ffc580; text-underline-offset: .18em; }\n"
        "a:focus-visible { outline: 3px solid #ffdf9b; outline-offset: 3px; }\n"
        "nav { display: flex; flex-wrap: wrap; gap: 12px; padding-bottom: 8px; }\n"
        ".room { background: #24211e; padding: clamp(12px,2vw,22px); margin: 16px 0; scroll-margin-top: 14px; border-radius: 6px; }\n"
        ".images { display: flex; flex-wrap: wrap; gap: 10px; }\n"
        "figure { flex: 1 1 215px; max-width: 425px; margin: 0; }\n"
        ".history figure { flex-basis: 152px; max-width: 240px; }\n"
        ".private figure { flex-basis: 300px; max-width: 540px; }\n"
        ".wide { max-width: 100%; }\n"
        "details { margin-top: 16px; }\n"
        "summary { cursor: pointer; margin-bottom: 10px; }\n"
        "h4 { margin-bottom: 4px; }\n"
        "img { display: block; width: 100%; height: auto; background: #171412; image-rendering: pixelated; }\n"
        "figcaption { padding-top: 6px; color: #ecdbc5; font-size: .88rem; }\n"
        ".badge-link { display: inline-block; padding: 2px 8px; border: 1px solid #6b5d4e; border-radius: 4px; background: #2e2924; }\n"
        "</style>\n"
        "<main>\n"
        f"<h1>{escape(str(title))}</h1>\n"
        f"{subtitle_html}\n"
        f'<nav aria-label="Atlas">{"".join(nav_links)}</nav>\n'
        f"{top_links_html}\n"
        f'{"".join(sections_html)}\n'
        f'{"".join(floor_blocks)}\n'
        f"{ref_html}\n"
        "</main></html>\n"
    )
    summary = {"out": str(out_html), "title": str(title), **stats}
    return html, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path, help="Atlas manifest JSON")
    parser.add_argument("--out", required=True, type=Path, help="Output HTML file path")
    parser.add_argument(
        "--base-dir",
        type=Path,
        default=None,
        help="Root directory for resolving relative asset paths (defaults to manifest parent)",
    )
    args = parser.parse_args(argv)
    try:
        manifest_path = args.manifest.resolve()
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        base_dir = args.base_dir.resolve() if args.base_dir else manifest_path.parent
        html, summary = build_atlas(manifest, base_dir=base_dir, out_html=args.out)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(html, encoding="utf-8")
        print(json.dumps(summary, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError, AtlasError) as error:
        print(f"dungeon_review_atlas: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
