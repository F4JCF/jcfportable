"""Carte des QSO : page HTML Leaflet ouverte dans le navigateur.

Les tuiles d'OpenStreetMap.org refusent les pages ouvertes depuis un fichier local (erreur 403 « Access
blocked ») : on utilise des fonds qui l'acceptent (CARTO, d'après les données OpenStreetMap, et Esri).
"""
import html
import json

from jcfportable.config import data_dir
from jcfportable.geo import distance_bearing, grid_to_latlon

TEMPLATE = """<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><title>Carte — %(title)s</title>
<meta name="referrer" content="no-referrer-when-downgrade">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>html,body,#map{height:100%%;margin:0;font-family:"Segoe UI",sans-serif}
#t{position:absolute;z-index:999;top:10px;left:60px;right:60px;max-width:760px;background:#0b2a50;color:#fff;
padding:8px 12px;border-radius:8px;border:1px solid #4fb6ff;box-shadow:0 2px 8px rgba(0,0,0,.4)}
#t b{color:#ffd27a} .lg{font-size:12px;color:#cfe4fb;margin-top:4px}
.dot{display:inline-block;width:10px;height:10px;border-radius:5px;margin:0 4px 0 10px;vertical-align:middle}
</style></head>
<body><div id="t"><b>%(title)s</b><br>%(count)s QSO sur la carte
<div class="lg"><span class="dot" style="background:#e74c3c"></span>ma station
<span class="dot" style="background:#1f7ad6"></span>locator connu
<span class="dot" style="background:#9aa7b5"></span>position approximative (pays)</div></div>
<div id="map"></div>
<script>
const me = %(me)s, qsos = %(qsos)s;
const map = L.map('map', {worldCopyJump: true});
const fonds = {
  "Plan (CARTO / OpenStreetMap)": L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png',
    {maxZoom: 19, subdomains: 'abcd', attribution: '&copy; contributeurs OpenStreetMap &copy; CARTO'}),
  "Relief (Esri)": L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}',
    {maxZoom: 19, attribution: 'Tiles &copy; Esri'}),
  "Satellite (Esri)": L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
    {maxZoom: 19, attribution: 'Tiles &copy; Esri'}),
  "Sombre (CARTO)": L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png',
    {maxZoom: 19, subdomains: 'abcd', attribution: '&copy; contributeurs OpenStreetMap &copy; CARTO'})
};
fonds["Plan (CARTO / OpenStreetMap)"].addTo(map);
L.control.layers(fonds).addTo(map);
L.control.scale({imperial: false}).addTo(map);
const pts = [];
if (me) { L.circleMarker(me, {radius: 10, color: '#fff', weight: 2, fillColor: '#e74c3c', fillOpacity: 1})
  .addTo(map).bindPopup(%(me_label)s); pts.push(me); }
for (const q of qsos) {
  const c = q.approx ? '#9aa7b5' : '#1f7ad6';
  L.circleMarker([q.lat, q.lon], {radius: q.approx ? 5 : 7, color: '#fff', weight: 1.5, fillColor: c, fillOpacity: .9})
    .addTo(map).bindPopup(q.label).bindTooltip(q.call);
  if (me) L.polyline([me, [q.lat, q.lon]], {weight: q.approx ? 1 : 1.6, color: c, opacity: .6,
    dashArray: q.approx ? '4 6' : null}).addTo(map);
  pts.push([q.lat, q.lon]);
}
if (pts.length > 1) map.fitBounds(pts, {padding: [40, 40], maxZoom: 10});
else map.setView(pts[0] || [46.5, 2.5], pts.length ? 9 : 5);
</script></body></html>"""


def build_map(op, qsos):
    """Écrit la page et retourne (chemin, nombre de QSO placés)."""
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
    me_label = json.dumps(f"<b>{html.escape(op.get('station_call') or '')}</b><br>{html.escape(op.get('grid') or '')}")
    page = TEMPLATE % {"title": html.escape(op["title"]), "count": len(pts),
                       "me": json.dumps(list(me) if me else None), "qsos": json.dumps(pts), "me_label": me_label}
    path = data_dir() / f"carte-operation-{op['id']}.html"
    path.write_text(page, encoding="utf-8")
    return path, len(pts)
