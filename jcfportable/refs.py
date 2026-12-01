"""Programmes « On The Air » : listes de références hors ligne et saisie abrégée."""
import csv
import io
import json
import re

import requests

from jcfportable import USER_AGENT
from jcfportable.geo import latlon_to_grid

# Seuils de validation d'une activation (nombre de QSO)
PROGRAMS = {
    "POTA": {
        "label": "POTA — Parks On The Air",
        "url": "https://pota.app/all_parks_ext.csv",
        "skip_lines": 0,
        "threshold": 10,
        "kind": "Parc",
        "example": "FR-0123",
    },
    "WWFF": {
        "label": "WWFF — World Wide Flora & Fauna",
        "url": "https://wwff.co/wwff-data/wwff_directory.csv",
        "skip_lines": 0,
        "threshold": 44,
        "kind": "Parc",
        "example": "FFF-0123",
    },
    "SOTA": {
        "label": "SOTA — Summits On The Air",
        "url": "https://www.sotadata.org.uk/summitslist.csv",
        "skip_lines": 1,
        "threshold": 4,
        "kind": "Sommet",
        "example": "F/AM-468",
    },
    "GMA": {
        "label": "GMA — Global Mountain Activity",
        "url": "https://www.cqgma.org/download/summits.csv",
        "skip_lines": 1,
        "threshold": 4,
        "kind": "Référence",
        "example": "F/AM-468",
    },
    "WWBOTA": {
        "label": "WWBOTA — World Wide Bunkers On The Air",
        "url": "https://api.wwbota.org/bunkers/?format=CSV",
        "skip_lines": 0,
        "threshold": 10,
        "kind": "Bunker",
        "example": "B/F-0001",
    },
    "PARC": {
        "label": "PARC — Protected Area Radio Community",
        "api": "parc",            # liste via l'API PARC (clé personnelle)
        "threshold": 10,
        "kind": "Parc",
        "example": "FR-0001",
        "width": 4,
    },
    # Programmes sans liste téléchargeable : saisie manuelle ou import d'un fichier CSV
    "DFCF": {
        "label": "DFCF — Diplôme des Forts et Châteaux de France",
        "manual": True,
        "threshold": 100,
        "note": "100 QSO en HF pour une 1re activation (50 ensuite), 25 en VHF ; 500 m autour du château",
        "kind": "Château",
        "example": "06-001",
        "width": 3,
    },
    "DMF": {
        "label": "DMF — Diplôme des Moulins de France",
        "manual": True,
        "threshold": 100,
        "note": "100 QSO en HF pour une 1re activation (50 ensuite), 25 en VHF ; 500 m autour du moulin",
        "kind": "Moulin",
        "example": "06-001",
        "width": 3,
    },
    "DPLF": {
        "label": "DPLF — Diplôme des phares de France (WLOTA)",
        "manual": True,
        "threshold": None,
        "kind": "Phare",
        "example": "référence DPLF",
        "width": 3,
    },
    "IOTA": {
        "label": "IOTA — Islands On The Air",
        "manual": True,
        "threshold": None,
        "kind": "Île",
        "example": "EU-005",
        "width": 3,
    },
    "ARLHS": {
        "label": "ARLHS — Amateur Radio Lighthouse Society",
        "manual": True,
        "threshold": None,
        "kind": "Phare",
        "example": "FRA-001",
        "width": 3,
    },
    "WCA": {
        "label": "WCA — World Castles Award (COTA)",
        "manual": True,
        "threshold": 50,
        "note": "50 QSO ; 1000 m autour du château",
        "kind": "Château",
        "example": "F-06170",
        "width": 5,
    },
}
PROGRAM_KEYS = list(PROGRAMS.keys())
# Programmes dont on sait lire (et envoyer) les spots
SPOT_PROGRAMS = ["POTA", "WWFF", "SOTA", "GMA", "WWBOTA", "PARC"]


