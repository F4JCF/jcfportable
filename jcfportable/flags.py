"""Correspondance nom de pays → code de drapeau (sans Qt : sert au PC et à Android)."""
import json
from functools import lru_cache
from pathlib import Path

FLAGS = Path(__file__).resolve().parent / "assets" / "flags"


@lru_cache(maxsize=1)
def _countries():
    try:
        return json.loads((FLAGS / "countries.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# Noms de la base DXCC (cty.csv) sans équivalent direct dans la liste des pays
_CTY = {
    "fed. rep. of germany": "de", "european russia": "ru", "asiatic russia": "ru", "kaliningrad": "ru",
    "england": "gb-eng", "scotland": "gb-sct", "wales": "gb-wls", "northern ireland": "gb-nir",
    "isle of man": "im", "guernsey": "gg", "jersey": "je", "shetland islands": "gb-sct",
    "corsica": "fr", "sardinia": "it", "sicily": "it", "balearic is.": "es", "canary is.": "es",
    "ceuta & melilla": "es", "azores": "pt", "madeira is.": "pt", "crete": "gr", "dodecanese": "gr",
    "mount athos": "gr", "european turkey": "tr", "asiatic turkey": "tr", "svalbard": "sj", "jan mayen": "sj",
    "aland is.": "ax", "market reef": "ax", "faroe is.": "fo", "united states": "us", "alaska": "us",
    "hawaii": "us", "puerto rico": "pr", "us virgin is.": "vi", "british virgin is.": "vg",
    "republic of korea": "kr", "dpr of korea": "kp", "slovak republic": "sk", "czech republic": "cz",
    "bosnia-herzegovina": "ba", "vatican city": "va", "north macedonia": "mk", "republic of kosovo": "xk",
    "kosovo": "xk", "reunion island": "re", "french guiana": "gf", "martinique": "mq", "guadeloupe": "gp",
    "mayotte": "yt", "new caledonia": "nc", "french polynesia": "pf", "st. pierre & miquelon": "pm",
    "wallis & futuna is.": "wf", "saint martin": "mf", "st. barthelemy": "bl", "sint maarten": "sx",
    "curacao": "cw", "bonaire": "bq", "aruba": "aw", "greenland": "gl", "gibraltar": "gi",
    "trinidad & tobago": "tt", "antigua & barbuda": "ag", "st. kitts & nevis": "kn", "st. lucia": "lc",
    "st. vincent": "vc", "cape verde": "cv", "cote d'ivoire": "ci", "rep. of south sudan": "ss",
    "dem. rep. of the congo": "cd", "republic of the congo": "cg", "timor - leste": "tl", "vietnam": "vn",
    "iran": "ir", "syria": "sy", "laos": "la", "brunei darussalam": "bn", "taiwan": "tw",
    "hong kong": "hk", "macao": "mo", "palestine": "ps", "moldova": "md", "belarus": "by",
    "ukraine": "ua", "russia": "ru", "tanzania": "tz", "bolivia": "bo", "venezuela": "ve",
    "micronesia": "fm", "marshall islands": "mh", "falkland islands": "fk", "monaco": "mc",
}


@lru_cache(maxsize=512)
def flag_code(country):
    """Code du drapeau (« fr », « gb-eng »…) d'après le nom de pays, ou None."""
    if not country:
        return None
    c = country.strip().lower()
    m = _countries()
    code = m.get(c) or _CTY.get(c)
    if not code:
        # noms abrégés de la base DXCC (cty.csv) : « Faroe Is. », « Rep. of Korea »…
        v = c.replace(" is.", " islands").replace(" i.", " island").replace("rep. of ", "republic of ")
        v = v.replace("st. ", "saint ").replace("&", "and")
        code = m.get(v) or m.get(v.replace("saint ", "st. "))
    if not code:
        for name, cc in m.items():
            if c.startswith(name) or name.startswith(c):
                code = cc
                break
    return code


def flag_file(country):
    """Chemin du fichier PNG du drapeau, ou None."""
    code = flag_code(country)
    p = FLAGS / f"{code}.png" if code else None
    return p if p and p.exists() else None
