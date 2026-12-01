"""Bandes, modes et utilitaires de fréquence (fréquences en kHz)."""

# (nom, début kHz, fin kHz, fréquence par défaut kHz)
BANDS = [
    ("160m", 1800, 2000, 1840),
    ("80m", 3500, 4000, 3650),
    ("60m", 5060, 5450, 5355),
    ("40m", 7000, 7300, 7150),
    ("30m", 10100, 10150, 10120),
    ("20m", 14000, 14350, 14250),
    ("17m", 18068, 18168, 18130),
    ("15m", 21000, 21450, 21250),
    ("12m", 24890, 24990, 24940),
    ("10m", 28000, 29700, 28400),
    ("6m", 50000, 54000, 50150),
    ("4m", 70000, 71000, 70200),
    ("2m", 144000, 148000, 144300),
    ("70cm", 420000, 450000, 432200),
    ("23cm", 1240000, 1300000, 1296200),
]
BAND_NAMES = [b[0] for b in BANDS]

MODES = ["SSB", "CW", "FM", "AM", "FT8", "FT4", "RTTY", "PSK31", "JS8", "SSTV", "DATA"]

# Correspondance mode -> (MODE ADIF, SUBMODE ADIF)
ADIF_MODES = {
    "SSB": ("SSB", None),
    "CW": ("CW", None),
    "FM": ("FM", None),
    "AM": ("AM", None),
    "FT8": ("FT8", None),
    "FT4": ("MFSK", "FT4"),
    "RTTY": ("RTTY", None),
    "PSK31": ("PSK", "PSK31"),
    "JS8": ("MFSK", "JS8"),
    "SSTV": ("SSTV", None),
    "DATA": ("DATA", None),
}

DIGITAL_MODES = {"FT8", "FT4", "RTTY", "PSK31", "JS8", "DATA"}


# ---------------------------------------------------------------------------
# Limites des bandes radioamateur selon la région IARU de l'opérateur (kHz)
#   Région 1 : Europe, Afrique, Moyen-Orient, Russie ; Région 2 : Amériques ; Région 3 : Asie-Pacifique.
# Le 4 m (70 MHz) n'existe qu'en Région 1 (et pas dans tous les pays) ; le 6 m est limité à 50–52 MHz
# dans la plupart des pays de la Région 1, dont la France.
# ---------------------------------------------------------------------------
REGION_BANDS = {
    1: {"160m": (1810, 2000), "80m": (3500, 3800), "60m": (5351.5, 5366.5), "40m": (7000, 7200),
        "30m": (10100, 10150), "20m": (14000, 14350), "17m": (18068, 18168), "15m": (21000, 21450),
        "12m": (24890, 24990), "10m": (28000, 29700), "6m": (50000, 52000), "4m": (70000, 70500),
        "2m": (144000, 146000), "70cm": (430000, 440000), "23cm": (1240000, 1300000)},
    2: {"160m": (1800, 2000), "80m": (3500, 4000), "60m": (5330, 5410), "40m": (7000, 7300),
        "30m": (10100, 10150), "20m": (14000, 14350), "17m": (18068, 18168), "15m": (21000, 21450),
        "12m": (24890, 24990), "10m": (28000, 29700), "6m": (50000, 54000),
        "2m": (144000, 148000), "70cm": (420000, 450000), "23cm": (1240000, 1300000)},
    3: {"160m": (1800, 2000), "80m": (3500, 3900), "60m": (5351.5, 5366.5), "40m": (7000, 7300),
        "30m": (10100, 10150), "20m": (14000, 14350), "17m": (18068, 18168), "15m": (21000, 21450),
        "12m": (24890, 24990), "10m": (28000, 29700), "6m": (50000, 54000),
        "2m": (144000, 148000), "70cm": (430000, 440000), "23cm": (1240000, 1300000)},
}
REGION_LABELS = {1: "Région 1 (Europe, Afrique, Moyen-Orient)", 2: "Région 2 (Amériques)",
                 3: "Région 3 (Asie, Océanie)"}

# Pays d'Asie (au sens DXCC) qui appartiennent à la Région 1
_ASIA_R1 = ("russia", "kazakhstan", "uzbekistan", "kyrgyzstan", "tajikistan", "turkmenistan", "mongolia",
            "georgia", "armenia", "azerbaijan", "turkey", "cyprus", "israel", "palestine", "jordan", "lebanon",
            "syria", "iraq", "kuwait", "saudi arabia", "bahrain", "qatar", "united arab emirates", "oman",
            "yemen", "sovereign base areas")


def region_for_dxcc(entity):
    """Région IARU d'après la fiche DXCC (continent et nom de pays)."""
    if not entity:
        return None
    cont = (entity.get("cont") or "").upper()
    if cont in ("EU", "AF"):
        return 1
    if cont in ("NA", "SA"):
        return 2
    if cont == "OC":
        return 3
    if cont == "AS":
        name = (entity.get("name") or "").lower()
        return 1 if any(k in name for k in _ASIA_R1) else 3
    return None


def region_for_latlon(lat, lon):
    """Estimation grossière (quand l'indicatif ne suffit pas)."""
    if lon < -25:
        return 2
    if lon <= 42 or (lat >= 40 and lon <= 90):
        return 1
    return 3


def bands_for_region(region):
    r = REGION_BANDS.get(region or 1, REGION_BANDS[1])
    return [b for b in BAND_NAMES if b in r]


def region_limits(band, region):
    return REGION_BANDS.get(region or 1, REGION_BANDS[1]).get(band)


def band_in_region(khz, region):
    """Nom de la bande si la fréquence est autorisée dans la région, sinon None."""
    if not khz:
        return None
    for name, (lo, hi) in REGION_BANDS.get(region or 1, REGION_BANDS[1]).items():
        if lo <= khz <= hi:
            return name
    return None


def out_of_region_message(khz, region):
    """Explication claire quand une fréquence n'est pas autorisée dans la région."""
    mhz = f"{khz / 1000:.3f} MHz"
    band = band_for_freq(khz)
    lim = region_limits(band, region) if band else None
    if lim:
        return (f"{mhz} est hors de la bande {band} en Région {region} "
                f"({lim[0] / 1000:.3f} – {lim[1] / 1000:.3f} MHz)")
    if band:
        return f"La bande {band} n'est pas attribuée aux radioamateurs en Région {region}"
    return f"{mhz} n'est pas une fréquence radioamateur"


def band_for_freq(khz):
    if not khz:
        return None
    for name, lo, hi, _ in BANDS:
        if lo <= khz <= hi:
            return name
    return None


def default_freq_for_band(band):
    for name, _, _, default in BANDS:
        if name == band:
            return default
    return None


def default_rst(mode):
    if mode in ("CW", "RTTY", "PSK31"):
        return "599"
    if mode in ("FT8", "FT4", "JS8"):
        return "-10"
    return "59"


def fmt_freq(khz):
    """14250.0 -> '14.250.0' style PoLo (MHz.kHz)."""
    if not khz:
        return "—"
    mhz = int(khz // 1000)
    rest = khz - mhz * 1000
    if abs(rest - round(rest)) < 1e-6:
        return f"{mhz}.{int(round(rest)):03d}"
    return f"{mhz}.{rest:07.3f}".rstrip("0").rstrip(".")


def normalize_band(text):
    t = text.strip().lower()
    for name in BAND_NAMES:
        if t == name.lower():
            return name
    return None
