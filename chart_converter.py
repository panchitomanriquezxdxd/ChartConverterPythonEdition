#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Chart Converter (versión Python) — portado de panchitomanriquezxdxd/ChartConverter

Funciona en PC (Windows / Linux / macOS) y en Pydroid 3 (Android).
Solo usa la librería estándar de Python: no hace falta instalar nada con pip.
Opcional: «pip install customtkinter» da una ventana más bonita (si falla, usa tkinter normal).

  Normal : Psych (0.6.3 / 0.7.3 / 1.0.4) / P Slice / Kade / Codename /
           Funkin Maker Mobile (.FNMM)  ->  V Slice
  Inversa: V Slice  ->  Psych (psych_v1 / legacy) / Kade / Codename

Uso:
  python chart_converter.py                       (abre la interfaz gráfica; si no hay tkinter, pasa a consola)
  python chart_converter.py gui --simple          (fuerza el tkinter normal, sin customtkinter)
  python chart_converter.py consola               (modo interactivo por consola)
  python chart_converter.py normal  -m psych104 cancion-hard.json cancion-easy.json
  python chart_converter.py normal  -m funkinmaker cancion.fnmm
  python chart_converter.py inversa -m psych_v1 cancion-chart.json cancion-metadata.json
  python chart_converter.py inversa -m codename cancion.fnfc

Modos normales : psych, psych063, kade, psych073, psych104, pslice, codename, funkinmaker
Modos inversos : psych_v1, legacy, kade, codename
"""
import argparse
import glob
import json
import math
import os
import re
import sys
import unicodedata
import zipfile

GENERATED_BY = "Chart Converter - Panchito & Deiby"
KNOWN_DIFFS = ["easy", "normal", "hard", "erect", "nightmare"]
DEFAULT_RATINGS = {"easy": 3, "normal": 5, "hard": 6, "erect": 7, "nightmare": 8}
FNMM_DEFAULT_SPEED = 2.5
NAN = float("nan")

FORWARD_LABELS = {
    "psych": "Psych Engine",
    "psych063": "Psych 0.6.3 (Legacy)",
    "kade": "Kade Engine",
    "psych073": "Psych 0.7.3 (psych_v1)",
    "psych104": "Psych 1.0.4 (psych_v1)",
    "pslice": "P Slice",
    "codename": "Codename Engine",
    "funkinmaker": "Funkin Maker Mobile (.FNMM)",
}
INVERSE_LABELS = {
    "psych_v1": "Psych 0.7+ / 1.0 / P Slice",
    "legacy": "Psych 0.6.3 (Legacy)",
    "kade": "Kade Engine",
    "codename": "Codename Engine",
}
INVERSE_SUFFIX = {"psych_v1": "Psych", "legacy": "Psych063", "kade": "Kade", "codename": "Codename"}


class ConvertError(Exception):
    pass


# ----------------------------------------------------------------- utilidades
def js_round(x):
    """Math.round de JavaScript (redondea .5 hacia arriba), no el redondeo bancario de Python."""
    return math.floor(x + 0.5)


def round3(x):
    return js_round(x * 1000) / 1000


def round4(x):
    return js_round(x * 10000) / 10000


_FLOAT_RE = re.compile(r"^\s*([+-]?(?:\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?))")
_INT_RE = re.compile(r"^\s*([+-]?\d+)")


def parse_float(v):
    if v is None or isinstance(v, bool):
        return NAN
    if isinstance(v, (int, float)):
        return float(v)
    m = _FLOAT_RE.match(str(v))
    return float(m.group(1)) if m else NAN


def parse_int(v):
    if v is None or isinstance(v, bool):
        return NAN
    if isinstance(v, (int, float)):
        return int(v) if math.isfinite(v) else NAN
    m = _INT_RE.match(str(v))
    return int(m.group(1)) if m else NAN


def to_num(v, fallback):
    n = parse_float(v)
    return n if math.isfinite(n) else fallback


def finite(x):
    return isinstance(x, (int, float)) and math.isfinite(x)


def js_str(v):
    """String(v) de JavaScript para valores que vienen de un JSON."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        if v.is_integer() and abs(v) < 1e15:
            return str(int(v))
        return repr(v)
    return str(v)


def at(lst, i, default=None):
    return lst[i] if isinstance(lst, (list, tuple)) and 0 <= i < len(lst) else default


def g(obj, key, default=None):
    return obj.get(key, default) if isinstance(obj, dict) else default


def clean(o):
    """Deja los números como los escribe JavaScript (1 y no 1.0) y NaN como null."""
    if isinstance(o, float):
        if not math.isfinite(o):
            return None
        if o.is_integer() and abs(o) < 1e15:
            return int(o)
        return o
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    return o


def dump_json(o):
    return json.dumps(clean(o), indent=2, ensure_ascii=False)


def jkey(o):
    return json.dumps(clean(o), separators=(",", ":"), ensure_ascii=False, sort_keys=True)


def parse_json(data):
    if isinstance(data, bytes):
        data = data.decode("utf-8-sig")
    return json.loads(data.lstrip("﻿"))


def slug(s, fallback="song"):
    s = "" if s is None else str(s)
    s = unicodedata.normalize("NFD", s)
    s = re.sub(r"[̀-ͯ]", "", s).lower().strip()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = re.sub(r"(^-+|-+$)", "", s)
    return s or fallback or "song"


def base_name(name):
    b = re.split(r"[\\/]", str(name or ""))[-1]
    return re.sub(r"\.[^.]+$", "", b)


def strip_file_noise(name):
    """Quita '(1)', '- copy', '-chart', '-metadata' y '-2' del nombre (como hace la versión web)."""
    b = str(name or "").lower().strip()
    while True:
        prev = b
        b = re.sub(r"\s*\(\d+\)$", "", b)
        b = re.sub(r"[-_ .]+(copy|copia|copie|cópia|kopie)(\s*\d+)?$", "", b)
        b = re.sub(r"[-_ .]+(chart|metadata)$", "", b)
        b = re.sub(r"([-_ .](?:easy|normal|hard|erect|nightmare))[-_ ]\d+$", r"\1", b)
        b = b.strip()
        if b == prev:
            return b


def get_diff(name):
    lower = strip_file_noise(base_name(name))
    for d in KNOWN_DIFFS:
        if lower == d:
            return d
        for m in re.finditer(r"[-_ .]", lower):
            if lower[m.start() + 1:] == d:
                return d
    return "normal"


def song_key_from_file(name):
    b = strip_file_noise(base_name(name))
    while True:
        m = re.match(r"^(.+?)[-_ .](chart|metadata|easy|normal|hard|erect|nightmare)$", b)
        if not m:
            return b
        b = m.group(1)


# ------------------------------------------------- eventos de Psych (chart y events.json)
class PsychEventCollector:
    """Acumula eventos 'crudos' y los convierte al final (necesitan el BPM / la cámara de cada sección)."""

    def __init__(self):
        self.raw = []

    def add(self, name, v1, t, v2=None):
        if finite(t):
            self.raw.append({"name": name, "v1": v1, "v2": v2, "t": t})

    @staticmethod
    def _to_zoom(key, value):
        zoom = 1 + to_num(value, 0.015) if key == "addcamerazoom" else to_num(value, 1)
        return {"ease": "expoInOut", "duration": 4, "mode": "stage", "zoom": round4(zoom)}

    def build(self, bpm_at=None):
        bpm_at = bpm_at or (lambda t: 100)
        events = []
        follow_pos = []
        skipped = {}

        def s(v):
            return js_str(v).strip()

        def play(t, target, anim):
            events.append({"t": t, "e": "PlayAnimation", "v": {"target": target, "anim": anim, "force": True}})

        for ev in self.raw:
            name, v1, v2, t = ev["name"], ev["v1"], ev["v2"], ev["t"]
            key = re.sub(r"[^a-z]", "", s(name).lower())
            s1, s2 = s(v1), s(v2)
            if key == "focuscamera":
                c = parse_int(v1)
                events.append({"t": t, "e": "FocusCamera", "v": {"char": 0 if c == 0 else (2 if c == 2 else 1)}})
            elif key == "camerafollowpos":
                x, y = parse_float(s1), parse_float(s2)
                if math.isnan(x) and math.isnan(y):
                    follow_pos.append({"t": t, "reset": True})
                else:
                    follow_pos.append({"t": t, "x": 0 if math.isnan(x) else x, "y": 0 if math.isnan(y) else y})
            elif key == "hey":
                who = s1.lower()
                bf_only = who in ("bf", "boyfriend", "0")
                gf_only = who in ("gf", "girlfriend", "1")
                if not gf_only:
                    play(t, "boyfriend", "hey")
                if not bf_only:
                    play(t, "girlfriend", "cheer")
            elif key == "playanimation":
                who = s2.lower()
                target = "dad"
                if who in ("bf", "boyfriend"):
                    target = "boyfriend"
                elif who in ("gf", "girlfriend"):
                    target = "girlfriend"
                elif parse_int(who) == 1:
                    target = "boyfriend"
                elif parse_int(who) == 2:
                    target = "girlfriend"
                if s1:
                    play(t, target, s1)
                else:
                    skipped["Play Animation"] = skipped.get("Play Animation", 0) + 1
            elif key == "changescrollspeed":
                mult = parse_float(s1)
                if not math.isfinite(mult):
                    mult = 1
                sec = parse_float(s2)
                if not math.isfinite(sec) or sec < 0:
                    sec = 0
                v = {"scroll": round4(mult), "duration": 0, "ease": "INSTANT", "absolute": False, "strumline": "both"}
                if sec > 0:
                    v["duration"] = round4(sec * bpm_at(t) / 15)
                    v["ease"] = "linear"
                events.append({"t": t, "e": "ScrollSpeed", "v": v})
            elif "zoom" in key:
                events.append({"t": t, "e": "ZoomCamera", "v": self._to_zoom(key, v1)})
            elif key:
                n = js_str(name)
                skipped[n] = skipped.get(n, 0) + 1
        return events, follow_pos, skipped


def collect_psych_event_groups(lst, add):
    """Formato de Psych: [[tiempo, [[nombre, v1, v2], ...]], ...]"""
    if not isinstance(lst, list):
        return
    for group in lst:
        if not isinstance(group, list):
            continue
        ev_time = to_num(at(group, 0), NAN)
        subs = at(group, 1)
        if isinstance(subs, list):
            for sub in subs:
                if isinstance(sub, list):
                    add(at(sub, 0), at(sub, 1), ev_time, at(sub, 2))


def resolve_camera_focus(follow_pos, section_focus, section_starts):
    """Camera Follow Pos deja la cámara fija; V-Slice lo expresa como FocusCamera char -1 (x, y)."""
    out = []
    intervals = []
    start = None
    for fp in sorted(follow_pos, key=lambda a: a["t"]):
        if fp.get("reset"):
            if start is None:
                continue
            intervals.append((start, fp["t"]))
            start = None
            nxt = next((s for s in section_starts if s["t"] >= fp["t"]), None)
            if nxt:
                out.append({"t": nxt["t"], "e": "FocusCamera", "v": {"char": nxt["char"]}})
        else:
            out.append({"t": fp["t"], "e": "FocusCamera", "v": {"char": -1, "x": round4(fp["x"]), "y": round4(fp["y"])}})
            if start is None:
                start = fp["t"]
    if start is not None:
        intervals.append((start, math.inf))
    for ev in section_focus:
        if not any(a <= ev["t"] <= b for a, b in intervals):
            out.append(ev)
    return out


