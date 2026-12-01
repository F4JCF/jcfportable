"""Synchronisation entre appareils (dossier WebDAV simulé)."""
import time

from jcfportable import sync
from jcfportable.db import Database


class FakeDAV:
    files = {}

    def __init__(self, url, user, password):
        pass

    def ensure_folder(self):
        pass

    def list(self):
        return list(self.files)

    def get(self, name):
        return self.files[name]

    def put(self, name, data):
        self.files[name] = data


SETTINGS = {"sync_url": "https://cloud.example/remote.php/dav/files/f4jcf/JCFPortable/",
            "sync_user": "f4jcf", "sync_password": "x"}


def test_two_devices_converge(tmp_path, monkeypatch):
    FakeDAV.files = {}
    monkeypatch.setattr(sync, "WebDAV", FakeDAV)
    pc, phone = Database(tmp_path / "pc.db"), Database(tmp_path / "tel.db")
    op = pc.create_operation("POTA FR-4556", "F4JCF", "F4JCF", "JN33mo", "100", [{"program": "POTA", "ref": "FR-4556"}])
    pc.add_qso(op, call="F4LCL", start="2026-12-01T21:05:00Z", freq=7150, band="40m", mode="SSB",
               rst_sent="59", rst_rcvd="59")
    sync.synchronize(pc, SETTINGS)
    res = sync.synchronize(phone, SETTINGS)
    assert res["qsos"] == 1 and res["ops"] == 1
    ops = phone.list_operations()
    assert ops[0]["title"] == "POTA FR-4556" and ops[0]["refs"][0]["ref"] == "FR-4556"
    # le téléphone ajoute un QSO, en supprime un ; le PC les reçoit
    pop = ops[0]["id"]
    phone.add_qso(pop, call="F4MON", start="2026-12-01T21:06:00Z", freq=7150, band="40m", mode="SSB",
                  rst_sent="59", rst_rcvd="59")
    time.sleep(1.1)
    first = [q for q in phone.list_qsos(pop) if q["call"] == "F4LCL"][0]
    phone.update_qso(first["id"], deleted=1)
    sync.synchronize(phone, SETTINGS)
    sync.synchronize(pc, SETTINGS)
    calls = {q["call"]: q["deleted"] for q in pc.list_qsos(op)}
    assert calls == {"F4LCL": 1, "F4MON": 0}
    # une nouvelle synchronisation sans changement ne reçoit rien
    assert sync.synchronize(pc, SETTINGS)["qsos"] == 0
    assert len(FakeDAV.files) == 2


def test_older_change_does_not_overwrite(tmp_path):
    a, b = Database(tmp_path / "a.db"), Database(tmp_path / "b.db")
    op = a.create_operation("Sortie", "F4JCF")
    qid = a.add_qso(op, call="EA3XYZ", start="2026-12-01T10:00:00Z", band="20m", mode="SSB")
    sync.merge(b, sync.snapshot(a))
    old = sync.snapshot(a)
    time.sleep(1.1)
    a.update_qso(qid, notes="corrigé")
    sync.merge(b, sync.snapshot(a))
    sync.merge(b, old)                     # une copie plus ancienne arrive ensuite : ignorée
    assert b.list_qsos(b.list_operations()[0]["id"])[0]["notes"] == "corrigé"


def test_nextcloud_url():
    assert sync.nextcloud_url("cloud.bouthors.re", "jean marie") == \
        "https://cloud.bouthors.re/remote.php/dav/files/jean%20marie/JCFPortable/"
