"""Recherche web des contacts (HamDB en secours) et carte des QSO."""
from jcfportable import lookup, maps
from jcfportable.config import Settings


class _R:
    def __init__(self, data):
        self._d = data
        self.status_code = 200
        self.headers = {"Content-Type": "application/json"}

    def raise_for_status(self):
        pass

    def json(self):
        return self._d


def test_hamdb_fallback(monkeypatch, tmp_path):
    data = {"hamdb": {"messages": {"status": "OK"}, "callsign": {
        "call": "K9BRM", "fname": "BRYAN", "name": "SMITH", "addr2": "COLFAX", "state": "IN",
        "country": "United States", "grid": "EN60ab"}}}
    monkeypatch.setattr(lookup.requests, "get", lambda url, **kw: _R(data))
    s = Settings(tmp_path / "s.json")
    got, src = lookup.Lookup(s).lookup_web("K9BRM/P")
    assert src == "HamDB" and got["name"] == "Bryan Smith" and got["qth"] == "Colfax, In" and got["grid"] == "EN60ab"
    monkeypatch.setattr(lookup.requests, "get", lambda url, **kw: _R({"hamdb": {"messages": {"status": "NOT_FOUND"}}}))
    got, msg = lookup.Lookup(s).lookup_web("F4ZZZ")
    assert got is None and msg


def test_map_points_and_projection():
    op = {"id": 5, "title": "POTA FR-4556", "grid": "JN33mo", "station_call": "F4JCF"}
    qsos = [{"call": "F4LCL", "start": "2026-12-01T21:05:00Z", "band": "40m", "mode": "SSB", "their_grid": "JN18dq",
             "name": "Pascal", "qth": "Joinville", "country": "France", "deleted": 0},
            {"call": "F4MON", "start": "2026-12-01T21:06:00Z", "band": "40m", "mode": "SSB", "their_grid": "",
             "deleted": 1}]
    me, pts = maps.map_points(op, qsos)
    assert me and len(pts) == 1 and pts[0]["call"] == "F4LCL" and not pts[0]["approx"]
    assert "km" in pts[0]["label"]
    # aller-retour pixels <-> latitude/longitude
    x, y = maps.to_pixels(43.6, 7.0, 10)
    la, lo = maps.to_latlon(x, y, 10)
    assert abs(la - 43.6) < 1e-6 and abs(lo - 7.0) < 1e-6
    assert maps.fit_zoom([me, (pts[0]["lat"], pts[0]["lon"])], 1000, 700) in range(4, 9)
    # pas de fond qui refuse les applications (OpenStreetMap exige une identification : envoyée par le logiciel)
    assert "JCFPortable" in maps.TILE_HEADERS["User-Agent"]
    assert all(u.startswith("https://") for _, u, _, _ in maps.SOURCES.values())