def dedupe_events(lst):
    seen = set()
    out = []
    for ev in lst:
        k = "%s|%s|%s" % (jkey(ev["t"]), ev["e"], jkey(ev["v"]))
        if k in seen:
            continue
        seen.add(k)
        out.append(ev)
    return out


def skipped_events_warning(skipped):
    if not skipped:
        return None
    total = sum(skipped.values())
    names = ", ".join(list(skipped.keys())[:6]) + (", …" if len(skipped) > 6 else "")
    return "%d evento(s) sin equivalente en V-Slice se omitieron: %s" % (total, names)


def is_psych_events_file(name):
    b = strip_file_noise(base_name(name))
    return b == "events" or bool(re.search(r"[-_ ]events$", b))


def find_psych_event_list(raw):
    if isinstance(raw, list):
        return raw
    if not isinstance(raw, dict):
        return None
    song = raw.get("song") if isinstance(raw.get("song"), dict) else raw
    if isinstance(raw.get("events"), list):
        return raw["events"]
    return song.get("events") if isinstance(song.get("events"), list) else None


def looks_like_psych_events(raw):
    lst = find_psych_event_list(raw)
    if not lst:
        return False
    song = raw.get("song") if isinstance(raw, dict) and isinstance(raw.get("song"), dict) else raw
    sections = song.get("notes") if isinstance(song, dict) and isinstance(song.get("notes"), list) else []
    return not any(isinstance(s, dict) and isinstance(s.get("sectionNotes"), list) and s["sectionNotes"] for s in sections)


def read_psych_events_file(raw):
    if not isinstance(raw, (dict, list)):
        raise ConvertError("El archivo de eventos no tiene un formato válido.")
    return find_psych_event_list(raw) or []


# ----------------------------------------------------------------- PSYCH / KADE -> V SLICE
def convert_psych_to_vslice(raw, file_name=None, psych_mode="auto", extra_events=None):
    """psych_mode: auto | 063 (relativo) | 073 | 104 | absolute (P Slice)."""
    song = raw.get("song") if isinstance(raw, dict) and isinstance(raw.get("song"), dict) else raw
    if not isinstance(song, dict) or not isinstance(song.get("notes"), list):
        raise ConvertError("No se encontraron notas (song.notes). ¿Es un chart de Psych / Kade?")

    warnings = []
    fmt = re.sub(r"[^a-z0-9]", "", song["format"].lower()) if isinstance(song.get("format"), str) else ""
    declared_v1 = fmt.startswith("psychv1") and "convert" not in fmt
    is_v1 = psych_mode == "absolute" or (psych_mode in ("073", "104", "auto") and declared_v1)
    if not is_v1 and psych_mode in ("073", "104"):
        warnings.append("El chart no declara format 'psych_v1': se trató con carriles relativos a mustHitSection, como hace Psych.")
    needs_remap = not is_v1

    def remap_lane(lane, must_hit):
        r = lane % 8
        is_player = bool(must_hit) if r < 4 else not must_hit
        return (r % 4) + (0 if is_player else 4)

    collector = PsychEventCollector()
    section_focus = []
    section_starts = []

    def extract_inline(note):
        if len(note) < 2:
            return None
        n1 = note[1]
        if isinstance(n1, str) and not re.match(r"^\s*-?\d+(\.\d+)?\s*$", n1):
            return {"name": n1, "v1": at(note, 2), "v2": at(note, 3), "t": to_num(note[0], NAN)}
        if isinstance(n1, (int, float)) and not isinstance(n1, bool) and n1 < 0 and isinstance(at(note, 2), str):
            return {"name": note[2], "v1": at(note, 3), "v2": at(note, 4), "t": to_num(note[0], NAN)}
        return None

    collect_psych_event_groups(raw.get("events") if isinstance(raw, dict) and raw.get("events") else song.get("events"), collector.add)
    collect_psych_event_groups(extra_events, collector.add)

    base_bpm = to_num(song.get("bpm"), 100)
    if not base_bpm > 0:
        base_bpm = 100
    bpm = base_bpm
    notes_arr = []
    time_changes = [{"t": 0, "b": 0, "bpm": bpm, "n": 4, "d": 4, "bt": [4, 4, 4, 4]}]
    current_time = 0.0
    current_beat = 0.0
    last_focus = -1

    for sec in song["notes"]:
        if not isinstance(sec, dict):
            continue
        if sec.get("changeBPM") and to_num(sec.get("bpm"), 0) > 0:
            bpm = to_num(sec.get("bpm"), bpm)
            last = time_changes[-1]
            t = js_round(current_time)
            if last["t"] == t:
                last["bpm"] = bpm
                last["b"] = round4(current_beat)
            elif last["bpm"] != bpm:
                time_changes.append({"t": t, "b": round4(current_beat), "bpm": bpm, "n": 4, "d": 4, "bt": [4, 4, 4, 4]})

        focus_char = 2 if sec.get("gfSection") else (0 if sec.get("mustHitSection") else 1)
        section_starts.append({"t": js_round(current_time), "char": focus_char})
        if focus_char != last_focus:
            section_focus.append({"t": js_round(current_time), "e": "FocusCamera", "v": {"char": focus_char}})
            last_focus = focus_char

        sec_notes = sec.get("sectionNotes")
        for n in (sec_notes if isinstance(sec_notes, list) else []):
            if not isinstance(n, list):
                continue
            inline = extract_inline(n)
            if inline:
                collector.add(inline["name"], inline["v1"], inline["t"], inline["v2"])
                continue
            t = to_num(at(n, 0), NAN)
            lane_f = to_num(at(n, 1), NAN)
            if not finite(t) or not finite(lane_f):
                continue
            raw_lane = js_round(lane_f)
            if raw_lane < 0:
                continue  # nota de GF / evento antiguo: V-Slice no tiene carril GF
            d = remap_lane(raw_lane, sec.get("mustHitSection")) if needs_remap else raw_lane % 8
            note = {"t": t, "d": d, "l": max(0, to_num(at(n, 2), 0)), "p": []}
            k = at(n, 3)
            if isinstance(k, str) and k != "":
                note["k"] = k
            notes_arr.append(note)

        sb = to_num(sec.get("sectionBeats"), NAN)
        if sb > 0:
            beats = sb
        elif to_num(sec.get("lengthInSteps"), 0) > 0:
            beats = to_num(sec.get("lengthInSteps"), 16) / 4
        else:
            beats = 4
        current_time += (60000 / bpm) * beats
        current_beat += beats

    notes_arr.sort(key=lambda a: a["t"])

    def bpm_at(t):
        b = time_changes[0]["bpm"]
        for tc in time_changes:
            if tc["t"] <= t:
                b = tc["bpm"]
            else:
                break
        return b

    built, follow_pos, skipped = collector.build(bpm_at)
    events_arr = dedupe_events(sorted(built + resolve_camera_focus(follow_pos, section_focus, section_starts), key=lambda a: a["t"]))
    w = skipped_events_warning(skipped)
    if w:
        warnings.append(w)

    name = song.get("song") if isinstance(song.get("song"), str) and song.get("song") else None
    name = name or (song_key_from_file(file_name) if file_name else "Unknown")
    speed = to_num(song.get("speed"), 2.5)
    if not speed > 0:
        warnings.append("Velocidad inválida (%s): se usó 2.5." % js_str(song.get("speed")))
        speed = 2.5
    return {
        "canonicalKey": str(name).lower(), "songName": name, "speed": speed, "bpm": base_bpm,
        "player1": song.get("player1") or "bf", "player2": song.get("player2") or "dad",
        "girlfriend": song.get("gfVersion") or song.get("player3") or "gf",
        "stage": song.get("stage") or "stage", "difficulties": None,
        "notesArr": notes_arr, "eventsArr": events_arr, "timeChanges": time_changes, "warnings": warnings,
    }


# ----------------------------------------------------------------- CODENAME -> V SLICE
def convert_codename_to_vslice(raw):
    chart = raw if isinstance(raw, dict) else {}
    wrapped = chart.get("song") if isinstance(chart.get("song"), dict) else None
    if wrapped and (wrapped.get("strumLines") or isinstance(wrapped.get("chart"), list) or wrapped.get("codenameChart")):
        chart = wrapped
    if not isinstance(chart.get("strumLines"), list):
        raise ConvertError("No parece un chart de Codename Engine (falta 'strumLines').")

    warnings = []
    meta = chart.get("meta") or g(raw, "meta") or {}
    base_bpm = to_num(g(meta, "bpm"), 100)
    if not base_bpm > 0:
        base_bpm = 100
    note_types = chart["noteTypes"] if isinstance(chart.get("noteTypes"), list) else []
    notes_arr, events_arr = [], []
    skipped_gf = 0
    lines = chart["strumLines"]

    def find_line(tp):
        return next((s for s in lines if to_num(g(s, "type"), NAN) == tp), None)

    def get_chara(tp, fb):
        line = find_line(tp)
        ch = g(line, "characters")
        return ch[0] if isinstance(ch, list) and ch and ch[0] else fb

    for sl in lines:
        tp = to_num(g(sl, "type"), NAN)
        if tp == 2:
            skipped_gf += len(g(sl, "notes") or [])
            continue
        base_lane = 0 if tp == 1 else 4
        for n in (g(sl, "notes") or []):
            t = to_num(g(n, "time"), NAN)
            if not finite(t):
                continue
            nid = int(to_num(g(n, "id"), 0))
            note = {"t": t, "d": base_lane + (nid % 4), "l": max(0, to_num(g(n, "sLen"), 0)), "p": []}
            n_type = int(to_num(g(n, "type"), 0))
            if n_type > 0 and n_type - 1 < len(note_types) and note_types[n_type - 1]:
                note["k"] = note_types[n_type - 1]
            notes_arr.append(note)
    if skipped_gf:
        warnings.append("%d nota(s) de GF omitidas: V-Slice no tiene carril de GF." % skipped_gf)

    time_changes = [{"t": 0, "b": 0, "bpm": base_bpm, "n": 4, "d": 4, "bt": [4, 4, 4, 4]}]
    for ev in (chart.get("events") or []):
        name = str(g(ev, "name", "")).lower()
        params = g(ev, "params")
        params = params if isinstance(params, list) else []
        t = to_num(g(ev, "time"), 0)
        if name == "camera movement":
            idx = to_num(at(params, 0), NAN)
            line = lines[int(idx)] if finite(idx) and 0 <= int(idx) < len(lines) else None
            tp = to_num(g(line, "type"), NAN) if line else (1 if idx == 1 else 0)
            events_arr.append({"t": t, "e": "FocusCamera", "v": {"char": 0 if tp == 1 else (2 if tp == 2 else 1)}})
        elif name == "camera zoom":
            zoom = to_num(at(params, 1), 1.4)
            mode = "stage" if at(params, 6) == "stage" else "direct"
            events_arr.append({"t": t, "e": "ZoomCamera", "v": {"ease": "expoInOut", "duration": 4, "mode": mode, "zoom": zoom}})
        elif name == "add camera zoom":
            events_arr.append({"t": t, "e": "ZoomCamera", "v": {"ease": "expoInOut", "duration": 4, "mode": "stage", "zoom": round4(1 + to_num(at(params, 0), 0.015))}})
        elif name == "bpm change":
            b = to_num(at(params, 0), 0)
            if b > 0:
                time_changes.append({"t": t, "b": 0, "bpm": b, "n": 4, "d": 4, "bt": [4, 4, 4, 4]})

    time_changes.sort(key=lambda a: a["t"])
    for i in range(1, len(time_changes)):
        p = time_changes[i - 1]
        time_changes[i]["b"] = round4(p["b"] + (time_changes[i]["t"] - p["t"]) / (60000 / p["bpm"]))
    notes_arr.sort(key=lambda a: a["t"])

    song_name = g(meta, "displayName") or g(meta, "name") or "unknown"
    diffs = g(meta, "difficulties")
    return {
        "canonicalKey": str(g(meta, "name") or song_name).lower(), "songName": song_name,
        "speed": to_num(chart.get("scrollSpeed"), 1), "bpm": base_bpm,
        "player1": get_chara(1, "bf"), "player2": get_chara(0, "dad"), "girlfriend": get_chara(2, "gf"),
        "stage": chart.get("stage") or "stage",
        "difficulties": list(diffs) if isinstance(diffs, list) else None,
        "notesArr": notes_arr, "eventsArr": events_arr, "timeChanges": time_changes, "warnings": warnings,
    }