def is_downloadable(program):
    p = PROGRAMS.get(program, {})
    return bool(p.get("url") or p.get("api"))


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _grid(row_grid, lat, lon):
    if row_grid:
        g = row_grid.strip()
        if len(g) >= 6:
            return g[:4].upper() + g[4:6].lower() + g[6:]
        return g.upper()
    if lat is not None and lon is not None and (lat or lon):
        return latlon_to_grid(lat, lon)
    return ""


def _valid_sota(valid_to):
    """ValidTo au format JJ/MM/AAAA ; on garde les sommets encore valides."""
    from datetime import date
    try:
        d, m, y = valid_to.split("/")
        return date(int(y), int(m), int(d)) >= date.today()
    except (ValueError, AttributeError):
        return True


def parse_rows(program, text):
    """Analyse le CSV téléchargé et produit (ref, name, grid, lat, lon, extra_json)."""
    info = PROGRAMS[program]
    lines = text.lstrip("﻿").splitlines()
    lines = lines[info["skip_lines"]:]
    reader = csv.DictReader(io.StringIO("\n".join(lines)))
    reader.fieldnames = [(h or "").strip().lstrip("﻿") for h in (reader.fieldnames or [])]
    for row in reader:
        if program == "POTA":
            ref = (row.get("reference") or "").strip()
            if not ref or row.get("active", "1") not in ("1", "true", "True"):
                continue
            lat, lon = _f(row.get("latitude")), _f(row.get("longitude"))
            yield ref, row.get("name", ""), _grid(row.get("grid"), lat, lon), lat, lon, json.dumps(
                {"location": row.get("locationDesc", "")})
        elif program == "WWFF":
            ref = (row.get("reference") or "").strip().upper()
            if not ref or row.get("status", "active") != "active":
                continue
            lat, lon = _f(row.get("latitude")), _f(row.get("longitude"))
            yield ref, row.get("name", ""), _grid(row.get("iaruLocator"), lat, lon), lat, lon, json.dumps(
                {"program": row.get("program", "")})
        elif program == "SOTA":
            ref = (row.get("SummitCode") or "").strip().upper()
            if not ref or not _valid_sota(row.get("ValidTo")):
                continue
            lat, lon = _f(row.get("Latitude")), _f(row.get("Longitude"))
            yield ref, row.get("SummitName", ""), _grid("", lat, lon), lat, lon, json.dumps(
                {"alt": row.get("AltM"), "points": row.get("Points"), "region": row.get("RegionName")})
        elif program == "GMA":
            ref = (row.get("Reference") or "").strip().upper()
            if not ref:
                continue
            lat, lon = _f(row.get("Latitude")), _f(row.get("Longitude"))
            yield ref, row.get("Name", ""), _grid(row.get("Maidenhead Locator"), lat, lon), lat, lon, json.dumps(
                {"alt": row.get("Height (m)")})
        elif program == "WWBOTA":
            ref = (row.get("Reference") or "").strip().upper()
            if not ref:
                continue
            lat, lon = _f(row.get("Lat")), _f(row.get("Long"))
            yield ref, row.get("Name", ""), _grid(row.get("Maidenhead") or row.get("Locator"), lat, lon), lat, lon, \
                json.dumps({})


