(() => {
  "use strict";

  const STORE_KEY = "oos-beta-guide-v1";
  const LAYER_DEFS = [
    { id: "route", label: "Intended route", color: "#d1a866" },
    { id: "labels", label: "Area names", color: "#d1a866" },
    { id: "entrance", label: "Entrances", color: "#5fa2c3" },
    { id: "heart", label: "Heart pieces", color: "#d96b6b" },
    { id: "secret", label: "Secrets", color: "#e08e52" },
    { id: "hole", label: "Holes", color: "#b78bd9" },
    { id: "warp", label: "Warps", color: "#86ad73" },
    { id: "coords", label: "Screen IDs", color: "#9e927f" },
  ];
  const KIND_FILTERS = [
    { id: "all", label: "All" },
    { id: "required", label: "Main" },
    { id: "song", label: "Songs" },
    { id: "optional", label: "Side & Masks" },
    { id: "optional_mini", label: "Mini-Dungeons" },
    { id: "bottle", label: "Bottles" },
    { id: "ring", label: "Rings" },
    { id: "magic", label: "Magic" },
    { id: "maple", label: "Maple" },
  ];

  const WORLD_SHORT = {
    kalyxo: "Kalyxo",
    abyss: "Eon Abyss",
    special: "Lyra Sea",
    island: "Kalyxo + Lyra Sea",
  };

  let DATA = null;
  const state = loadState();
  const mapView = {
    world: "kalyxo",
    z: 0.16,
    tx: 0,
    ty: 0,
    dragging: false,
    moved: false,
    startX: 0,
    startY: 0,
    selectedArea: null,
    selectedMarker: null,
    selectedStop: null,
    focusedBeatId: null,
  };

  function defaultState() {
    return {
      progress: 0,
      shieldOn: true,
      tab: "walkthrough",
      revealedBeats: {},
      peekedBeats: {},
      revealedItems: {},
      peekedItems: {},
      foundItems: {},
      revealedWorlds: {},
      layers: ["route"],
      kindFilter: "all",
      search: "",
      showFutureNames: false,
    };
  }

  function loadState() {
    try {
      const raw = localStorage.getItem(STORE_KEY);
      if (!raw) return defaultState();
      const parsed = { ...defaultState(), ...JSON.parse(raw) };
      if (parsed.tab === "map") parsed.tab = "walkthrough";
      if (!Array.isArray(parsed.layers)) parsed.layers = ["route"];
      if (!parsed.layers.includes("route") && !parsed._routeToggled) {
        parsed.layers = ["route", ...parsed.layers];
      }
      return parsed;
    } catch {
      return defaultState();
    }
  }

  function saveState() {
    try {
      localStorage.setItem(STORE_KEY, JSON.stringify(state));
    } catch {}
  }

  function el(tag, attrs = {}, children = []) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === "className") node.className = v;
      else if (k === "text") node.textContent = v;
      else if (k.startsWith("on") && typeof v === "function") {
        node.addEventListener(k.slice(2).toLowerCase(), v);
      } else if (v !== null && v !== undefined && v !== false) {
        node.setAttribute(k, v === true ? "" : String(v));
      }
    }
    for (const ch of children) {
      if (ch == null) continue;
      node.appendChild(typeof ch === "string" ? document.createTextNode(ch) : ch);
    }
    return node;
  }

  function isBeatUnlocked(idx) {
    return !state.shieldOn || idx <= state.progress;
  }

  function isWorldUnlocked(w) {
    if (!state.shieldOn || !w.spoiler_default) return true;
    if (state.progress >= w.unlock_beat) return true;
    return Boolean(state.revealedWorlds[w.id]);
  }

  function getWorldShortLabel(worldId) {
    return WORLD_SHORT[worldId] || worldId;
  }

  function getStopBadge(beatIdx, stopIdx, totalStops) {
    return totalStops > 1 ? `${beatIdx + 1}.${stopIdx + 1}` : String(beatIdx + 1);
  }

  function formatStopSummary(entries) {
    if (!entries.length) return "";
    if (entries.length === 1) return entries[0].badge;
    let contiguous = true;
    for (let i = 1; i < entries.length; i++) {
      if (entries[i].stopIdx !== entries[i - 1].stopIdx + 1) {
        contiguous = false;
        break;
      }
    }
    if (contiguous) {
      return `${entries[0].badge}–${entries[entries.length - 1].badge}`;
    }
    return entries.map((e) => e.badge).join(", ");
  }

  function renderControls() {
    const sel = document.getElementById("progress-select");
    sel.innerHTML = "";
    DATA.beats.forEach((b, idx) => {
      const label = isBeatUnlocked(idx)
        ? `${idx + 1}. ${b.spoiler_title}`
        : `${idx + 1}. ${b.safe_title}`;
      const opt = el("option", { value: idx, text: label });
      if (idx === state.progress) opt.selected = true;
      sel.appendChild(opt);
    });
    document.getElementById("show-all-spoilers").checked = !state.shieldOn;
  }

  // ---------- Walkthrough ----------
  function makeHintRow(tierNum, label, text, curTier, onReveal) {
    const open = !state.shieldOn || curTier >= tierNum;
    const row = el("div", {
      className: `g-hint-row tier-${tierNum}${open ? " is-open" : ""}`,
    });
    if (open) {
      row.appendChild(
        el("p", { className: "g-hint-text" }, [
          el("span", { className: "g-hint-label", text: `${label}:` }),
          document.createTextNode(text),
        ])
      );
    } else {
      row.appendChild(
        el("button", {
          type: "button",
          className: "g-hint-trigger",
          text: `▸ Reveal ${label.toLowerCase()}`,
          onClick: onReveal,
        })
      );
    }
    return row;
  }

  function renderWalkthrough() {
    const list = document.getElementById("beats-list");
    list.innerHTML = "";
    let lastAct = null;
    const actNames = {
      1: "Act I — Kalyxo & First Three Essences",
      2: "Act II — Lyra Sea, Shrines & Elemental Dungeons",
      3: "Act III — Garrison, Sky Islands & Finale",
    };

    DATA.beats.forEach((b, idx) => {
      if (b.act !== lastAct) {
        lastAct = b.act;
        list.appendChild(
          el("h2", { className: "g-act-heading", text: actNames[b.act] || b.act_label })
        );
      }

      const unlocked = isBeatUnlocked(idx);
      const peeked = Boolean(state.peekedBeats[b.id]);
      const isCurrent = idx === state.progress;
      const isDone = idx < state.progress;
      const curTier = state.revealedBeats[b.id] || 0;
      const visible = unlocked || peeked;

      const ch = el("article", {
        id: `chapter-${b.id}`,
        className:
          "g-chapter" +
          (isCurrent ? " is-current" : "") +
          (isDone ? " is-done" : "") +
          (!visible ? " is-shielded" : ""),
      });

      const titleText =
        !state.shieldOn || isDone || curTier >= 2 || peeked
          ? b.spoiler_title
          : b.safe_title;

      const actions = [];
      if (visible && b.route_stops && b.route_stops.length) {
        actions.push(
          el("button", {
            type: "button",
            className: "g-link-btn",
            text: "Show on map",
            onClick: () => focusBeatOnMap(b),
          })
        );
      }
      if (isCurrent && idx < DATA.beats.length - 1) {
        actions.push(
          el("button", {
            type: "button",
            className: "g-btn g-btn-accent",
            text: "Mark complete →",
            onClick: () => {
              state.progress = idx + 1;
              mapView.focusedBeatId = null;
              mapView.selectedStop = null;
              saveState();
              renderAll();
            },
          })
        );
      } else if (!isCurrent) {
        actions.push(
          el("button", {
            type: "button",
            className: "g-link-btn",
            text: "Set current",
            onClick: () => {
              state.progress = idx;
              mapView.focusedBeatId = null;
              mapView.selectedStop = null;
              saveState();
              renderAll();
            },
          })
        );
      }
      if (!unlocked) {
        actions.push(
          el("button", {
            type: "button",
            className: "g-link-btn",
            text: peeked ? "Hide" : "Peek ahead",
            onClick: () => {
              state.peekedBeats[b.id] = !peeked;
              saveState();
              renderWalkthrough();
            },
          })
        );
      }

      ch.appendChild(
        el("div", { className: "g-chapter-head" }, [
          el("div", { className: "g-chapter-title-row" }, [
            el("span", { className: "g-ch-num", text: String(idx + 1).padStart(2, "0") }),
            el("h3", { className: "g-ch-title", text: titleText }),
            isCurrent
              ? el("span", { className: "g-ch-state", text: "Current" })
              : isDone
              ? el("span", { className: "g-ch-state", text: "Done" })
              : null,
          ]),
          el("div", { className: "g-ch-actions" }, actions),
        ])
      );

      if (visible) {
        const body = el("div", { className: "g-ch-body" });
        const hints = el("div", { className: "g-hints" });

        if (b.prereq) {
          hints.appendChild(
            makeHintRow(1, "Requires", b.prereq, curTier, () => {
              state.revealedBeats[b.id] = Math.max(curTier, 1);
              saveState();
              renderWalkthrough();
            })
          );
        }
        const stops = b.route_stops || [];
        if (b.route || stops.length) {
          const routeOpen = !state.shieldOn || curTier >= 2;
          const routeRow = el("div", {
            className: `g-hint-row tier-2${routeOpen ? " is-open" : ""}`,
          });
          if (routeOpen) {
            if (b.route) {
              routeRow.appendChild(
                el("p", { className: "g-hint-text" }, [
                  el("span", { className: "g-hint-label", text: "Route:" }),
                  document.createTextNode(b.route),
                ])
              );
            }
            if (stops.length) {
              const beatWorlds = new Set(stops.map((s) => s.world));
              const multiWorld = beatWorlds.size > 1;
              const stopBar = el("div", {
                className: "g-route-stops",
                "aria-label": `Chapter ${idx + 1} route stops`,
              });
              stops.forEach((st, sIdx) => {
                if (sIdx > 0) {
                  stopBar.appendChild(
                    el("span", { className: "g-stop-sep", "aria-hidden": "true", text: "→" })
                  );
                }
                const badge = getStopBadge(idx, sIdx, stops.length);
                const isSelected =
                  mapView.selectedStop &&
                  mapView.selectedStop.beatId === b.id &&
                  mapView.selectedStop.stopIdx === sIdx;
                const worldShort = getWorldShortLabel(st.world);
                const btnChildren = [
                  el("span", { className: "g-stop-num", text: badge }),
                  el("span", { className: "g-stop-label", text: st.label }),
                ];
                if (multiWorld) {
                  btnChildren.push(el("span", { className: "g-stop-world", text: worldShort }));
                }
                stopBar.appendChild(
                  el(
                    "button",
                    {
                      type: "button",
                      className:
                        "g-stop-btn" +
                        (isCurrent ? " is-current" : isDone ? " is-done" : "") +
                        (isSelected ? " is-active" : ""),
                      title: `Pan map to ${badge} ${st.label} (${worldShort})`,
                      onClick: () => focusStopOnMap(b, sIdx),
                    },
                    btnChildren
                  )
                );
              });
              routeRow.appendChild(stopBar);
            }
          } else {
            routeRow.appendChild(
              el("button", {
                type: "button",
                className: "g-hint-trigger",
                text: "▸ Reveal route",
                onClick: () => {
                  state.revealedBeats[b.id] = Math.max(curTier, 2);
                  saveState();
                  renderWalkthrough();
                  renderMap();
                },
              })
            );
          }
          hints.appendChild(routeRow);
        }
        body.appendChild(hints);

        const beatItems = DATA.entries.filter(
          (e) => e.beat === b.id && (e.kind === "required" || e.kind === "song")
        );
        if (beatItems.length) {
          const itemsOpen = !state.shieldOn || isDone || curTier >= 3 || peeked;
          if (!itemsOpen) {
            body.appendChild(
              el("div", { className: "g-hints g-hints-sub" }, [
                el("div", { className: "g-hint-row" }, [
                  el("button", {
                    type: "button",
                    className: "g-hint-trigger",
                    text: `▸ Reveal items (${beatItems.length})`,
                    onClick: () => {
                      state.revealedBeats[b.id] = 3;
                      saveState();
                      renderWalkthrough();
                    },
                  }),
                ]),
              ])
            );
          } else {
            const strip = el("div", { className: "g-ch-items" }, [
              el("span", { text: "Items:" }),
            ]);
            beatItems.forEach((item) => {
              const btn = el("button", {
                type: "button",
                className: `g-inline-item${state.foundItems[item.id] ? " is-found" : ""}`,
                onClick: () => {
                  state.tab = "items";
                  state.kindFilter = "all";
                  state.search = item.name;
                  state.peekedItems[item.id] = true;
                  saveState();
                  switchTab("items");
                  document.getElementById("item-search").value = item.name;
                  renderItems();
                },
              });
              if (item.icon && DATA.icons[item.icon]) {
                btn.appendChild(el("img", { src: DATA.icons[item.icon], alt: "" }));
              }
              btn.appendChild(
                document.createTextNode(item.name + (state.foundItems[item.id] ? " ✓" : ""))
              );
              strip.appendChild(btn);
            });
            body.appendChild(strip);
          }
        }

        ch.appendChild(body);
      }

      list.appendChild(ch);
    });
  }

  // ---------- 3-World Map ----------
  function getWorldBounds(worldId) {
    const S = DATA.map.screen || 512;
    return worldId === "island" ? { w: 16 * S, h: 8 * S } : { w: 8 * S, h: 8 * S };
  }

  function applyMapTransform() {
    const stage = document.getElementById("map-stage");
    stage.style.transform = `translate(${mapView.tx}px, ${mapView.ty}px) scale(${mapView.z})`;
  }

  function fitMapToView() {
    const vp = document.getElementById("map-viewport");
    const rect = vp.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const b = getWorldBounds(mapView.world);
    const pad = 16;
    const scale = Math.min((rect.width - pad * 2) / b.w, (rect.height - pad * 2) / b.h);
    mapView.z = Math.max(0.05, Math.min(1.5, scale));
    mapView.tx = (rect.width - b.w * mapView.z) / 2;
    mapView.ty = (rect.height - b.h * mapView.z) / 2;
    applyMapTransform();
  }

  function renderMapStatus() {
    const bar = document.getElementById("map-status");
    bar.innerHTML = "";
    const showCoords = state.layers.includes("coords");

    if (mapView.selectedStop) {
      const beat = DATA.beats.find((b) => b.id === mapView.selectedStop.beatId);
      const stops = (beat && beat.route_stops) || [];
      const st = stops[mapView.selectedStop.stopIdx];
      if (beat && st) {
        const badge = getStopBadge(beat.index, mapView.selectedStop.stopIdx, stops.length);
        const worldShort = getWorldShortLabel(st.world);
        bar.appendChild(
          el("span", {}, [
            el("strong", { text: `${badge} ${st.label}` }),
            document.createTextNode(` — Ch. ${beat.index + 1} · ${worldShort}`),
          ])
        );
        if (showCoords) {
          bar.appendChild(el("code", { text: `${st.world} 0x${st.map} (${st.x}, ${st.y})` }));
        }
        return;
      }
    }

    if (mapView.selectedMarker) {
      const m = mapView.selectedMarker;
      const area = DATA.map.areas.find((a) => a.id === m.map);
      const areaName = (area && area.name) || "Overworld";
      bar.appendChild(
        el("span", {}, [
          el("strong", { text: m.label }),
          document.createTextNode(` — ${areaName}`),
        ])
      );
      if (showCoords) {
        bar.appendChild(el("code", { text: `${m.world} 0x${m.map} (${m.x}, ${m.y})` }));
      }
      return;
    }

    if (mapView.selectedArea) {
      const a = mapView.selectedArea;
      const ms = DATA.map.markers.filter((m) => m.map === a.id);
      const counts = {};
      ms.forEach((m) => (counts[m.layer] = (counts[m.layer] || 0) + 1));
      const parts = [];
      if (counts.entrance) parts.push(`${counts.entrance} entrance${counts.entrance > 1 ? "s" : ""}`);
      if (counts.heart) parts.push(`${counts.heart} heart piece${counts.heart > 1 ? "s" : ""}`);
      if (counts.secret) parts.push(`${counts.secret} secret${counts.secret > 1 ? "s" : ""}`);
      if (counts.hole) parts.push(`${counts.hole} hole${counts.hole > 1 ? "s" : ""}`);

      bar.appendChild(
        el("span", {}, [
          el("strong", { text: a.name || "Overworld Screen" }),
          a.region && a.region !== a.name ? document.createTextNode(` (${a.region})`) : null,
          parts.length ? document.createTextNode(` · ${parts.join(", ")}`) : null,
        ])
      );
      if (showCoords) {
        bar.appendChild(el("code", { text: `${a.world} · Map 0x${a.id}` }));
      }
      return;
    }

    bar.textContent = "";
  }

  function focusStopOnMap(beat, stopIdx) {
    const stops = beat.route_stops || [];
    const st = stops[stopIdx];
    if (!st) return;

    const targetWorld = st.world || beat.route_world || "kalyxo";
    mapView.world = targetWorld;
    mapView.focusedBeatId = beat.id;
    mapView.selectedStop = { beatId: beat.id, stopIdx };
    mapView.selectedMarker = null;
    mapView.selectedArea = DATA.map.areas.find((a) => a.id === st.map) || null;

    if (!state.layers.includes("route")) {
      state.layers = ["route", ...state.layers];
    }
    state.revealedBeats[beat.id] = Math.max(state.revealedBeats[beat.id] || 0, 2);
    state.revealedWorlds[targetWorld] = true;
    saveState();
    renderWalkthrough();
    renderMap();

    const vp = document.getElementById("map-viewport");
    vp.scrollIntoView({ behavior: "smooth", block: "nearest" });
    const rect = vp.getBoundingClientRect();
    if (!rect.width || !rect.height) {
      fitMapToView();
      return;
    }
    const targetZ = Math.max(0.35, Math.min(0.72, Math.min(rect.width, rect.height) / 1000));
    mapView.z = targetZ;
    mapView.tx = rect.width / 2 - st.x * mapView.z;
    mapView.ty = rect.height / 2 - st.y * mapView.z;
    applyMapTransform();
  }

  function focusBeatOnMap(beat, overrideWorld) {
    const firstStopWorld = beat.route_stops && beat.route_stops[0] && beat.route_stops[0].world;
    const targetWorld = overrideWorld || beat.route_world || firstStopWorld || "kalyxo";
    mapView.world = targetWorld;
    mapView.focusedBeatId = beat.id;
    mapView.selectedStop = null;
    mapView.selectedMarker = null;
    mapView.selectedArea = null;

    if (!state.layers.includes("route")) {
      state.layers = ["route", ...state.layers];
    }
    state.revealedBeats[beat.id] = Math.max(state.revealedBeats[beat.id] || 0, 2);
    state.revealedWorlds[targetWorld] = true;
    saveState();
    renderWalkthrough();
    renderMap();

    const S = DATA.map.screen || 512;
    const pts = (beat.route_stops || [])
      .map((st) => {
        if (targetWorld === "island") {
          if (st.world === "kalyxo") return { x: st.x, y: st.y };
          if (st.world === "special") return { x: 8 * S + st.x, y: st.y };
          return null;
        }
        return st.world === targetWorld ? { x: st.x, y: st.y } : null;
      })
      .filter(Boolean);

    const vp = document.getElementById("map-viewport");
    vp.scrollIntoView({ behavior: "smooth", block: "nearest" });
    if (!pts.length) {
      fitMapToView();
      return;
    }
    const rect = vp.getBoundingClientRect();
    if (!rect.width || !rect.height) {
      fitMapToView();
      return;
    }
    const xs = pts.map((p) => p.x);
    const ys = pts.map((p) => p.y);
    const pad = 650;
    const minX = Math.min(...xs) - pad;
    const maxX = Math.max(...xs) + pad;
    const minY = Math.min(...ys) - pad;
    const maxY = Math.max(...ys) + pad;
    const scale = Math.min(rect.width / Math.max(1, maxX - minX), rect.height / Math.max(1, maxY - minY));
    mapView.z = Math.max(0.12, Math.min(0.65, scale));
    mapView.tx = rect.width / 2 - ((minX + maxX) / 2) * mapView.z;
    mapView.ty = rect.height / 2 - ((minY + maxY) / 2) * mapView.z;
    applyMapTransform();
  }

  function renderWorldPrompt(activeWorlds) {
    const promptEl = document.getElementById("world-prompt");
    if (!promptEl) return;
    promptEl.innerHTML = "";

    let beat = null;
    if (mapView.focusedBeatId) {
      const candidate = DATA.beats.find((b) => b.id === mapView.focusedBeatId);
      if (
        candidate &&
        (!state.shieldOn ||
          candidate.index <= state.progress ||
          Boolean(state.peekedBeats[candidate.id]))
      ) {
        beat = candidate;
      }
    }
    if (!beat) beat = DATA.beats[state.progress];
    if (!beat || !beat.route_stops || beat.route_stops.length < 2) {
      promptEl.classList.add("hidden");
      return;
    }

    const visibleWorldIds = new Set(activeWorlds.map((w) => w.id));
    const stopsByWorld = new Map();
    beat.route_stops.forEach((st, sIdx) => {
      if (!stopsByWorld.has(st.world)) stopsByWorld.set(st.world, []);
      stopsByWorld.get(st.world).push({
        stopIdx: sIdx,
        badge: getStopBadge(beat.index, sIdx, beat.route_stops.length),
      });
    });

    if (stopsByWorld.size < 2) {
      promptEl.classList.add("hidden");
      return;
    }

    const otherWorlds = [];
    for (const [wid, list] of stopsByWorld.entries()) {
      if (!visibleWorldIds.has(wid)) {
        otherWorlds.push({ wid, list });
      }
    }
    if (!otherWorlds.length) {
      promptEl.classList.add("hidden");
      return;
    }

    const inViewIndices = beat.route_stops
      .map((st, sIdx) => (visibleWorldIds.has(st.world) ? sIdx : -1))
      .filter((i) => i >= 0);

    let msgNode;
    if (otherWorlds.length === 1) {
      const ow = otherWorlds[0];
      const wName = getWorldShortLabel(ow.wid);
      const summary = formatStopSummary(ow.list);
      const otherFirst = ow.list[0].stopIdx;
      const otherLast = ow.list[ow.list.length - 1].stopIdx;
      let verb = "also visits";
      if (inViewIndices.length) {
        if (otherFirst > inViewIndices[inViewIndices.length - 1]) verb = "continues in";
        else if (otherLast < inViewIndices[0]) verb = "starts in";
      }
      msgNode = el("span", { className: "g-world-prompt-text" }, [
        el("strong", { text: `Ch. ${beat.index + 1}` }),
        document.createTextNode(` ${verb} ${wName} (${summary}).`),
      ]);
    } else {
      const parts = otherWorlds.map(
        (ow) => `${getWorldShortLabel(ow.wid)} (${formatStopSummary(ow.list)})`
      );
      msgNode = el("span", { className: "g-world-prompt-text" }, [
        el("strong", { text: `Ch. ${beat.index + 1}` }),
        document.createTextNode(` also visits ${parts.join(" & ")}.`),
      ]);
    }

    const btnRow = el(
      "div",
      { className: "g-world-prompt-actions" },
      otherWorlds.map((ow) =>
        el("button", {
          type: "button",
          className: "g-btn",
          text: `Switch to ${getWorldShortLabel(ow.wid)} →`,
          onClick: () => focusBeatOnMap(beat, ow.wid),
        })
      )
    );

    promptEl.appendChild(msgNode);
    promptEl.appendChild(btnRow);
    promptEl.classList.remove("hidden");
  }

  function renderMapControls() {
    const wtabs = document.getElementById("world-tabs");
    wtabs.innerHTML = "";
    DATA.map.worlds.forEach((w) => {
      const unlocked = isWorldUnlocked(w);
      wtabs.appendChild(
        el("button", {
          type: "button",
          className: `g-world-tab${mapView.world === w.id ? " active" : ""}`,
          text: w.label + (!unlocked ? " (hidden)" : ""),
          onClick: () => {
            mapView.world = w.id;
            mapView.selectedArea = null;
            mapView.selectedMarker = null;
            mapView.selectedStop = null;
            renderMap();
            fitMapToView();
          },
        })
      );
    });

    const lbar = document.getElementById("map-layers");
    lbar.innerHTML = "";
    lbar.appendChild(el("span", { text: "Overlays:" }));
    LAYER_DEFS.forEach((ld) => {
      const on = state.layers.includes(ld.id);
      lbar.appendChild(
        el("label", { className: "g-check" }, [
          el("input", {
            type: "checkbox",
            checked: on,
            onChange: (ev) => {
              if (ld.id === "route") state._routeToggled = true;
              if (ev.target.checked) state.layers = [...state.layers, ld.id];
              else state.layers = state.layers.filter((x) => x !== ld.id);
              saveState();
              renderMap();
            },
          }),
          el("span", { text: ld.label }),
        ])
      );
    });

    if (state.layers.includes("route")) {
      const hasUpcoming =
        !state.shieldOn ||
        DATA.beats.some((b, idx) => idx > state.progress && Boolean(state.peekedBeats[b.id]));
      const legendItems = [
        el("span", { className: "g-legend-item" }, [
          el("span", { className: "g-legend-dot is-done", "aria-hidden": "true" }),
          document.createTextNode("Done"),
        ]),
        el("span", { className: "g-legend-item" }, [
          el("span", { className: "g-legend-dot is-current", "aria-hidden": "true" }),
          document.createTextNode("Current"),
        ]),
      ];
      if (hasUpcoming) {
        legendItems.push(
          el("span", { className: "g-legend-item" }, [
            el("span", { className: "g-legend-dot is-upcoming", "aria-hidden": "true" }),
            document.createTextNode("Upcoming"),
          ])
        );
      }
      lbar.appendChild(el("span", { className: "g-map-legend" }, legendItems));
    }
  }

  function renderMap() {
    renderMapControls();
    const worldObj = DATA.map.worlds.find((w) => w.id === mapView.world) || DATA.map.worlds[0];
    const unlocked = isWorldUnlocked(worldObj);
    const S = DATA.map.screen || 512;
    const stage = document.getElementById("map-stage");
    const veil = document.getElementById("map-veil");
    stage.innerHTML = "";

    const b = getWorldBounds(mapView.world);
    stage.style.width = `${b.w}px`;
    stage.style.height = `${b.h}px`;
    stage.classList.toggle("blurred", !unlocked);

    if (!unlocked) {
      veil.classList.remove("hidden");
      document.getElementById("veil-title").textContent = worldObj.label;
      const ub = DATA.beats[worldObj.unlock_beat];
      document.getElementById("veil-desc").textContent = ub
        ? `Opens around Chapter ${worldObj.unlock_beat + 1} (${ub.act_label}).`
        : "Hidden by your spoiler filter.";
    } else {
      veil.classList.add("hidden");
    }

    const activeWorlds =
      mapView.world === "island"
        ? [
            { id: "kalyxo", ox: 0, oy: 0 },
            { id: "special", ox: 8 * S, oy: 0 },
          ]
        : [{ id: mapView.world, ox: 0, oy: 0 }];

    const showLabels = state.layers.includes("labels");
    const showCoords = state.layers.includes("coords");
    const v = document.getElementById("guide-app")?.dataset.v || "";

    activeWorlds.forEach(({ id: wid, ox, oy }) => {
      DATA.map.areas
        .filter((a) => a.world === wid)
        .forEach((a) => {
          const left = ox + a.col * S;
          const top = oy + a.row * S;
          const width = a.w * S;
          const height = a.h * S;

          stage.appendChild(
            el("img", {
              src: v ? `${a.img}?v=${encodeURIComponent(v)}` : a.img,
              alt: a.name || `Map ${a.id}`,
              loading: "lazy",
              draggable: "false",
              className:
                "ow-tile" +
                (mapView.selectedArea && mapView.selectedArea.id === a.id ? " selected" : ""),
              style: `left:${left}px;top:${top}px;width:${width}px;height:${height}px;`,
              onClick: (ev) => {
                if (mapView.moved) return;
                ev.stopPropagation();
                mapView.selectedMarker = null;
                mapView.selectedStop = null;
                mapView.selectedArea = a;
                renderMap();
              },
            })
          );

          if (showLabels && a.name) {
            stage.appendChild(
              el("div", {
                className: "ow-label",
                text: a.name,
                style: `left:${left + width / 2}px;top:${top + height / 2}px;`,
              })
            );
          }
          if (showCoords) {
            stage.appendChild(
              el("div", {
                className: "ow-coord",
                text: `0x${a.id}`,
                style: `left:${left + 12}px;top:${top + 12}px;`,
              })
            );
          }
        });

      const activePins = new Set(
        state.layers.filter((l) => ["entrance", "heart", "secret", "hole", "warp"].includes(l))
      );
      if (activePins.size) {
        const colorBy = Object.fromEntries(LAYER_DEFS.map((d) => [d.id, d.color]));
        DATA.map.markers.forEach((m) => {
          if (m.world !== wid || !activePins.has(m.layer)) return;
          stage.appendChild(
            el("button", {
              type: "button",
              className: "map-marker",
              title: m.label,
              style: `left:${ox + m.x}px;top:${oy + m.y}px;--marker-color:${colorBy[m.layer] || "#d1a866"};`,
              onClick: (ev) => {
                if (mapView.moved) return;
                ev.stopPropagation();
                mapView.selectedMarker = m;
                mapView.selectedStop = null;
                mapView.selectedArea = DATA.map.areas.find((a) => a.id === m.map) || null;
                renderMapStatus();
              },
            })
          );
        });
      }
    });

    if (mapView.world === "island") {
      stage.appendChild(
        el("div", {
          className: "world-seam",
          style: `left:${8 * S - 3}px;top:0;height:${8 * S}px;`,
        })
      );
    }

    // Draw spoiler-safe intended route path + numbered stops
    if (unlocked && state.layers.includes("route")) {
      const offsetOf = Object.fromEntries(activeWorlds.map((w) => [w.id, { ox: w.ox, oy: w.oy }]));
      const visibleStops = [];
      DATA.beats.forEach((beat, idx) => {
        const beatAllowed =
          !state.shieldOn ||
          idx <= state.progress ||
          Boolean(state.peekedBeats[beat.id]);
        if (!beatAllowed) return;
        const beatRevealed =
          !state.shieldOn ||
          idx < state.progress ||
          (state.revealedBeats[beat.id] || 0) >= 2 ||
          Boolean(state.peekedBeats[beat.id]);
        const allStops = beat.route_stops || [];
        allStops.forEach((st, sIdx) => {
          const off = offsetOf[st.world];
          if (!off) return;
          const badge = getStopBadge(idx, sIdx, allStops.length);
          const stopState =
            idx === state.progress ? "current" : idx < state.progress ? "done" : "upcoming";
          visibleStops.push({
            beat,
            idx,
            stopIdx: sIdx,
            badge,
            stopState,
            showLabel: beatRevealed,
            label: st.label,
            map: st.map,
            sx: off.ox + st.x,
            sy: off.oy + st.y,
          });
        });
      });

      if (visibleStops.length >= 2) {
        const svgNS = "http://www.w3.org/2000/svg";
        const svg = document.createElementNS(svgNS, "svg");
        svg.setAttribute("class", "route-svg");
        svg.setAttribute("width", String(b.w));
        svg.setAttribute("height", String(b.h));
        svg.setAttribute("viewBox", `0 0 ${b.w} ${b.h}`);

        const segStyle = {
          done: { stroke: "#86ad73", width: "10", dash: "16 14", opacity: "0.55" },
          upcoming: { stroke: "#9e927f", width: "10", dash: "12 18", opacity: "0.5" },
          current: { stroke: "#f2c97d", width: "16", dash: "28 16", opacity: "0.95" },
        };
        const segOrder = ["done", "upcoming", "current"];
        const segBuckets = { done: [], upcoming: [], current: [] };

        for (let i = 1; i < visibleStops.length; i++) {
          const a = visibleStops[i - 1];
          const c = visibleStops[i];
          const bucket =
            a.stopState === "current" && c.stopState === "current"
              ? "current"
              : c.stopState === "done"
              ? "done"
              : c.stopState === "current"
              ? "current"
              : "upcoming";
          segBuckets[bucket].push([a, c]);
        }

        segOrder.forEach((key) => {
          const st = segStyle[key];
          segBuckets[key].forEach(([a, c]) => {
            const line = document.createElementNS(svgNS, "line");
            line.setAttribute("x1", String(a.sx));
            line.setAttribute("y1", String(a.sy));
            line.setAttribute("x2", String(c.sx));
            line.setAttribute("y2", String(c.sy));
            line.setAttribute("stroke", st.stroke);
            line.setAttribute("stroke-width", st.width);
            line.setAttribute("stroke-dasharray", st.dash);
            line.setAttribute("stroke-linecap", "round");
            line.setAttribute("opacity", st.opacity);
            svg.appendChild(line);
          });
        });

        stage.appendChild(svg);
      }

      visibleStops.forEach((p) => {
        const isSelected =
          mapView.selectedStop &&
          mapView.selectedStop.beatId === p.beat.id &&
          mapView.selectedStop.stopIdx === p.stopIdx;
        const stateClass = ` is-${p.stopState}${isSelected ? " is-selected" : ""}`;
        const pin = el("button", {
          type: "button",
          className: `route-pin${stateClass}`,
          text: p.badge,
          title: p.showLabel ? `${p.badge} ${p.label}` : `Chapter ${p.idx + 1}`,
          style: `left:${p.sx}px;top:${p.sy}px;`,
          onClick: (ev) => {
            if (mapView.moved) return;
            ev.stopPropagation();
            mapView.focusedBeatId = p.beat.id;
            mapView.selectedStop = { beatId: p.beat.id, stopIdx: p.stopIdx };
            mapView.selectedMarker = null;
            mapView.selectedArea = DATA.map.areas.find((a) => a.id === p.map) || null;
            renderWalkthrough();
            renderMap();
            const target = document.getElementById(`chapter-${p.beat.id}`);
            if (target) target.scrollIntoView({ behavior: "smooth", block: "center" });
          },
        });
        stage.appendChild(pin);
        if (p.showLabel) {
          stage.appendChild(
            el("div", {
              className: `route-pin-label${stateClass}`,
              text: `${p.badge} ${p.label}`,
              style: `left:${p.sx}px;top:${p.sy}px;`,
            })
          );
        }
      });
    }

    renderWorldPrompt(activeWorlds);
    renderMapStatus();
  }

  function setupMapInteractions() {
    const vp = document.getElementById("map-viewport");
    vp.addEventListener("pointerdown", (ev) => {
      if (ev.target.closest(".g-map-veil")) return;
      mapView.dragging = true;
      mapView.moved = false;
      mapView.startX = ev.clientX - mapView.tx;
      mapView.startY = ev.clientY - mapView.ty;
      vp.classList.add("dragging");
      vp.setPointerCapture(ev.pointerId);
    });
    vp.addEventListener("pointermove", (ev) => {
      if (!mapView.dragging) return;
      const nx = ev.clientX - mapView.startX;
      const ny = ev.clientY - mapView.startY;
      if (Math.hypot(nx - mapView.tx, ny - mapView.ty) > 4) mapView.moved = true;
      mapView.tx = nx;
      mapView.ty = ny;
      applyMapTransform();
    });
    const endDrag = () => {
      mapView.dragging = false;
      vp.classList.remove("dragging");
      setTimeout(() => {
        mapView.moved = false;
      }, 20);
    };
    vp.addEventListener("pointerup", endDrag);
    vp.addEventListener("pointercancel", endDrag);

    vp.addEventListener(
      "wheel",
      (ev) => {
        ev.preventDefault();
        const rect = vp.getBoundingClientRect();
        const cx = ev.clientX - rect.left;
        const cy = ev.clientY - rect.top;
        const factor = ev.deltaY < 0 ? 1.18 : 1 / 1.18;
        const nextZ = Math.max(0.05, Math.min(2.2, mapView.z * factor));
        const ratio = nextZ / mapView.z;
        mapView.tx = cx - (cx - mapView.tx) * ratio;
        mapView.ty = cy - (cy - mapView.ty) * ratio;
        mapView.z = nextZ;
        applyMapTransform();
      },
      { passive: false }
    );

    const zoomBy = (factor) => {
      const rect = vp.getBoundingClientRect();
      const cx = rect.width / 2;
      const cy = rect.height / 2;
      const nextZ = Math.max(0.05, Math.min(2.2, mapView.z * factor));
      const ratio = nextZ / mapView.z;
      mapView.tx = cx - (cx - mapView.tx) * ratio;
      mapView.ty = cy - (cy - mapView.ty) * ratio;
      mapView.z = nextZ;
      applyMapTransform();
    };
    document.getElementById("zoom-in").addEventListener("click", () => zoomBy(1.3));
    document.getElementById("zoom-out").addEventListener("click", () => zoomBy(1 / 1.3));
    document.getElementById("zoom-fit").addEventListener("click", fitMapToView);

    document.getElementById("veil-reveal-btn").addEventListener("click", () => {
      state.revealedWorlds[mapView.world] = true;
      saveState();
      renderMap();
    });
  }

  // ---------- Items Checklist ----------
  function renderItems() {
    const fbar = document.getElementById("kind-filters");
    fbar.innerHTML = "";
    KIND_FILTERS.forEach((kf) => {
      fbar.appendChild(
        el("button", {
          type: "button",
          className: `g-filter-link${state.kindFilter === kf.id ? " active" : ""}`,
          text: kf.label,
          onClick: () => {
            state.kindFilter = kf.id;
            saveState();
            renderItems();
          },
        })
      );
    });

    document.getElementById("show-future-names").checked = Boolean(state.showFutureNames);

    const q = (state.search || "").trim().toLowerCase();
    const beatById = Object.fromEntries(DATA.beats.map((b) => [b.id, b]));
    const filtered = DATA.entries.filter((e) => {
      if (state.kindFilter !== "all" && e.kind !== state.kindFilter) return false;
      if (!q) return true;
      const b = beatById[e.beat] || {};
      return `${e.name} ${e.kind_label} ${b.safe_title || ""} ${b.act_label || ""}`
        .toLowerCase()
        .includes(q);
    });

    const foundCount = DATA.entries.filter((e) => state.foundItems[e.id]).length;
    document.getElementById("items-stats").textContent =
      `${filtered.length} shown · ${foundCount} of ${DATA.entries.length} checked off`;

    const list = document.getElementById("items-list");
    list.innerHTML = "";

    filtered.forEach((item) => {
      const b = beatById[item.beat] || {};
      const unlocked = isBeatUnlocked(item.beat_index);
      const found = Boolean(state.foundItems[item.id]);
      const peeked = Boolean(state.peekedItems[item.id]);
      const showName =
        !state.shieldOn || unlocked || peeked || found || state.showFutureNames || Boolean(q);
      const curTier = state.revealedItems[item.id] || 0;

      const row = el("div", {
        className:
          "g-item-row" +
          (found ? " is-found" : "") +
          (!showName ? " is-masked" : ""),
      });

      const iconNode =
        showName && item.icon && DATA.icons[item.icon]
          ? el("img", { src: DATA.icons[item.icon], alt: "", className: "g-item-icon" })
          : el("span", { className: "g-item-icon-blank" });

      const nameWrap = el("span", { className: "g-item-name" }, [
        document.createTextNode(showName ? item.name : `Hidden ${item.kind_label}`),
        showName && item.beta_wip ? el("span", { className: "g-wip", text: "(beta WIP)" }) : null,
      ]);

      const actions = [];
      if (!showName) {
        actions.push(
          el("button", {
            type: "button",
            className: "g-link-btn",
            text: "Reveal",
            onClick: () => {
              state.peekedItems[item.id] = true;
              saveState();
              renderItems();
            },
          })
        );
      } else if (state.shieldOn) {
        const maxT = item.detail ? 2 : 1;
        const nextLabel =
          curTier === 0 ? "Location" : curTier === 1 && maxT === 2 ? "Notes" : "Hide";
        actions.push(
          el("button", {
            type: "button",
            className: "g-link-btn",
            text: nextLabel,
            onClick: () => {
              state.revealedItems[item.id] = curTier >= maxT ? 0 : curTier + 1;
              saveState();
              renderItems();
            },
          })
        );
      }

      row.appendChild(
        el("div", { className: "g-item-main" }, [
          el("input", {
            type: "checkbox",
            checked: found,
            "aria-label": `Mark ${item.name} found`,
            onChange: (ev) => {
              state.foundItems[item.id] = ev.target.checked;
              saveState();
              renderItems();
              renderWalkthrough();
            },
          }),
          iconNode,
          nameWrap,
          el("span", {
            className: "g-item-chapter",
            text:
              item.kind === "required" || item.kind === "song"
                ? `Ch. ${item.beat_index + 1} (${b.act_label || "Act " + item.act})`
                : `Optional (${b.act_label || "Act " + item.act})`,
          }),
          el("span", { className: "g-item-kind", text: item.kind_label }),
          el("div", { className: "g-item-actions" }, actions),
        ])
      );

      if (showName && (!state.shieldOn || curTier >= 1)) {
        const drawer = el("div", { className: "g-item-drawer" });
        if (item.location) {
          drawer.appendChild(
            el("div", {}, [
              el("span", { className: "g-hint-label", text: "Location:" }),
              document.createTextNode(item.location),
            ])
          );
        }
        if (item.detail && (!state.shieldOn || curTier >= 2)) {
          drawer.appendChild(
            el("div", {}, [
              el("span", { className: "g-hint-label", text: "Notes:" }),
              document.createTextNode(item.detail),
            ])
          );
        }
        if (drawer.childNodes.length) row.appendChild(drawer);
      }

      list.appendChild(row);
    });
  }

  // ---------- Tabs & Boot ----------
  function switchTab(tabId) {
    state.tab = tabId;
    saveState();
    document.querySelectorAll(".g-tab").forEach((b) => {
      const active = b.dataset.tab === tabId;
      b.classList.toggle("active", active);
      b.setAttribute("aria-selected", String(active));
    });
    document.querySelectorAll(".g-panel").forEach((p) => {
      const active = p.id === `panel-${tabId}`;
      p.classList.toggle("active", active);
      p.hidden = !active;
    });
    if (tabId === "walkthrough") {
      renderMap();
      requestAnimationFrame(fitMapToView);
    }
  }

  function renderAll() {
    renderControls();
    renderWalkthrough();
    renderItems();
    if (state.tab === "walkthrough") renderMap();
  }

  async function init() {
    try {
      const v = document.getElementById("guide-app")?.dataset.v || "";
      const url = v ? `guide-data.json?v=${encodeURIComponent(v)}` : "guide-data.json";
      const resp = await fetch(url, { cache: "no-cache" });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      DATA = await resp.json();
    } catch (err) {
      const banner = document.getElementById("load-error");
      banner.textContent = `Could not load guide data (${err.message}).`;
      banner.classList.remove("hidden");
      return;
    }

    document.getElementById("sync-meta").textContent =
      `Synced ${DATA.generated_at} · ${DATA.beats.length} chapters · ${DATA.entries.length} items`;

    document.getElementById("progress-select").addEventListener("change", (ev) => {
      state.progress = Number(ev.target.value) || 0;
      mapView.focusedBeatId = null;
      mapView.selectedStop = null;
      saveState();
      renderAll();
    });
    document.getElementById("show-all-spoilers").addEventListener("change", (ev) => {
      state.shieldOn = !ev.target.checked;
      saveState();
      renderAll();
    });
    document.getElementById("reset-progress").addEventListener("click", () => {
      if (!confirm("Reset saved chapter progress, checked items, and revealed hints?")) return;
      Object.assign(state, defaultState());
      mapView.focusedBeatId = null;
      mapView.selectedStop = null;
      mapView.selectedArea = null;
      mapView.selectedMarker = null;
      saveState();
      document.getElementById("item-search").value = "";
      renderAll();
      switchTab("walkthrough");
    });

    document.querySelectorAll(".g-tab").forEach((btn) => {
      btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    });

    const searchInput = document.getElementById("item-search");
    searchInput.value = state.search || "";
    searchInput.addEventListener("input", (ev) => {
      state.search = ev.target.value;
      saveState();
      renderItems();
    });

    document.getElementById("show-future-names").addEventListener("change", (ev) => {
      state.showFutureNames = ev.target.checked;
      saveState();
      renderItems();
    });

    setupMapInteractions();
    renderAll();
    switchTab(state.tab || "walkthrough");
  }

  document.addEventListener("DOMContentLoaded", init);
})();