# ----------------------------------------------------------------- FUNKIN MAKER MOBILE (.FNMM) -> V SLICE
def is_funkin_maker_file(name):
    return str(name or "").lower().endswith(".fnmm")


def _find_fnmm_entry(zf, wanted):
    names = [n for n in zf.namelist() if not n.endswith("/") and not re.search(r"(^|/)__MACOSX/", n) and not re.search(r"(^|/)\._[^/]*$", n)]
    low = wanted.lower()
    exact = next((n for n in names if n.lower() == low), None)
    if exact:
        return exact
    return next((n for n in names if n.lower().endswith("/" + low) and not re.search(r"(^|/)sprites/", n, re.I)), None)


def _find_strum(obj, depth):
    if obj is None or not isinstance(obj, (dict, list)) or depth > 3:
        return None
    if isinstance(obj, dict):
        for k in obj:
            if re.match(r"^strum_?lines$", k, re.I) and isinstance(obj[k], list):
                return obj if k == "strumLines" else dict(obj, strumLines=obj[k])
        children = list(obj.values())
    else:
        children = obj
    for c in children:
        r = _find_strum(c, depth + 1)
        if r:
            return r
    return None


def read_funkin_maker_archive(path):
    """Devuelve (data, events, scene) leyendo el .FNMM (un ZIP)."""
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile as e:
        raise ConvertError("No se pudo abrir el .FNMM como ZIP: %s" % e)
    with zf:
        def read(wanted):
            entry = _find_fnmm_entry(zf, wanted)
            if not entry:
                return None
            try:
                return parse_json(zf.read(entry))
            except ValueError as e:
                raise ConvertError("%s no es un JSON válido: %s" % (entry, e))

        data = read("data.json")
        if data is None:
            raise ConvertError("El .FNMM no tiene data.json.")
        found = _find_strum(data, 0)
        if not found:
            for n in zf.namelist():
                if (n.lower().endswith(".json") and not n.endswith("/") and not re.search(r"(^|/)(sprites|__MACOSX)/", n, re.I)
                        and not re.search(r"(^|/)\._", n) and not re.search(r"(^|/)(events|scene)\.json$", n, re.I)):
                    try:
                        found = _find_strum(parse_json(zf.read(n)), 0)
                    except ValueError:
                        continue
                    if found:
                        break
        if not found:
            keys = ", ".join(list(data.keys())[:12]) if isinstance(data, dict) else type(data).__name__
            raise ConvertError("No se encontraron strumLines en el .FNMM [data.json: %s]" % (keys or "∅"))
        return found, read("events.json"), read("scene.json")


def _fnmm_ease(name):
    table = {
        "default": "linear", "linear": "linear", "quad": "quadInOut", "quadratic": "quadInOut", "cubic": "cubeInOut",
        "cube": "cubeInOut", "quart": "quartInOut", "quint": "quintInOut", "sine": "sineInOut", "expo": "expoInOut",
        "circ": "circInOut", "back": "backInOut", "elastic": "elasticInOut", "bounce": "bounceInOut", "smooth": "smoothStepInOut",
    }
    return table.get(js_str(name).lower(), "linear")


def convert_funkin_maker_to_vslice(data, events_json, scene, file_name):
    if not isinstance(data, dict) or not isinstance(data.get("strumLines"), list):
        raise ConvertError("No se encontraron strumLines en el .FNMM.")
    warnings = []
    bpm = to_num(data.get("bpm"), 100)
    if not bpm > 0:
        bpm = 100

    notes_arr = []
    extra_lines = extra_lanes = skin_notes = trigger_notes = duplicates = 0
    seen = set()
    for si, line in enumerate(data["strumLines"]):
        if not isinstance(line, list):
            continue
        if si > 1:
            extra_lines += sum(len(l) for l in line if isinstance(l, list))
            continue
        for li, lane in enumerate(line):
            if not isinstance(lane, list):
                continue
            if li > 3:
                extra_lanes += len(lane)
                continue
            for n in lane:
                start = to_num(g(n, "start"), NAN)
                if not finite(start):
                    continue
                d = (0 if si == 0 else 4) + li
                t = round3(start * 1000)
                key = (t, d)
                if key in seen:
                    duplicates += 1
                    continue
                seen.add(key)
                note = {"t": t, "d": d, "l": round3(max(0, to_num(g(n, "duration"), 0)) * 1000), "p": []}
                props = g(n, "props") or {}
                skin = to_num(g(props, "skin"), 0)
                if skin > 0:
                    note["k"] = "skin%d" % int(skin)
                    skin_notes += 1
                if to_num(g(props, "onPressEvent"), -1) >= 0 or to_num(g(props, "onMissEvent"), -1) >= 0:
                    trigger_notes += 1
                notes_arr.append(note)
    notes_arr.sort(key=lambda a: (a["t"], a["d"]))
    if extra_lines:
        warnings.append("%d nota(s) en strumlines extra (más de 2) omitidas." % extra_lines)
    if extra_lanes:
        warnings.append("%d nota(s) en carriles extra (más de 4) omitidas." % extra_lanes)
    if duplicates:
        warnings.append("%d nota(s) duplicadas (mismo tiempo y carril) eliminadas." % duplicates)
    if skin_notes:
        warnings.append("%d nota(s) con skin especial: se guardaron como tipo 'skinN'." % skin_notes)
    if trigger_notes:
        warnings.append("%d nota(s) con eventos al pulsar/fallar: V-Slice no los soporta." % trigger_notes)

    def char_for_camera(idx):
        cams = g(scene, "cameras")
        cam = cams[idx] if isinstance(cams, list) and 0 <= idx < len(cams) else None
        cam_x = to_num(g(g(cam, "position"), "x"), NAN)
        objs = g(scene, "objects")
        if finite(cam_x) and isinstance(objs, list):
            best, best_dist = None, math.inf
            for o in objs:
                sl = to_num(g(o, "strumLine"), -1)
                if sl not in (0, 1):
                    continue
                tr = g(o, "transform")
                tr0 = tr[0] if isinstance(tr, list) and tr else None
                x = to_num(g(g(tr0, "position"), "x"), NAN)
                if not finite(x):
                    continue
                if abs(x - cam_x) < best_dist:
                    best_dist = abs(x - cam_x)
                    best = int(sl)
            if best is not None:
                return 0 if best == 0 else 1
        return 1 if idx == 0 else 0

    def to_steps(value, unit):
        v = max(0, to_num(value, 0))
        u = "seconds" if unit is None else js_str(unit).lower()
        if "beat" in u:
            return v * 4
        if "step" in u:
            return v
        if re.match(r"^m(illi)?s", u):
            return v / 1000 * bpm / 15
        return v * bpm / 15

    events_arr = []
    skipped = {}
    packs = g(events_json, "action_packs")
    packs = packs if isinstance(packs, list) else []

    def run(actions, t, depth):
        if not isinstance(actions, list):
            return
        for a in actions:
            if not isinstance(a, dict) or not isinstance(a.get("type"), str):
                continue
            p = a.get("props") or {}
            tp = a["type"]
            if tp == "RunActionPack":
                idx = js_round(to_num(g(p, "actionPack"), -1))
                if 0 <= idx < len(packs) and depth < 8:
                    run(g(packs[idx], "actions"), t, depth + 1)
            elif tp == "CameraSet":
                if js_str(g(p, "mode")).lower() == "focus":
                    events_arr.append({"t": t, "e": "FocusCamera", "v": {"char": char_for_camera(js_round(to_num(g(p, "target"), 0)))}})
                else:
                    k = "CameraSet (%s)" % js_str(g(p, "mode"))
                    skipped[k] = skipped.get(k, 0) + 1
            elif tp == "CameraZoom":
                duration = round4(to_steps(g(p, "transitionTime"), g(p, "transitionTimeUnit")))
                v = {"ease": _fnmm_ease(g(p, "easingType")) if duration > 0 else "INSTANT", "duration": duration,
                     "mode": "direct", "zoom": round4(to_num(g(p, "value"), 1))}
                events_arr.append({"t": t, "e": "ZoomCamera", "v": v})
            else:
                skipped[tp] = skipped.get(tp, 0) + 1

    raw_events = g(events_json, "events")
    for ev in (raw_events if isinstance(raw_events, list) else []):
        sec = to_num(g(ev, "time"), NAN)
        if finite(sec):
            run(g(ev, "actions"), round3(sec * 1000), 0)
    events_arr.sort(key=lambda a: a["t"])
    w = skipped_events_warning(skipped)
    if w:
        warnings.append(w)
    warnings.append("Los .FNMM no guardan la velocidad de scroll: se usó %s." % js_str(FNMM_DEFAULT_SPEED))

    song_name = base_name(file_name) or "Unknown"
    return {
        "canonicalKey": song_name.lower(), "songName": song_name, "speed": FNMM_DEFAULT_SPEED, "bpm": bpm,
        "player1": "bf", "player2": "dad", "girlfriend": "gf", "stage": "stage", "difficulties": None,
        "notesArr": notes_arr, "eventsArr": dedupe_events(events_arr),
        "timeChanges": [{"t": 0, "b": 0, "bpm": bpm, "n": 4, "d": 4, "bt": [4, 4, 4, 4]}], "warnings": warnings,
    }


# ----------------------------------------------------------------- METADATA V SLICE
def build_vslice_meta(songName="Unknown", bpm=100, player1="bf", player2="dad", girlfriend="gf", stage="stage",
                      difficulties=None, timeChanges=None, stickerPack=None, album=None):
    def rank(d):
        return KNOWN_DIFFS.index(d) if d in KNOWN_DIFFS else len(KNOWN_DIFFS)

    diffs = sorted(difficulties, key=rank) if difficulties else ["normal"]
    ratings = {d: DEFAULT_RATINGS.get(d, 5) for d in diffs}
    play = {}
    if stickerPack:
        play["stickerPack"] = stickerPack
    play["difficulties"] = diffs
    play["characters"] = {
        "player": player1 or "bf", "girlfriend": girlfriend or "gf", "opponent": player2 or "dad",
        "instrumental": "", "opponentVocals": ["Opponent"], "playerVocals": ["Player"],
    }
    play["stage"] = stage or "stage"
    play["noteStyle"] = "funkin"
    play["ratings"] = ratings
    if album:
        play["album"] = album
    play["previewStart"] = 0
    play["previewEnd"] = 0
    return {
        "version": "2.2.4", "songName": songName or "Unknown", "artist": "Unknown", "charter": "V-Slice Converter",
        "looped": False, "offsets": {"instrumental": 0, "altInstrumentals": {}, "vocals": {}, "altVocals": {}},
        "playData": play, "generatedBy": GENERATED_BY, "timeFormat": "ms",
        "timeChanges": timeChanges if timeChanges else [{"t": 0, "b": 0, "bpm": bpm or 100, "n": 4, "d": 4, "bt": [4, 4, 4, 4]}],
    }


