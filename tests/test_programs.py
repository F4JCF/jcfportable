"""Programmes ajoutés en 0.3.0 : DFCF, DMF, DPLF, IOTA, ARLHS, WCA, PARC ; pays DXCC."""
from jcfportable import adif, refs
from jcfportable.db import Database

CTY = """F,France,227,EU,14,27,46.00,-2.00,-1.0,F HW HX HY TH TM TO TP TQ TV TW TX =TM6ACO;
K,United States,291,NA,05,08,37.53,91.67,5.0,AA AB AC AD AE AF AG AI AJ AK K N W;
G,England,223,EU,14,27,52.77,1.47,0.0,2E G M;
DL,Fed. Rep. of Germany,230,EU,14,28,51.00,-10.00,-1.0,DA DB DC DD DE DF DG DH DI DJ DK DL;
OY,Faroe Is.,222,EU,14,18,62.07,6.93,0.0,OY;
"""


def test_reference_formats(tmp_path):
    db = Database(tmp_path / "t.db")
    e = lambda p, t, pre="": refs.expand_ref(db, p, t, pre)[0]  # noqa: E731
    assert e("DFCF", "06001") == "06-001"
    assert e("DFCF", "dfcf 06-12") == "06-012"
    assert e("DFCF", "2A 7") == "2A-007"
    assert e("DFCF", "45", "06") == "06-045"
    assert e("DMF", "87004") == "87-004"
    assert e("IOTA", "eu5") == "EU-005"
    assert e("IOTA", "NA-039") == "NA-039"
    assert e("ARLHS", "fra12") == "FRA-012"
    assert e("WCA", "F06170") == "F-06170"
    assert e("WCA", "f-6170") == "F-06170"
    assert e("PARC", "12", "FR") == "FR-0012"
    assert e("DPLF", "abc 12") == "ABC12"
    assert not refs.is_downloadable("DFCF") and refs.is_downloadable("PARC") and refs.is_downloadable("POTA")


def test_csv_import(tmp_path):
    db = Database(tmp_path / "t.db")
    f = tmp_path / "dfcf.csv"
    f.write_text("Référence;Nom;Latitude;Longitude\n06-001;Château de Mougins;43,60;7,00\n06-002;Fort Carré;43.58;7.13\n",
                 encoding="cp1252")
    assert refs.import_csv(db, "DFCF", str(f)) == 2
    hit = db.find_ref("DFCF", "06-001")
    assert hit["name"] == "Château de Mougins" and hit["grid"].startswith("JN33")
    assert refs.expand_ref(db, "DFCF", "1", "06")[0] == "06-001"


def test_adif_new_programs(tmp_path):
    db = Database(tmp_path / "t.db")
    op_id = db.create_operation("Phare", "F4JCF/P", "F4JCF", "JN33lp", "10",
                                [{"program": "IOTA", "ref": "EU-064"}, {"program": "ARLHS", "ref": "FRA-123"},
                                 {"program": "DFCF", "ref": "06-001"}, {"program": "PARC", "ref": "FR-0001"}])
    db.add_qso(op_id, call="EA3XYZ", start="2026-12-01T10:00:00Z", freq=14250, band="20m", mode="SSB",
               rst_sent="59", rst_rcvd="59", their_refs=[{"program": "WCA", "ref": "EA-00123"}])
    paths = {p.name: p.read_text(encoding="utf-8")
             for p in adif.export_operation(db.get_operation(op_id), db.list_qsos(op_id), tmp_path / "o")}
    assert "<MY_IOTA:6>EU-064" in paths["F4JCF-P@EU-064-20261201.adi"]
    arlhs = paths["F4JCF-P@FRA-123-20261201.adi"]
    assert "<MY_SIG:5>ARLHS" in arlhs and "<MY_SIG_INFO:7>FRA-123" in arlhs
    assert "<SIG:" not in arlhs   # le fichier d'un programme ne porte que les P2P de ce programme
    assert "<MY_SIG:4>DFCF" in paths["F4JCF-P@06-001-20261201.adi"]
    assert "<MY_SIG:4>PARC" in paths["F4JCF-P@FR-0001-20261201.adi"]
    full = [v for k, v in paths.items() if k.endswith("complet.adi")][0]
    assert "<MY_IOTA:6>EU-064" in full and "<MY_SIG:5>ARLHS" in full
    assert "<SIG:3>WCA" in full and "<SIG_INFO:8>EA-00123" in full


def test_dxcc_country(tmp_path, monkeypatch):
    from jcfportable import dxcc
    f = tmp_path / "cty.csv"
    f.write_text(CTY, encoding="latin-1")
    monkeypatch.setattr(dxcc, "BUNDLED", f)
    monkeypatch.setattr(dxcc.DXCC, "local_path", staticmethod(lambda: tmp_path / "absent.csv"))
    monkeypatch.setattr(dxcc, "_instance", None)
    assert dxcc.country("F4JCF") == "France"
    assert dxcc.country("F4JCF/P") == "France"
    assert dxcc.country("K9BRM") == "United States"
    assert dxcc.country("DL/F4JCF") == "Fed. Rep. of Germany"
    assert dxcc.country("M0ABC") == "England"
    assert dxcc.country("TM6ACO") == "France"
    assert dxcc.country("ZZ9") == ""


def test_parc_parsing():
    rows = list(refs.parc_rows([{"reference": "fr-0001", "name": "Parc test", "latitude": 43.6, "longitude": 7.0},
                                {"park_reference": "FR-0002", "park_name": "Autre", "lat": "43.7", "lon": "7.1"},
                                {"name": "sans référence"}]))
    assert [r[0] for r in rows] == ["FR-0001", "FR-0002"]
    assert rows[1][2].startswith("JN33")