def download_program(db, program, progress=None, keys=None):
    """Télécharge la liste d'un programme et la range dans la base. Retourne le nombre de références."""
    if program == "PARC":
        return download_parc(db, (keys or {}).get("parc", ""), progress)
    url = PROGRAMS[program].get("url")
    if not url:
        raise RuntimeError(f"{program} : pas de liste téléchargeable — importez un fichier CSV ou saisissez "
                           "les références à la main")
    if progress:
        progress(0, f"Téléchargement {program}…")
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=120, stream=True)
    resp.raise_for_status()
    chunks = []
    total = int(resp.headers.get("Content-Length") or 0)
    got = 0
    for chunk in resp.iter_content(262144):
        chunks.append(chunk)
        got += len(chunk)
        if progress:
            pct = int(got * 80 / total) if total else min(79, got // 400000)
            progress(pct, f"{program} : {got // 1024} Ko reçus")
    raw = b"".join(chunks)
    text = raw.decode("utf-8", errors="replace")
    if progress:
        progress(85, f"{program} : enregistrement…")
    n = db.replace_refs(program, parse_rows(program, text))
    if n == 0:
        raise RuntimeError(f"Aucune référence {program} trouvée dans le fichier téléchargé")
    from jcfportable.db import iso, now_utc
    db.set_meta(f"refs_updated_{program}", iso(now_utc()))
    if progress:
        progress(100, f"{program} : {n} références")
    return n


# ---------------------------------------------------------------------------
# Saisie abrégée des références (comme PoLo) : « 2518 », « FR123 », « FAM468 »…
# ---------------------------------------------------------------------------
_DIGITS = re.compile(r"^\d{1,6}$")
_PREFIX_DIGITS = re.compile(r"^([A-Z0-9]{1,4}?)[-]?(\d{1,6})$")


# Mise en forme des références saisies à la main, par programme
_NORMALIZE = {
    # « 06001 », « 06-001 », « DFCF 06 001 », « 2A-012 » -> « 06-001 »
    "DFCF": (re.compile(r"^(?:DFCF|DCF)?-?(\d{2}|2A|2B)[-.]?(\d{1,3})$"), lambda m: f"{m[1]}-{int(m[2]):03d}"),
    "DMF": (re.compile(r"^(?:DMF)?-?(\d{2}|2A|2B)[-.]?(\d{1,3})$"), lambda m: f"{m[1]}-{int(m[2]):03d}"),
    "IOTA": (re.compile(r"^(AF|AN|AS|EU|NA|OC|SA)-?(\d{1,3})$"), lambda m: f"{m[1]}-{int(m[2]):03d}"),
    "ARLHS": (re.compile(r"^([A-Z]{3})-?(\d{1,4})([A-Z]?)$"), lambda m: f"{m[1]}-{int(m[2]):03d}{m[3]}"),
    "WCA": (re.compile(r"^([A-Z0-9]{1,3}?)-?(\d{4,5})$"), lambda m: f"{m[1]}-{int(m[2]):05d}"),
}


def expand_ref(db, program, text, default_prefix=""):
    """Transforme une saisie courte en référence complète. Retourne (ref, info) ou (texte_normalisé, None)."""
    t = (text or "").strip().upper().replace(" ", "")
    if not t:
        return "", None
    hit = db.find_ref(program, t)
    if hit:
        return hit["ref"], hit
    width = PROGRAMS.get(program, {}).get("width") or (4 if program in ("POTA", "WWFF", "WWBOTA") else 3)
    if _DIGITS.match(t) and default_prefix:
        cands = db.refs_with_number(program, default_prefix.upper(), int(t))
        if cands:
            return cands[0]["ref"], cands[0]
        # base non téléchargée : on construit quand même la référence
        return f"{default_prefix.upper()}-{int(t):0{width}d}", None
    m = _PREFIX_DIGITS.match(t)
    if m and program in ("POTA", "WWFF", "PARC"):
        cands = db.refs_with_number(program, m.group(1), int(m.group(2)))
        if cands:
            return cands[0]["ref"], cands[0]
    norm = _NORMALIZE.get(program)
    if norm:
        mm = norm[0].match(t)
        if mm:
            ref = norm[1](mm)
            hit = db.find_ref(program, ref)
            return (hit["ref"], hit) if hit else (ref, None)
    return t, None


# ---------------------------------------------------------------------------
# Import d'une liste fournie par l'utilisateur (CSV) pour les programmes sans téléchargement
# ---------------------------------------------------------------------------
_COLS = {
    "ref": ("reference", "référence", "ref", "ref.", "code", "numero", "numéro", "id"),
    "name": ("name", "nom", "designation", "désignation", "libelle", "libellé", "site"),
    "lat": ("lat", "latitude"),
    "lon": ("lon", "lng", "long", "longitude"),
    "grid": ("grid", "locator", "locateur", "qra", "maidenhead"),
}


def import_csv(db, program, path):
    """Importe un fichier CSV (séparateur , ; ou tabulation). Retourne le nombre de références."""
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    sample = text[:5000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    if not rows:
        return 0
    head = [h.strip().lower() for h in rows[0]]
    idx = {}
    for key, names in _COLS.items():
        for i, h in enumerate(head):
            if h in names:
                idx[key] = i
                break
    body = rows[1:] if "ref" in idx else rows
    if "ref" not in idx:
        idx = {"ref": 0, "name": 1}

    def cell(row, key):
        i = idx.get(key)
        return row[i].strip() if i is not None and i < len(row) else ""

    def gen():
        for row in body:
            ref = cell(row, "ref").upper()
            if not ref:
                continue
            lat, lon = _f(cell(row, "lat").replace(",", ".")), _f(cell(row, "lon").replace(",", "."))
            yield ref, cell(row, "name"), _grid(cell(row, "grid"), lat, lon), lat, lon, json.dumps({})

    n = db.replace_refs(program, gen())
    from jcfportable.db import iso, now_utc
    db.set_meta(f"refs_updated_{program}", iso(now_utc()))
    return n


# ---------------------------------------------------------------------------
# PARC : liste des parcs par l'API publique (clé personnelle demandée sur parc-community.com)
# ---------------------------------------------------------------------------
PARC_API = "https://parc-community.com/api/public-api/v1"


def _first(d, *keys):
    for k in keys:
        v = d.get(k)
        if v not in (None, ""):
            return v
    return None


def parc_rows(items):
    for it in items:
        ref = str(_first(it, "reference", "park_reference", "parc_reference", "ref", "code") or "").strip().upper()
        if not ref:
            continue
        lat = _f(_first(it, "latitude", "lat", "center_lat"))
        lon = _f(_first(it, "longitude", "lon", "lng", "center_lon"))
        name = _first(it, "name", "park_name", "title") or ""
        yield ref, str(name), _grid(_first(it, "locator", "grid", "gridsquare") or "", lat, lon), lat, lon, \
            json.dumps({"pota": it.get("pota_reference") or it.get("pota") or ""})


def _items(data):
    if isinstance(data, list):
        return data
    for k in ("parks", "data", "results", "items"):
        if isinstance(data.get(k), list):
            return data[k]
    return []


def download_parc(db, api_key, progress=None, country=""):
    if not api_key:
        raise RuntimeError("Clé API PARC manquante : Réglages → Spots et exports (clé à demander sur "
                           "parc-community.com, page Contact)")
    allrows, offset, limit = [], 0, 10000
    while True:
        params = {"limit": limit, "offset": offset}
        if country:
            params["country"] = country
        r = requests.get(f"{PARC_API}/parks", params=params, timeout=120,
                         headers={"User-Agent": USER_AGENT, "X-API-Key": api_key, "Accept": "application/json"})
        if r.status_code == 401 or r.status_code == 403:
            raise RuntimeError("Clé API PARC refusée")
        r.raise_for_status()
        items = _items(r.json())
        allrows += list(parc_rows(items))
        if progress:
            progress(min(80, 5 + len(allrows) // 3000), f"PARC : {len(allrows)} parcs reçus")
        if len(items) < limit:
            break
        offset += limit
    if progress:
        progress(85, "PARC : enregistrement…")
    n = db.replace_refs("PARC", iter(allrows))
    if n == 0:
        raise RuntimeError("Aucun parc PARC reçu")
    from jcfportable.db import iso, now_utc
    db.set_meta("refs_updated_PARC", iso(now_utc()))
    if progress:
        progress(100, f"PARC : {n} parcs")
    return n


def ref_label(db, program, ref):
    hit = db.find_ref(program, ref)
    if hit and hit.get("name"):
        return f"{hit['ref']} — {hit['name']}"
    return ref