# ----------------------------------------------------------------- V SLICE -> PSYCH / KADE / CODENAME
def normalize_time_changes(meta, warnings):
    tcs = []
    if isinstance(g(meta, "timeChanges"), list):
        tcs = [{"t": to_num(g(tc, "t"), 0), "bpm": to_num(g(tc, "bpm"), 0)} for tc in meta["timeChanges"]]
        tcs = [tc for tc in tcs if tc["bpm"] > 0]
    if not tcs:
        warnings.append("No se encontró metadata con timeChanges: se asumió 100 BPM.")
        tcs = [{"t": 0, "bpm": 100}]
    tcs.sort(key=lambda a: a["t"])
    if tcs[0]["t"] > 0:
        tcs.insert(0, {"t": 0, "bpm": tcs[0]["bpm"]})
    else:
        tcs[0]["t"] = 0
    return tcs


def build_sections(tcs, end_time):
    sections = []
    s = 0.0

    def bpm_at(t):
        b = tcs[0]["bpm"]
        for tc in tcs:
            if tc["t"] <= t + 1:
                b = tc["bpm"]
        return b

    while s <= end_time + 1 and len(sections) < 20000:
        bpm = bpm_at(s)
        beat_ms = 60000 / bpm
        full = 4 * beat_ms
        nxt = next((tc for tc in tcs if s + 1 < tc["t"] < s + full - 1), None)
        beats, next_start = 4, s + full
        if nxt:
            beats = round4((nxt["t"] - s) / beat_ms)
            next_start = nxt["t"]
        sections.append({"start": s, "beats": beats, "bpm": bpm, "end": next_start})
        s = next_start
    return sections


def section_index(sections, t):
    lo, hi = 0, len(sections) - 1
    while lo < hi:
        mid = (lo + hi + 1) >> 1
        if sections[mid]["start"] <= t + 1:
            lo = mid
        else:
            hi = mid - 1
    return lo


def convert_vslice_to_target(chart, meta, target, camera=True, zoom=True, song_key="song"):
    """target: psych_v1 | legacy | kade | codename"""
    warnings = []
    notes_by_diff = g(chart, "notes")
    if isinstance(notes_by_diff, list):
        notes_by_diff = {"normal": notes_by_diff}
    if not isinstance(notes_by_diff, dict) or not notes_by_diff:
        raise ConvertError("El chart de V Slice no tiene notas (notes).")

    tcs = normalize_time_changes(meta, warnings)
    pd = g(meta, "playData") or {}
    chars = g(pd, "characters") or {}
    song_name = g(meta, "songName") or "Unknown"
    player1 = chars.get("player") or "bf"
    player2 = chars.get("opponent") or "dad"
    gf = chars.get("girlfriend") or "gf"
    stage = pd.get("stage") or "stage"
    key = slug(song_name, song_key or "song")
    diffs = list(notes_by_diff.keys())

    all_events = []
    for e in (chart.get("events") if isinstance(chart.get("events"), list) else []):
        if not isinstance(e, dict):
            continue
        t = to_num(e.get("t"), NAN)
        if finite(t):
            all_events.append({"t": t, "e": e.get("e"), "v": e.get("v") or {}})
    all_events.sort(key=lambda a: a["t"])

    is_codename = target == "codename"
    is_v1 = target == "psych_v1"
    is_kade = target == "kade"
    is_psych = not is_codename and not is_kade

    all_focus = []
    if camera:
        for e in all_events:
            if e["e"] == "FocusCamera":
                all_focus.append({"t": e["t"], "c": to_num(e["v"].get("char"), NAN), "x": to_num(e["v"].get("x"), 0), "y": to_num(e["v"].get("y"), 0)})

    def is_char_focus(f):
        return f["c"] in (0, 1, 2)

    focus_events = [f for f in all_focus if is_char_focus(f)]
    cam_follow = []
    cam_was_fixed = False
    for f in all_focus:
        if is_char_focus(f):
            if cam_was_fixed:
                cam_follow.append({"t": f["t"], "reset": True})
            cam_was_fixed = False
        else:
            cam_follow.append({"t": f["t"], "x": f["x"], "y": f["y"]})
            cam_was_fixed = True
    fixed_focus = len(all_focus) - len(focus_events)
    if fixed_focus and not is_psych:
        warnings.append("%d cambio(s) de cámara fija (x, y) omitidos: este formato no los soporta." % fixed_focus)
    zoom_events = [e for e in all_events if e["e"] == "ZoomCamera"] if zoom else []

    def speed_for(diff):
        ss = chart.get("scrollSpeed")
        if isinstance(ss, (int, float)) and not isinstance(ss, bool):
            return to_num(ss, 1)
        own = to_num(ss.get(diff), NAN) if isinstance(ss, dict) else NAN
        if finite(own):
            return own
        d = to_num(ss.get("default"), NAN) if isinstance(ss, dict) else NAN
        return d if finite(d) else 1

    handled = ["FocusCamera", "ZoomCamera", "PlayAnimation", "ScrollSpeed"] if is_psych else ["FocusCamera", "ZoomCamera"]
    other = [e for e in all_events if e["e"] not in handled]
    if other:
        names = ", ".join(list(dict.fromkeys(str(e["e"]) for e in other))[:6])
        warnings.append("%d evento(s) de V-Slice sin equivalente en el destino se omitieron: %s" % (len(other), names))

    files = []

    def encode_lane(d, must_hit):
        lane = js_round(d) % 8
        if is_v1:
            return lane
        is_player = lane < 4
        lo = lane % 4
        return lo if is_player == bool(must_hit) else lo + 4

    def focus_at(t):
        c = 0
        for f in focus_events:
            if f["t"] <= t + 2:
                c = f["c"]
            else:
                break
        return c

    lost_focus = approx_zoom = approx_scroll = skipped_anim = 0

    def tc_bpm_at(t):
        b = tcs[0]["bpm"]
        for tc in tcs:
            if tc["t"] <= t:
                b = tc["bpm"]
            else:
                break
        return b

    for di, diff in enumerate(diffs):
        raw_notes = notes_by_diff[diff] if isinstance(notes_by_diff[diff], list) else []
        notes = sorted((n for n in raw_notes if isinstance(n, dict) and finite(to_num(n.get("t"), NAN))), key=lambda a: to_num(a["t"], 0))
        speed = speed_for(diff)
        first_diff = di == 0

        end_time = 0
        for n in notes:
            end_time = max(end_time, to_num(n["t"], 0) + to_num(n.get("l"), 0))
        for e in all_events:
            end_time = max(end_time, e["t"])
        sections = build_sections(tcs, end_time)
        by_section = [[] for _ in sections]

        if is_codename:
            note_types = []
            lines = [[], [], []]
            for n in notes:
                d = js_round(to_num(n.get("d"), 0)) % 8
                out = {"time": round3(to_num(n["t"], 0)), "id": d % 4, "type": 0, "sLen": round3(max(0, to_num(n.get("l"), 0)))}
                k = n.get("k")
                if isinstance(k, str) and k:
                    if k not in note_types:
                        note_types.append(k)
                    out["type"] = note_types.index(k) + 1
                lines[1 if d < 4 else 0].append(out)
            strum_lines = [
                {"characters": [player2], "type": 0, "notes": lines[0], "position": "dad", "visible": True, "strumPos": [0.25, 50], "strumScale": 1, "vocalsSuffix": ""},
                {"characters": [player1], "type": 1, "notes": lines[1], "position": "boyfriend", "visible": True, "strumPos": [0.75, 50], "strumScale": 1, "vocalsSuffix": ""},
                {"characters": [gf], "type": 2, "notes": lines[2], "position": "girlfriend", "visible": False, "strumPos": [0.5, 50], "strumScale": 1, "vocalsSuffix": ""},
            ]
            events = []
            for f in focus_events:
                events.append({"name": "Camera Movement", "time": round3(f["t"]), "params": [1 if f["c"] == 0 else (2 if f["c"] == 2 else 0)]})
            for z in zoom_events:
                events.append({"name": "Camera Zoom", "time": round3(z["t"]),
                               "params": [True, to_num(z["v"].get("zoom"), 1), "camGame", to_num(z["v"].get("duration"), 4),
                                          z["v"].get("ease") or "expoInOut", "beat", "stage" if z["v"].get("mode") == "stage" else "direct"]})
            for tc in tcs[1:]:
                events.append({"name": "BPM Change", "time": round3(tc["t"]), "params": [tc["bpm"]]})
            events.sort(key=lambda a: a["time"])
            c_meta = {"name": key, "displayName": song_name, "bpm": tcs[0]["bpm"], "beatsPerMeasure": 4, "stepsPerBeat": 4,
                      "difficulties": diffs, "icon": player2}
            files.append({"name": "charts/%s/%s.json" % (key, diff),
                          "content": dump_json({"strumLines": strum_lines, "events": events, "meta": c_meta, "noteTypes": note_types,
                                                "scrollSpeed": speed, "stage": stage, "codenameChart": True, "generatedBy": GENERATED_BY})})
            continue

        # --- Psych / Kade: secciones
        focus_per_section = [focus_at(sec["start"]) for sec in sections]
        for n in notes:
            t = to_num(n["t"], 0)
            i = section_index(sections, t)
            must_hit = focus_per_section[i] == 0
            out = [round3(t), encode_lane(to_num(n.get("d"), 0), must_hit), round3(max(0, to_num(n.get("l"), 0)))]
            if isinstance(n.get("k"), str) and n["k"]:
                out.append(n["k"])
            by_section[i].append(out)

        ev_groups = {}

        def push_ev(t, name, v1, v2=None):
            k = round3(t)
            ev_groups.setdefault(k, []).append([name, js_str(v1), js_str(v2)])

        for f in focus_events:
            i = section_index(sections, f["t"])
            if f["t"] > sections[i]["start"] + 2:
                if is_v1:
                    push_ev(f["t"], "FocusCamera", f["c"], "")
                elif first_diff:
                    lost_focus += 1
        if is_psych:
            for c in cam_follow:
                if c.get("reset"):
                    push_ev(c["t"], "Camera Follow Pos", "", "")
                else:
                    push_ev(c["t"], "Camera Follow Pos", round4(c["x"]), round4(c["y"]))
            for e in all_events:
                if e["e"] == "ScrollSpeed":
                    v = e["v"]
                    absolute = v.get("absolute") is True
                    scroll = to_num(v.get("scroll"), 1)
                    mult = (scroll / speed if speed > 0 else 1) if absolute else scroll
                    instant = str(v.get("ease") or "").upper() == "INSTANT"
                    secs = 0 if instant else to_num(v.get("duration"), 4) * 15 / tc_bpm_at(e["t"])
                    push_ev(e["t"], "Change Scroll Speed", round4(mult), round4(secs))
                    if first_diff and v.get("strumline") and v.get("strumline") != "both":
                        approx_scroll += 1
                elif e["e"] == "PlayAnimation":
                    v = e["v"]
                    anim = js_str(v.get("anim"))
                    who = js_str(v.get("target")).lower()
                    psych_who = ("bf" if who in ("boyfriend", "bf", "player") else "gf" if who in ("girlfriend", "gf")
                                 else "dad" if who in ("dad", "opponent") else None)
                    if not anim or not psych_who:
                        if first_diff:
                            skipped_anim += 1
                        continue
                    if psych_who == "bf" and anim == "hey":
                        push_ev(e["t"], "Hey!", "bf", "")
                    elif psych_who == "gf" and anim == "cheer":
                        push_ev(e["t"], "Hey!", "gf", "")
                    else:
                        push_ev(e["t"], "Play Animation", anim, psych_who)
        if not is_kade:
            for z in zoom_events:
                zv = to_num(z["v"].get("zoom"), 1)
                if z["v"].get("mode") != "stage" and first_diff:
                    approx_zoom += 1
                push_ev(z["t"], "Add Camera Zoom", round4(zv - 1), "")
        elif first_diff and zoom_events:
            warnings.append("%d zoom(s) descartados: Kade no tiene eventos en el chart." % len(zoom_events))
        events = [[k, ev_groups[k]] for k in sorted(ev_groups)]

        prev_bpm = tcs[0]["bpm"]
        notes_out = []
        for i, sec in enumerate(sections):
            change_bpm = i > 0 and sec["bpm"] != prev_bpm
            prev_bpm = sec["bpm"]
            s_out = {
                "sectionNotes": by_section[i], "sectionBeats": sec["beats"], "lengthInSteps": js_round(sec["beats"] * 4),
                "mustHitSection": focus_per_section[i] == 0, "gfSection": focus_per_section[i] == 2,
                "bpm": sec["bpm"], "changeBPM": change_bpm, "altAnim": False, "typeOfSection": 0,
            }
            if is_kade:
                s_out["startTime"] = round3(sec["start"])
                s_out["endTime"] = round3(sec["end"])
            notes_out.append(s_out)

        song_obj = {
            "song": song_name, "notes": notes_out, "events": [] if is_kade else events, "bpm": tcs[0]["bpm"],
            "needsVoices": True, "speed": speed, "player1": player1, "player2": player2, "gfVersion": gf,
            "stage": stage, "validScore": True,
        }
        if is_kade:
            song_obj["eventObjects"] = [{"name": "Init BPM", "position": 0, "value": tcs[0]["bpm"], "type": "BPM Change"}]
        if is_v1:
            song_obj["format"] = "psych_v1"
            song_obj["offset"] = 0
            song_obj["generatedBy"] = GENERATED_BY
        content = dump_json(song_obj if is_v1 else {"song": song_obj, "generatedBy": GENERATED_BY})
        files.append({"name": "%s.json" % key if diff == "normal" else "%s-%s.json" % (key, diff), "content": content})

    if lost_focus:
        warnings.append("%d cambio(s) de cámara a mitad de sección se perdieron (este formato solo guarda la cámara por sección)." % lost_focus)
    if approx_zoom:
        warnings.append("%d zoom(s) en modo 'direct' se aproximaron a 'Add Camera Zoom'." % approx_zoom)
    if approx_scroll:
        warnings.append("%d cambio(s) de velocidad por strumline se aplicaron a ambos lados." % approx_scroll)
    if skipped_anim:
        warnings.append("%d animación(es) omitidas (personaje o nombre sin equivalente)." % skipped_anim)
    if is_codename:
        files.append({"name": "charts/%s/meta.json" % key,
                      "content": dump_json({"name": key, "displayName": song_name, "bpm": tcs[0]["bpm"], "beatsPerMeasure": 4,
                                            "stepsPerBeat": 4, "difficulties": diffs})})
    return {"songName": song_name, "key": key, "files": files, "warnings": warnings, "difficulties": diffs}


