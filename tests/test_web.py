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


def test_map_uses_allowed_tiles(monkeypatch, tmp_path):
    monkeypatch.setattr(maps, "data_dir", lambda: tmp_path)
    op = {"id": 5, "title": "POTA FR-4556", "grid": "JN33mo", "station_call": "F4JCF"}
    qsos = [{"call": "F4LCL", "start": "2026-12-01T21:05:00Z", "band": "40m", "mode": "SSB", "their_grid": "JN18dq",
             "name": "Pascal", "qth": "Joinville", "country": "France", "deleted": 0},
            {"call": "ZZ0ZZZ", "start": "2026-12-01T21:06:00Z", "band": "40m", "mode": "SSB", "their_grid": "",
             "deleted": 0}]
    path, n = maps.build_map(op, qsos)
    page = path.read_text(encoding="utf-8")
    assert n >= 1
    assert "tile.openstreetmap.org" not in page   # bloqué depuis un fichier local (erreur 403)
    assert "basemaps.cartocdn.com" in page and "arcgisonline.com" in page
