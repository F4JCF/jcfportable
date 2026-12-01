"""Carte des QSO : points à placer (ma station, correspondants) et sources de fonds de carte.

La carte est dessinée par JCF Portable lui-même (fenêtre « Carte des QSO ») : les morceaux de carte (tuiles)
sont téléchargés par le logiciel, avec son identification, puis gardés sur le PC. Les pages ouvertes dans un
navigateur depuis un fichier étaient refusées par OpenStreetMap et CARTO.
"""
import html
import math

from jcfportable import USER_AGENT
from jcfportable.geo import distance_bearing, grid_to_latlon

TILE_HEADERS = {"User-Agent": f"{USER_AGENT} (+https://github.com/F4JCF/jcfportable)",
                "Referer": "https://github.com/F4JCF/jcfportable"}

# nom affiché -> (clé de dossier, modèle d'adresse, attribution, zoom max)
SOURCES = {
    "Plan (OpenStreetMap)": ("osm", "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
                             "© contributeurs OpenStreetMap", 19),
    "Relief (OpenTopoMap)": ("otm", "https://a.tile.opentopomap.org/{z}/{x}/{y}.png",
                             "© OpenStreetMap, SRTM · style © OpenTopoMap (CC-BY-SA)", 17),
    "Satellite (Esri)": ("esri_sat",
                         "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
                         "Imagerie © Esri, Maxar, Earthstar Geographics", 19),
    "Rues (Esri)": ("esri_street",
                    "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
                    "© Esri, HERE, Garmin, OpenStreetMap", 19),
}
SOURCE_NAMES = list(SOURCES)


def tile_url(source, z, x, y):
    return SOURCES[source][1].format(z=z, x=x, y=y)


# --- projection Web Mercator (pixels à un niveau de zoom donné, tuiles de 256 px) ---
def to_pixels(lat, lon, z):
    lat = max(-85.05, min(85.05, lat))
    n = 256 * (2 ** z)
    x = (lon + 180.0) / 360.0 * n
    s = math.sin(math.radians(lat))
    y = (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n
    return x, y


def to_latlon(x, y, z):
    n = 256 * (2 ** z)
    lon = x / n * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    return lat, lon


def fit_zoom(points, width, height, zmax=12, margin=60):
    """Plus grand zoom qui montre tous les points dans width × height pixels."""
    if not points:
        return 5
    if len(points) == 1:
        return min(zmax, 9)
    for z in range(zmax, 1, -1):
        xs, ys = zip(*(to_pixels(la, lo, z) for la, lo in points))
        if max(xs) - min(xs) <= width - 2 * margin and max(ys) - min(ys) <= height - 2 * margin:
            return z
    return 2


def map_points(op, qsos):
    """Retourne (ma_position ou None, [points]) ; chaque point : lat, lon, call, approx, label (HTML)."""
    from jcfportable import dxcc
    me = grid_to_latlon(op.get("grid"))
    pts = []
    for q in qsos:
        if q.get("deleted"):
            continue
        ll = grid_to_latlon(q.get("their_grid"))
        approx = False
        if not ll:
            e = dxcc.get().lookup(q["call"])
            if not e:
                continue
            ll, approx = (e["lat"], e["lon"]), True
        dist = ""
        if me:
            d, b = distance_bearing(me[0], me[1], ll[0], ll[1])
            dist = f"<br>{'≈ ' if approx else ''}{d:.0f} km, cap {b:.0f}°"
        where = " · ".join(x for x in (q.get("qth"), q.get("country")) if x)
        label = (f"<b>{html.escape(q['call'])}</b> {html.escape(q.get('name') or '')}<br>{html.escape(where)}<br>"
                 f"{q['start'][11:16]} UTC — {q.get('band') or ''} {q.get('mode') or ''}"
                 f"{' — ' + html.escape(q['their_grid']) if q.get('their_grid') else ''}{dist}"
                 + ("<br><i>position approximative (centre du pays)</i>" if approx else ""))
        pts.append({"lat": ll[0], "lon": ll[1], "label": label, "call": q["call"], "approx": approx})
    return me, pts