# ----------------------------------------------------------------- flujo completo (equivale a script.js)
def run_forward(paths, mode, camera=True, zoom=True, album=None, sticker=None):
    """Convierte varios archivos (una dificultad por archivo) en un pack V Slice.
    Devuelve {'songKey', 'files': [(nombre, texto)], 'warnings'}."""
    is_codename = mode == "codename"
    is_fm = mode == "funkinmaker"
    psych_mode = {"psych063": "063", "kade": "063", "psych073": "073", "psych104": "104", "pslice": "absolute"}.get(mode, "auto")

    final_chart = {
        "version": "2.0.0", "scrollSpeed": {}, "notes": {}, "events": [],
        "generatedBy": ("%s (Codename → V Slice)" % GENERATED_BY if is_codename
                        else "%s (Funkin Maker → V Slice)" % GENERATED_BY if is_fm else GENERATED_BY),
    }
    warnings, seen_events, seen_warnings, active_diffs = [], set(), set(), []
    song_key = "pack"

    def push_warnings(path, lst):
        for w in lst:
            if w in seen_warnings:
                continue
            seen_warnings.add(w)
            warnings.append("%s: %s" % (os.path.basename(path), w))

    charts, extra_events, events_files = [], [], 0
    for path in paths:
        if is_fm:
            data, ev, scene = read_funkin_maker_archive(path)
            charts.append({"path": path, "raw": data, "ev": ev, "scene": scene})
            continue
        try:
            with open(path, "rb") as f:
                raw = parse_json(f.read())
        except ValueError as e:
            raise ConvertError("%s no es un JSON válido: %s" % (os.path.basename(path), e))
        if not is_codename and (is_psych_events_file(path) or looks_like_psych_events(raw)):
            lst = read_psych_events_file(raw)
            events_files += 1
            if not lst:
                warnings.append("%s: el archivo de eventos está vacío." % os.path.basename(path))
            extra_events += lst
        else:
            charts.append({"path": path, "raw": raw})
    if not charts:
        raise ConvertError("Solo se subieron archivos de eventos: falta el chart." if events_files else "No hay charts para convertir.")

    first = None
    for c in charts:
        path = c["path"]
        try:
            if is_fm:
                res = convert_funkin_maker_to_vslice(c["raw"], c["ev"], c["scene"], path)
            elif is_codename:
                res = convert_codename_to_vslice(c["raw"])
            else:
                res = convert_psych_to_vslice(c["raw"], path, psych_mode, extra_events)
        except ConvertError as e:
            raise ConvertError("%s: %s" % (os.path.basename(path), e))
        diff = get_diff(path)
        if diff in active_diffs:
            warnings.append("Dificultad '%s' repetida (%s): se sobrescribió la anterior." % (diff, os.path.basename(path)))
        else:
            active_diffs.append(diff)
        if song_key == "pack":
            song_key = slug(res["canonicalKey"], "pack")
        final_chart["scrollSpeed"][diff] = res["speed"]
        final_chart["notes"][diff] = res["notesArr"]
        push_warnings(path, res["warnings"])
        if not res["notesArr"]:
            warnings.append("%s: el chart no tiene notas." % os.path.basename(path))
        for ev in res["eventsArr"]:
            if ev["e"] == "FocusCamera" and not camera:
                continue
            if ev["e"] == "ZoomCamera" and not zoom:
                continue
            k = "%s|%s|%s" % (jkey(ev["t"]), ev["e"], jkey(ev["v"]))
            if k in seen_events:
                continue
            seen_events.add(k)
            final_chart["events"].append(ev)
        if first is None:
            first = res

    meta = build_vslice_meta(
        songName=first["songName"], bpm=first["bpm"], player1=first["player1"], player2=first["player2"],
        girlfriend=first["girlfriend"], stage=first["stage"], difficulties=active_diffs, timeChanges=first["timeChanges"],
        stickerPack=sticker, album=album)
    final_chart["events"].sort(key=lambda a: a["t"])
    return {
        "songKey": song_key, "warnings": warnings,
        "files": [("%s-chart.json" % song_key, dump_json(final_chart)), ("%s-metadata.json" % song_key, dump_json(meta))],
    }


def _looks_like_vslice_chart(o):
    return (isinstance(o, dict) and isinstance(o.get("notes"), dict)
            and (o.get("scrollSpeed") is not None or any(isinstance(v, list) for v in o["notes"].values())))


def _looks_like_vslice_meta(o):
    return isinstance(o, dict) and bool(o.get("playData") or isinstance(o.get("timeChanges"), list) or o.get("songName"))


def _collect_json_entries(paths):
    entries = []
    for p in paths:
        low = p.lower()
        if low.endswith(".fnfc") or low.endswith(".zip"):
            try:
                zf = zipfile.ZipFile(p)
            except zipfile.BadZipFile as e:
                raise ConvertError("No se pudo abrir %s: %s" % (os.path.basename(p), e))
            with zf:
                for n in zf.namelist():
                    if (n.lower().endswith(".json") and not n.endswith("/") and not re.search(r"(^|/)manifest\.json$", n, re.I)
                            and not re.search(r"(^|/)__MACOSX/", n) and not re.search(r"(^|/)\._[^/]*$", n)):
                        entries.append((n, zf.read(n)))
        else:
            with open(p, "rb") as f:
                entries.append((os.path.basename(p), f.read()))
    return entries


def run_inverse(paths, mode, camera=True, zoom=True):
    entries = _collect_json_entries(paths)
    warnings = []
    chart = {"notes": {}, "scrollSpeed": {}, "events": []}
    meta, meta_is_base, chart_count = None, False, 0
    seen = set()
    for name, data in entries:
        try:
            obj = parse_json(data)
        except ValueError as e:
            raise ConvertError("%s no es un JSON válido: %s" % (name, e))
        if _looks_like_vslice_chart(obj):
            chart_count += 1
            for d, notes in obj["notes"].items():
                if d in chart["notes"]:
                    warnings.append("Dificultad '%s' repetida en %s: se sobrescribió." % (d, name))
                chart["notes"][d] = notes
            if isinstance(obj.get("scrollSpeed"), dict):
                chart["scrollSpeed"].update(obj["scrollSpeed"])
            elif isinstance(obj.get("scrollSpeed"), (int, float)):
                chart["scrollSpeed"] = obj["scrollSpeed"]
            for ev in (obj.get("events") if isinstance(obj.get("events"), list) else []):
                k = jkey(ev)
                if k not in seen:
                    seen.add(k)
                    chart["events"].append(ev)
        elif _looks_like_vslice_meta(obj):
            is_base = bool(re.search(r"(^|[\\/])[^\\/]*-metadata\.json$", name, re.I))
            if meta is None:
                meta, meta_is_base = obj, is_base
            elif is_base and not meta_is_base:
                warnings.append("Se usó %s como metadata base." % name)
                meta, meta_is_base = obj, True
            else:
                warnings.append("Metadata extra ignorada: %s" % name)
        else:
            warnings.append("%s no parece un archivo de V Slice: se ignoró." % name)
    if not chart_count:
        raise ConvertError("No se encontró ningún '-chart.json' de V Slice.")
    chart["events"].sort(key=lambda a: to_num(a.get("t"), 0) if isinstance(a, dict) else 0)
    result = convert_vslice_to_target(chart, meta, mode, camera=camera, zoom=zoom, song_key=song_key_from_file(paths[0]))
    warnings += result["warnings"]
    return {"songKey": result["key"], "songName": result["songName"], "difficulties": result["difficulties"],
            "files": [(f["name"], f["content"]) for f in result["files"]], "warnings": warnings}


# ----------------------------------------------------------------- salida de archivos
def write_pack(out_dir, pack_name, files, zip_it=True):
    """Guarda los archivos sueltos en una carpeta y también como .zip. Devuelve las rutas creadas."""
    os.makedirs(out_dir, exist_ok=True)
    folder = os.path.join(out_dir, pack_name)
    created = []
    for name, content in files:
        p = os.path.join(folder, *name.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(content)
        created.append(p)
    if zip_it:
        zp = os.path.join(out_dir, pack_name + ".zip")
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
            for name, content in files:
                z.writestr(name, content)
        created.append(zp)
    return created


def write_fnfc(out_dir, song_key, files, inst, opp=None, ply=None):
    """Empaqueta un .fnfc (manifest + charts + Inst.ogg + voces)."""
    for p in (inst, opp, ply):
        if p and not re.search(r"\.(ogg|oga)$", p, re.I):
            raise ConvertError("El audio '%s' debe ser .ogg (un mp3/wav renombrado no suena en el juego)." % os.path.basename(p))
    if not inst or not os.path.isfile(inst):
        raise ConvertError("Inst.ogg es obligatorio para generar el .fnfc.")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, song_key + ".fnfc")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", dump_json({"version": "1.0.0", "songId": song_key}))
        for name, content in files:
            if name.endswith("-metadata.json"):
                try:
                    m = json.loads(content)
                    chars = g(g(m, "playData"), "characters")
                    if isinstance(chars, dict):
                        if not ply:
                            chars["playerVocals"] = []
                        if not opp:
                            chars["opponentVocals"] = []
                    content = dump_json(m)
                except ValueError:
                    pass
            z.writestr(name, content)
        z.write(inst, "Inst.ogg")
        if ply:
            z.write(ply, "Voices-Player.ogg")
        if opp:
            z.write(opp, "Voices-Opponent.ogg")
    return out


# ----------------------------------------------------------------- interfaz de consola (PC y Pydroid)
def expand_paths(texts, exts):
    """Acepta archivos, carpetas y comodines; devuelve rutas existentes con las extensiones pedidas."""
    out = []
    for raw in texts:
        for piece in re.split(r"[;\n]", raw):
            piece = piece.strip().strip('"').strip("'")
            if not piece:
                continue
            piece = os.path.expanduser(piece)
            matches = glob.glob(piece) or [piece]
            for m in matches:
                if os.path.isdir(m):
                    for fn in sorted(os.listdir(m)):
                        if fn.lower().endswith(exts):
                            out.append(os.path.join(m, fn))
                elif os.path.isfile(m) and m.lower().endswith(exts):
                    out.append(m)
                else:
                    print("  (omitido: %s)" % m)
    seen, uniq = set(), []
    for p in out:
        if p not in seen:
            seen.add(p)
            uniq.append(p)
    return uniq


def is_android():
    return "ANDROID_ROOT" in os.environ or "pydroid" in sys.executable.lower() or os.path.exists("/storage/emulated/0")


def ask(prompt, default=None):
    try:
        v = input(prompt).strip()
    except EOFError:
        v = ""
    return v if v else default


def ask_yes(prompt, default=True):
    v = ask("%s [%s]: " % (prompt, "S/n" if default else "s/N"), "")
    if not v:
        return default
    return v.lower() in ("s", "si", "sí", "y", "yes", "1")


def ask_choice(title, options):
    print("\n" + title)
    keys = list(options.keys())
    for i, k in enumerate(keys, 1):
        print("  %d) %s" % (i, options[k]))
    while True:
        v = ask("Elige un número: ")
        if v and v.isdigit() and 1 <= int(v) <= len(keys):
            return keys[int(v) - 1]
        print("  Opción no válida.")


def ask_files(exts, hint):
    print("\n%s" % hint)
    if is_android():
        print("  Ej. Android: /storage/emulated/0/Download/cancion-hard.json  (puedes poner una carpeta entera)")
    print("  Escribe una ruta por línea (o varias separadas por ';'). Línea vacía para terminar.")
    texts = []
    while True:
        v = ask("  > ")
        if not v:
            if texts:
                break
            print("  Necesito al menos un archivo.")
            continue
        texts.append(v)
    return expand_paths(texts, exts)


def default_out_dir(first_path):
    return os.path.join(os.path.dirname(os.path.abspath(first_path)), "ChartConverter_out")


def print_warnings(warnings):
    if warnings:
        print("\nAvisos:")
        for w in warnings:
            print("  ⚠ " + w)


def interactive():
    print("=" * 56)
    print("  CHART CONVERTER  —  Panchito Manriquez & Deiby [GamerCB]")
    print("=" * 56)
    direction = ask_choice("Dirección de la conversión", {"normal": "Normal: Otros → V Slice", "inversa": "Inversa: V Slice → Otros"})
    if direction == "normal":
        mode = ask_choice("Formato de origen del mapa", FORWARD_LABELS)
        exts = (".fnmm",) if mode == "funkinmaker" else (".json",)
        paths = ask_files(exts, "Archivos a convertir (una dificultad por archivo, p. ej. cancion-easy.json, cancion-hard.json).")
    else:
        mode = ask_choice("Formato de destino (desde V Slice)", INVERSE_LABELS)
        paths = ask_files((".json", ".fnfc", ".zip"), "Archivos de V Slice (-chart.json + -metadata.json, o un .fnfc / .zip).")
    if not paths:
        print("No hay archivos válidos.")
        return 1

    camera = ask_yes("¿Incluir eventos de cámara (FocusCamera)?", True)
    zoom = ask_yes("¿Incluir eventos de zoom (ZoomCamera)?", True)
    album = sticker = None
    if direction == "normal":
        if ask_yes("¿Activar Álbum Roll?", False):
            album = ask("  Nombre del álbum [Custom Album]: ", "Custom Album")
        if ask_yes("¿Activar Sticker Pack?", False):
            sticker = ask("  Nombre del sticker pack [Custom Stickers]: ", "Custom Stickers")
    out_dir = ask("\nCarpeta de salida [%s]: " % default_out_dir(paths[0]), default_out_dir(paths[0]))

    try:
        if direction == "normal":
            res = run_forward(paths, mode, camera, zoom, album, sticker)
            created = write_pack(out_dir, "%s_VSlice_Pack" % res["songKey"], res["files"])
            print_warnings(res["warnings"])
            print("\n✅ Listo. Archivos creados:")
            for c in created:
                print("  • " + c)
            if ask_yes("\n¿Generar también un pack .fnfc (necesita Inst.ogg)?", False):
                inst = ask("  Ruta de Inst.ogg: ")
                opp = ask("  Ruta de Voices-Opponent.ogg (opcional): ")
                ply = ask("  Ruta de Voices-Player.ogg (opcional): ")
                out = write_fnfc(out_dir, res["songKey"], res["files"], inst, opp, ply)
                print("✅ .fnfc creado: " + out)
        else:
            res = run_inverse(paths, mode, camera, zoom)
            created = write_pack(out_dir, "%s_%s_Pack" % (res["songKey"], INVERSE_SUFFIX[mode]), res["files"])
            print("\nCanción: %s | Destino: %s | Dificultades: %s" % (res["songName"], INVERSE_LABELS[mode], ", ".join(res["difficulties"])))
            print_warnings(res["warnings"])
            print("\n✅ Listo. Archivos creados:")
            for c in created:
                print("  • " + c)
    except (ConvertError, OSError) as e:
        print("\n❌ Error: %s" % e)
        return 1
    return 0


# ----------------------------------------------------------------- interfaz gráfica (tkinter / customtkinter)
class ChartConverterApp:
    """Ventana con tkinter normal. ChartConverterCTkApp la hereda y solo cambia el aspecto (customtkinter)."""
    BG, PANEL, FG, MUTED = "#14161c", "#1e222b", "#e8eaf2", "#8b93a7"
    ACCENT, OK, WARN, ERR = "#ff4fa3", "#4ade80", "#fbbf24", "#f87171"
    PAD = 0      # margen horizontal de lo que va dentro de cada sección
    IPADY = 4    # alto extra de las cajas de texto

    def __init__(self, root, tk, filedialog, messagebox):
        self.root, self.tk, self.fd, self.mb = root, tk, filedialog, messagebox
        self.android = is_android()
        self.files = []
        self._last_fm = False
        self._mode_widgets = []
        self.direction = tk.StringVar(value="normal")
        self.mode = tk.StringVar(value="psych")
        self.camera = tk.BooleanVar(value=True)
        self.zoom = tk.BooleanVar(value=True)
        self.album_on = tk.BooleanVar(value=False)
        self.album_txt = tk.StringVar(value="")
        self.sticker_on = tk.BooleanVar(value=False)
        self.sticker_txt = tk.StringVar(value="")
        self.typed = tk.StringVar(value="")
        self.out_dir = tk.StringVar(value="")
        self.inst = tk.StringVar(value="")
        self.opp = tk.StringVar(value="")
        self.ply = tk.StringVar(value="")

        root.title("Chart Converter — Panchito & Deiby")
        self._style_root()
        if not self.android:
            try:
                root.geometry("780x900")
                root.minsize(520, 560)
            except Exception:
                pass
        self._set_fonts()
        self._build()
        self.on_direction_change()
        self.log("Listo. Agrega tus charts y pulsa CONVERTIR.", "muted")
        self._startup_note()

    def _startup_note(self):
        self.log("Tip: instala «customtkinter» (pip) para un aspecto más moderno.", "muted")

    # ---- piezas visuales (las que cambia la versión customtkinter)
    def _style_root(self):
        self.root.configure(bg=self.BG)

    def _set_fonts(self):
        try:
            import tkinter.font as tkfont
            size = 13 if self.android else 10
            for n in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkFixedFont"):
                tkfont.nametofont(n).configure(size=size)
        except Exception:
            pass

    def _pk(self, w, fill="x", **kw):
        kw.setdefault("padx", self.PAD)
        w.pack(fill=fill, **kw)
        return w

    def _frame(self, parent):
        return self.tk.Frame(parent, bg=self.PANEL)

    def _label(self, parent, text, color=None, size=None, bold=False, wrap=0, bg=None):
        kw = {}
        if size or bold:
            kw["font"] = ("TkDefaultFont", size or (13 if self.android else 10), "bold" if bold else "normal")
        return self.tk.Label(parent, text=text, bg=bg or self.PANEL, fg=color or self.FG, anchor="w", justify="left", wraplength=wrap, **kw)

    def _btn(self, parent, text, cmd, accent=False):
        return self.tk.Button(parent, text=text, command=cmd, relief="flat", bd=0, padx=10, pady=10 if self.android else 6,
                              bg=self.ACCENT if accent else "#2b3140", fg="#ffffff", activebackground="#ff7bb8" if accent else "#3a4256",
                              activeforeground="#ffffff", cursor="hand2")

    def _check(self, parent, text, var, cmd=None):
        return self.tk.Checkbutton(parent, text=text, variable=var, command=cmd, bg=self.PANEL, fg=self.FG, selectcolor=self.BG,
                                   activebackground=self.PANEL, activeforeground=self.FG, anchor="w")

    def _radio(self, parent, text, var, value, cmd):
        return self.tk.Radiobutton(parent, text=text, variable=var, value=value, command=cmd, bg=self.PANEL, fg=self.FG,
                                   selectcolor=self.BG, activebackground=self.PANEL, activeforeground=self.FG, anchor="w")

    def _entry(self, parent, var, placeholder=None):
        return self.tk.Entry(parent, textvariable=var, bg=self.BG, fg=self.FG, insertbackground=self.FG, relief="flat",
                             highlightthickness=1, highlightbackground="#3a4256", highlightcolor=self.ACCENT)

    def _section(self, title):
        f = self.tk.LabelFrame(self.body, text="  %s  " % title, bg=self.PANEL, fg=self.ACCENT, bd=1, relief="groove", padx=10, pady=8)
        f.pack(fill="x", padx=12, pady=6)
        return f

    def _scroll_body(self):
        tk = self.tk
        outer = tk.Frame(self.root, bg=self.BG)
        outer.pack(fill="both", expand=True)
        canvas = tk.Canvas(outer, bg=self.BG, highlightthickness=0)
        sb = tk.Scrollbar(outer, orient="vertical", command=canvas.yview, width=24 if self.android else 14)
        canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        body = tk.Frame(canvas, bg=self.BG)
        win = canvas.create_window((0, 0), window=body, anchor="nw")
        body.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))

        def wheel(e):
            step = -1 if (getattr(e, "delta", 0) > 0 or getattr(e, "num", 0) == 4) else 1
            canvas.yview_scroll(step, "units")
        for ev in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.root.bind_all(ev, wheel)
        return body

    def _make_listbox(self, parent):
        tk = self.tk
        lf = tk.Frame(parent, bg=self.PANEL)
        self._pk(lf, pady=4)
        lb = tk.Listbox(lf, height=6, selectmode="extended", bg=self.BG, fg=self.FG, selectbackground=self.ACCENT,
                        highlightthickness=1, highlightbackground="#3a4256", relief="flat", activestyle="none")
        sb = tk.Scrollbar(lf, orient="vertical", command=lb.yview)
        lb.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        lb.pack(side="left", fill="both", expand=True)
        return lb

    def _make_log(self, parent):
        tk = self.tk
        lf = tk.Frame(parent, bg=self.PANEL)
        self._pk(lf, fill="both", expand=True)
        tx = tk.Text(lf, height=12, wrap="word", bg=self.BG, fg=self.FG, relief="flat", highlightthickness=1,
                     highlightbackground="#3a4256", state="disabled")
        sb = tk.Scrollbar(lf, orient="vertical", command=tx.yview)
        tx.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        tx.pack(side="left", fill="both", expand=True)
        for tag, color in self._tag_colors():
            tx.tag_configure(tag, foreground=color)
        return tx

    def _tag_colors(self):
        return (("ok", self.OK), ("warn", self.WARN), ("err", self.ERR), ("muted", self.MUTED), ("head", self.ACCENT))

    # ---- construcción
    def _build(self):
        self.body = self._scroll_body()
        self._label(self.body, "CHART CONVERTER", color=self.ACCENT, size=22 if self.android else 18, bold=True, bg=self.BG).pack(pady=(14, 0))
        self._label(self.body, "By Panchito Manriquez & Deiby [GamerCB]", color=self.MUTED, bg=self.BG).pack(pady=(0, 6))

        # 1) dirección
        s = self._section("Dirección de la conversión")
        for val, txt in (("normal", "➡ Normal: Otros → V Slice"), ("inversa", "🔄 Inversa: V Slice → Otros")):
            self._pk(self._radio(s, txt, self.direction, val, self.on_direction_change), pady=2)

        # 2) formato
        self.mode_box = self._section("Formato")
        self.mode_inner = self._frame(self.mode_box)
        self._pk(self.mode_inner)

        # 3) archivos
        s = self._section("Archivos")
        self.files_hint = self._label(s, "", color=self.MUTED, wrap=640)
        self._pk(self.files_hint)
        self.listbox = self._make_listbox(s)
        row = self._frame(s)
        self._pk(row, pady=2)
        for txt, cmd in (("＋ Archivos…", self.add_files), ("＋ Carpeta…", self.add_folder), ("Quitar", self.remove_selected), ("Limpiar", self.clear_files)):
            self._btn(row, txt, cmd).pack(side="left", padx=(0, 6), pady=2)
        self._pk(self._label(s, "…o escribe / pega una ruta (útil en Android):", color=self.MUTED), pady=(6, 0))
        row = self._frame(s)
        self._pk(row)
        e = self._entry(row, self.typed)
        e.pack(side="left", fill="x", expand=True, ipady=self.IPADY)
        try:
            e.bind("<Return>", lambda ev: self.add_typed())
        except Exception:
            pass
        self._btn(row, "Añadir", self.add_typed).pack(side="left", padx=(6, 0))

        # 4) opciones
        s = self._section("Eventos incluidos")
        self._pk(self._check(s, "Eventos de cámara (FocusCamera)", self.camera), pady=2)
        self._pk(self._check(s, "Eventos de zoom (ZoomCamera)", self.zoom), pady=2)
        self.fwd_extra = self._section("Metadata extra (solo conversión normal)")
        for var, txt, tv, ph in ((self.album_on, "Activar Álbum Roll", self.album_txt, "Nombre del álbum (ej: Vol 1)"),
                                 (self.sticker_on, "Activar Sticker Pack", self.sticker_txt, "Nombre de tus stickers")):
            self._pk(self._check(self.fwd_extra, txt, var), pady=2)
            self._pk(self._entry(self.fwd_extra, tv, ph), pady=(0, 6), ipady=self.IPADY)

        # 5) salida
        self.out_box = self._section("Carpeta de salida")
        row = self._frame(self.out_box)
        self._pk(row)
        self._entry(row, self.out_dir, "Vacío = automática").pack(side="left", fill="x", expand=True, ipady=self.IPADY)
        self._btn(row, "Examinar…", self.pick_out).pack(side="left", padx=(6, 0))
        self._pk(self._label(self.out_box, "Vacío = carpeta «ChartConverter_out» junto al primer archivo.", color=self.MUTED, wrap=640))

        # 6) acciones
        act = self.tk.Frame(self.body, bg=self.BG)
        act.pack(fill="x", padx=12, pady=8)
        self.convert_btn = self._btn(act, "✨  CONVERTIR  ✨", self.on_convert, accent=True)
        self.convert_btn.pack(fill="x", pady=(0, 6))
        self._btn(act, "📂 Abrir carpeta de salida", self.open_out).pack(fill="x")

        # 7) fnfc
        self.fnfc_box = self._section("Comprimir a FNF Classic (.fnfc)")
        for label, var in (("Inst.ogg  (OBLIGATORIO)", self.inst), ("Voices-Oponente.ogg  (opcional)", self.opp), ("Voices-Jugador.ogg  (opcional)", self.ply)):
            self._pk(self._label(self.fnfc_box, label), pady=(4, 0))
            row = self._frame(self.fnfc_box)
            self._pk(row)
            self._entry(row, var, "Ruta del .ogg").pack(side="left", fill="x", expand=True, ipady=self.IPADY)
            self._btn(row, "…", lambda v=var: self.pick_audio(v)).pack(side="left", padx=(6, 0))
        self._pk(self._btn(self.fnfc_box, "💿 GENERAR PACK .FNFC", self.on_fnfc), pady=(8, 0))

        # 8) registro
        self.log_box = self._section("Registro")
        self.logtext = self._make_log(self.log_box)
        self._btn(self.log_box, "Borrar registro", self.clear_log).pack(anchor="e", padx=self.PAD, pady=(6, 0))

    # ---- registro
    def log(self, msg, tag=None):
        try:
            self.logtext.configure(state="normal")
            if tag:
                self.logtext.insert("end", msg + "\n", tag)
            else:
                self.logtext.insert("end", msg + "\n")
            self.logtext.see("end")
            self.logtext.configure(state="disabled")
        except Exception:
            print(msg)

    def clear_log(self):
        self.logtext.configure(state="normal")
        self.logtext.delete("1.0", "end")
        self.logtext.configure(state="disabled")

    # ---- estado según dirección / modo
    def exts(self):
        if self.direction.get() == "inversa":
            return (".json", ".fnfc", ".zip")
        return (".fnmm",) if self.mode.get() == "funkinmaker" else (".json",)

    def on_direction_change(self):
        fwd = self.direction.get() == "normal"
        labels = FORWARD_LABELS if fwd else INVERSE_LABELS
        for w in self._mode_widgets:
            try:
                w.destroy()
            except Exception:
                pass
        self._mode_widgets = []
        self.mode.set("psych" if fwd else "psych_v1")
        for key, txt in labels.items():
            r = self._radio(self.mode_inner, txt, self.mode, key, self.on_mode_change)
            r.pack(fill="x", pady=2)
            self._mode_widgets.append(r)
        for frame, before in ((self.fwd_extra, self.out_box), (self.fnfc_box, self.log_box)):
            frame.pack_forget()
            if fwd:
                frame.pack(fill="x", padx=12, pady=6, before=before)
        self._last_fm = False
        self.clear_files()
        self._update_hint()

    def on_mode_change(self):
        fm = self.mode.get() == "funkinmaker"
        if fm != self._last_fm:
            self._last_fm = fm
            self.clear_files()  # distintas extensiones: se empieza de cero
        self._update_hint()

    def _update_hint(self):
        ex = " / ".join("*" + e for e in self.exts())
        if self.direction.get() == "normal":
            txt = "Sube un archivo por dificultad (ej. cancion-easy.json, cancion-hard.json). Tipos: %s. El events.json de Psych también vale." % ex
        else:
            txt = "Sube el -chart.json y el -metadata.json de V Slice, o directamente un .fnfc / .zip. Tipos: %s." % ex
        self.files_hint.configure(text=txt)

    # ---- archivos
    def _refresh_list(self):
        self.listbox.delete(0, "end")
        for p in self.files:
            self.listbox.insert("end", os.path.basename(p))

    def _add(self, paths):
        known, added = set(self.files), 0
        for p in paths:
            if p not in known:
                known.add(p)
                self.files.append(p)
                added += 1
        self._refresh_list()
        if added:
            self.log("+ %d archivo(s) añadido(s) (%d en total)." % (added, len(self.files)), "muted")
        elif paths:
            self.log("Esos archivos ya estaban en la lista.", "muted")
        else:
            self.log("No se añadió nada: revisa que el tipo sea %s." % " / ".join(self.exts()), "warn")

    def add_files(self):
        ex = self.exts()
        types = [("Charts", " ".join("*" + e for e in ex)), ("Todos", "*.*")]
        try:
            picked = self.fd.askopenfilenames(title="Elige los archivos", filetypes=types)
        except Exception as e:
            self.log("No se pudo abrir el selector (%s). Escribe la ruta abajo." % e, "warn")
            return
        if picked:
            self._add(expand_paths(list(picked), ex))

    def add_folder(self):
        try:
            d = self.fd.askdirectory(title="Elige una carpeta")
        except Exception as e:
            self.log("No se pudo abrir el selector (%s). Escribe la ruta abajo." % e, "warn")
            return
        if d:
            self._add(expand_paths([d], self.exts()))

    def add_typed(self):
        txt = self.typed.get().strip()
        if not txt:
            return
        self._add(expand_paths([txt], self.exts()))
        self.typed.set("")

    def remove_selected(self):
        for i in sorted(self.listbox.curselection(), reverse=True):
            if 0 <= i < len(self.files):
                del self.files[i]
        self._refresh_list()

    def clear_files(self):
        self.files = []
        self._refresh_list()

    def pick_out(self):
        try:
            d = self.fd.askdirectory(title="Carpeta de salida")
        except Exception as e:
            self.log("No se pudo abrir el selector (%s). Escribe la ruta a mano." % e, "warn")
            return
        if d:
            self.out_dir.set(d)

    def pick_audio(self, var):
        try:
            p = self.fd.askopenfilename(title="Elige un .ogg", filetypes=[("Audio OGG", "*.ogg *.oga"), ("Todos", "*.*")])
        except Exception as e:
            self.log("No se pudo abrir el selector (%s). Escribe la ruta a mano." % e, "warn")
            return
        if p:
            var.set(p)

    def open_out(self):
        p = self._out_path()
        if not p or not os.path.isdir(p):
            self.log("La carpeta de salida todavía no existe: convierte primero.", "warn")
            return
        try:
            import subprocess
            if sys.platform.startswith("win"):
                os.startfile(p)  # noqa
            elif sys.platform == "darwin":
                subprocess.Popen(["open", p])
            else:
                subprocess.Popen(["xdg-open", p])
        except Exception:
            self.log("Carpeta de salida: " + p, "muted")

    # ---- conversión
    def _out_path(self):
        o = self.out_dir.get().strip()
        if o:
            return os.path.expanduser(o)
        return default_out_dir(self.files[0]) if self.files else ""

    def _convert(self):
        if not self.files:
            raise ConvertError("Agrega al menos un archivo.")
        paths, mode = list(self.files), self.mode.get()
        cam, zm, out = self.camera.get(), self.zoom.get(), self._out_path()
        if self.direction.get() == "normal":
            album = (self.album_txt.get().strip() or "Custom Album") if self.album_on.get() else None
            sticker = (self.sticker_txt.get().strip() or "Custom Stickers") if self.sticker_on.get() else None
            res = run_forward(paths, mode, cam, zm, album, sticker)
            created = write_pack(out, "%s_VSlice_Pack" % res["songKey"], res["files"])
            head = "Canción: %s" % res["songKey"]
        else:
            res = run_inverse(paths, mode, cam, zm)
            created = write_pack(out, "%s_%s_Pack" % (res["songKey"], INVERSE_SUFFIX[mode]), res["files"])
            head = "Canción: %s | Destino: %s | Dificultades: %s" % (res["songName"], INVERSE_LABELS[mode], ", ".join(res["difficulties"]))
        return res, created, out, head

    def _report(self, res, created, head):
        self.log(head, "head")
        for w in res["warnings"]:
            self.log("⚠ " + w, "warn")
        self.log("✅ Listo. Archivos creados:", "ok")
        for c in created:
            self.log("  • " + c, "ok")

    def _guarded(self, fn):
        self.convert_btn.configure(state="disabled")
        try:
            self.root.update_idletasks()
        except Exception:
            pass
        try:
            return fn()
        except (ConvertError, OSError) as e:
            self.log("❌ " + str(e), "err")
            try:
                self.mb.showerror("Chart Converter", str(e))
            except Exception:
                pass
        except Exception as e:  # error inesperado: se muestra en el registro en vez de cerrar la app
            import traceback
            self.log("❌ Error inesperado: %s\n%s" % (e, traceback.format_exc()), "err")
        finally:
            self.convert_btn.configure(state="normal")
        return None

    def on_convert(self):
        def go():
            res, created, out, head = self._convert()
            self._report(res, created, head)
        self._guarded(go)

    def on_fnfc(self):
        def go():
            if self.direction.get() != "normal":
                raise ConvertError("El .fnfc solo se genera en la conversión normal (→ V Slice).")
            if not self.files:
                raise ConvertError("Agrega al menos un archivo.")
            inst = self.inst.get().strip()
            if not inst:
                raise ConvertError("Falta Inst.ogg (es obligatorio para el .fnfc).")
            # se reconvierte para reflejar los interruptores actuales (cámara, zoom, álbum, stickers)
            res, created, out, head = self._convert()
            self._report(res, created, head)
            f = write_fnfc(out, res["songKey"], res["files"], inst, self.opp.get().strip() or None, self.ply.get().strip() or None)
            self.log("✅ .fnfc creado: " + f, "ok")
        self._guarded(go)


class ChartConverterCTkApp(ChartConverterApp):
    """Misma ventana con customtkinter: esquinas redondeadas, botones modernos y tema oscuro."""
    PAD = 14
    IPADY = 0

    def __init__(self, root, tk, filedialog, messagebox, ctk):
        self.ctk = ctk
        super().__init__(root, tk, filedialog, messagebox)

    def _startup_note(self):
        self.log("Aspecto moderno activado (customtkinter).", "muted")

    def _style_root(self):
        self.ctk.set_appearance_mode("dark")
        try:
            self.ctk.set_default_color_theme("blue")
        except Exception:
            pass
        self.root.configure(fg_color=self.BG)

    def _set_fonts(self):
        size = 15 if self.android else 13
        self.font = self.ctk.CTkFont(size=size)
        self.font_bold = self.ctk.CTkFont(size=size, weight="bold")
        self.font_title = self.ctk.CTkFont(size=26 if self.android else 24, weight="bold")

    def _frame(self, parent):
        return self.ctk.CTkFrame(parent, fg_color="transparent", corner_radius=0)

    def _label(self, parent, text, color=None, size=None, bold=False, wrap=0, bg=None):
        font = self.font_title if (size and size >= 18) else (self.font_bold if bold else self.font)
        return self.ctk.CTkLabel(parent, text=text, text_color=color or self.FG, font=font, anchor="w", justify="left", wraplength=wrap)

    def _btn(self, parent, text, cmd, accent=False):
        return self.ctk.CTkButton(parent, text=text, command=cmd, font=self.font_bold if accent else self.font, corner_radius=10,
                                  height=46 if self.android else 36, fg_color=self.ACCENT if accent else "#2b3140",
                                  hover_color="#ff7bb8" if accent else "#3a4256", text_color="#ffffff")

    def _check(self, parent, text, var, cmd=None):
        return self.ctk.CTkCheckBox(parent, text=text, variable=var, command=cmd, font=self.font, fg_color=self.ACCENT,
                                    hover_color="#ff7bb8", border_color="#3a4256", checkmark_color="#ffffff")

    def _radio(self, parent, text, var, value, cmd):
        return self.ctk.CTkRadioButton(parent, text=text, variable=var, value=value, command=cmd, font=self.font,
                                       fg_color=self.ACCENT, hover_color="#ff7bb8", border_color="#3a4256")

    def _entry(self, parent, var, placeholder=None):
        kw = {"placeholder_text": placeholder} if placeholder else {}
        return self.ctk.CTkEntry(parent, textvariable=var, font=self.font, corner_radius=8, height=40 if self.android else 32,
                                 fg_color=self.BG, border_color="#3a4256", text_color=self.FG, **kw)

    def _section(self, title):
        ctk = self.ctk
        f = ctk.CTkFrame(self.body, fg_color=self.PANEL, corner_radius=14)
        f.pack(fill="x", padx=12, pady=6)
        ctk.CTkLabel(f, text=title, text_color=self.ACCENT, font=self.font_bold, anchor="w").pack(fill="x", padx=self.PAD, pady=(10, 6))
        return f

    def _scroll_body(self):
        sf = self.ctk.CTkScrollableFrame(self.root, fg_color=self.BG, corner_radius=0)
        sf.pack(fill="both", expand=True)
        return sf

    def _make_listbox(self, parent):
        ctk, tk = self.ctk, self.tk
        lf = ctk.CTkFrame(parent, fg_color=self.BG, corner_radius=10)
        self._pk(lf, pady=4)
        lb = tk.Listbox(lf, height=6, selectmode="extended", bg=self.BG, fg=self.FG, selectbackground=self.ACCENT, bd=0,
                        highlightthickness=0, relief="flat", activestyle="none", font=("TkDefaultFont", 14 if self.android else 11))
        sb = ctk.CTkScrollbar(lf, command=lb.yview)
        lb.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y", padx=(0, 4), pady=6)
        lb.pack(side="left", fill="both", expand=True, padx=(10, 0), pady=8)
        return lb

    def _make_log(self, parent):
        tx = self.ctk.CTkTextbox(parent, height=240, wrap="word", font=self.font, fg_color=self.BG, text_color=self.FG,
                                 corner_radius=10, state="disabled")
        self._pk(tx, fill="both", expand=True)
        for tag, color in self._tag_colors():
            tx.tag_config(tag, foreground=color)  # CTkTextbox usa tag_config (no tag_configure)
        return tx


def launch_gui(simple=False):
    """Abre la ventana. Orden: customtkinter -> tkinter normal -> consola."""
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox
    except Exception as e:
        print("No se pudo cargar tkinter (%s). Abriendo el modo consola..." % e)
        return interactive()
    ctk = None
    if not simple:
        try:
            import customtkinter as ctk
        except Exception:
            ctk = None
    root = None
    if ctk is not None:
        try:
            root = ctk.CTk()
            ChartConverterCTkApp(root, tk, filedialog, messagebox, ctk)
        except Exception as e:
            print("customtkinter no funcionó aquí (%s). Usando tkinter normal..." % e)
            try:
                root.destroy()
            except Exception:
                pass
            root = None
    if root is None:
        try:
            root = tk.Tk()
        except Exception as e:  # sin pantalla (SSH, servidor...)
            print("No se pudo abrir la ventana (%s). Abriendo el modo consola..." % e)
            return interactive()
        ChartConverterApp(root, tk, filedialog, messagebox)
    root.mainloop()
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Chart Converter (Psych / Kade / Codename / Funkin Maker ⇄ V Slice)")
    sub = ap.add_subparsers(dest="cmd")
    for name, modes in (("normal", list(FORWARD_LABELS)), ("inversa", list(INVERSE_LABELS))):
        p = sub.add_parser(name, help="Otros → V Slice" if name == "normal" else "V Slice → Otros")
        p.add_argument("-m", "--modo", required=True, choices=modes)
        p.add_argument("archivos", nargs="+")
        p.add_argument("-o", "--salida", help="carpeta de salida (por defecto ./ChartConverter_out junto al primer archivo)")
        p.add_argument("--sin-camara", action="store_true")
        p.add_argument("--sin-zoom", action="store_true")
        if name == "normal":
            p.add_argument("--album")
            p.add_argument("--sticker")
            p.add_argument("--fnfc", action="store_true", help="generar también un .fnfc (requiere --inst)")
            p.add_argument("--inst")
            p.add_argument("--opp")
            p.add_argument("--ply")
    pg = sub.add_parser("gui", help="abrir la interfaz gráfica (es lo que pasa sin argumentos)")
    pg.add_argument("--simple", action="store_true", help="forzar tkinter normal (sin customtkinter)")
    sub.add_parser("consola", help="modo interactivo por consola (sin ventana)")
    args = ap.parse_args(argv)
    if args.cmd == "consola":
        return interactive()
    if not args.cmd or args.cmd == "gui":
        return launch_gui(simple=bool(getattr(args, "simple", False)))

    exts = (".fnmm",) if args.cmd == "normal" and args.modo == "funkinmaker" else ((".json",) if args.cmd == "normal" else (".json", ".fnfc", ".zip"))
    paths = expand_paths(args.archivos, exts)
    if not paths:
        print("❌ No hay archivos válidos (se esperaban %s)." % "/".join(exts))
        return 1
    out_dir = args.salida or default_out_dir(paths[0])
    try:
        if args.cmd == "normal":
            res = run_forward(paths, args.modo, not args.sin_camara, not args.sin_zoom, args.album, args.sticker)
            created = write_pack(out_dir, "%s_VSlice_Pack" % res["songKey"], res["files"])
            if args.fnfc:
                created.append(write_fnfc(out_dir, res["songKey"], res["files"], args.inst, args.opp, args.ply))
        else:
            res = run_inverse(paths, args.modo, not args.sin_camara, not args.sin_zoom)
            created = write_pack(out_dir, "%s_%s_Pack" % (res["songKey"], INVERSE_SUFFIX[args.modo]), res["files"])
    except (ConvertError, OSError) as e:
        print("❌ Error: %s" % e)
        return 1
    print_warnings(res["warnings"])
    print("✅ Listo:")
    for c in created:
        print("  • " + c)
    return 0


if __name__ == "__main__":
    sys.exit(main())
