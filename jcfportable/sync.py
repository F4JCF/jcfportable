"""Synchronisation des opérations et des QSO entre appareils (PC Windows/Linux, Android) par un dossier
WebDAV : Nextcloud, kDrive, ou tout serveur WebDAV.

Principe : chaque appareil dépose dans le dossier partagé un fichier « appareil-<id>.json.gz » contenant
toutes ses opérations et tous ses QSO (avec leur identifiant unique et leur date de modification), et lit ceux
des autres appareils. Pour chaque opération et chaque QSO, la version la plus récente l'emporte ; une
suppression est une modification comme une autre, elle se propage donc aussi. Rien n'est jamais effacé du
dossier partagé, et chaque appareil garde sa propre base.
"""
import gzip
import json
import platform
import socket
import uuid
import xml.etree.ElementTree as ET
from urllib.parse import quote, unquote, urlparse

import requests

from jcfportable import USER_AGENT, VERSION
from jcfportable.db import iso, now_utc

FORMAT = 1
TIMEOUT = 30
OP_FIELDS = ("title", "station_call", "operator_call", "grid", "power", "refs", "notes", "created", "updated",
             "deleted")
QSO_FIELDS = ("call", "start", "freq", "band", "mode", "rst_sent", "rst_rcvd", "their_refs", "name", "qth",
              "country", "their_grid", "notes", "operator_call", "power", "deleted", "updated")


def nextcloud_url(server, user, folder="JCFPortable"):
    """Adresse WebDAV d'un dossier Nextcloud à partir de l'adresse du serveur."""
    server = server.strip().rstrip("/")
    if not server.startswith("http"):
        server = "https://" + server
    return f"{server}/remote.php/dav/files/{quote(user.strip())}/{quote(folder.strip('/'))}/"


class WebDAV:
    def __init__(self, url, user, password):
        self.url = url.strip()
        if not self.url.endswith("/"):
            self.url += "/"
        self.s = requests.Session()
        self.s.auth = (user, password)
        self.s.headers["User-Agent"] = USER_AGENT

    def _check(self, r, what):
        if r.status_code in (401, 403):
            raise RuntimeError("identifiant ou mot de passe refusé par le serveur")
        if r.status_code >= 400:
            raise RuntimeError(f"{what} : le serveur a répondu {r.status_code}")
        return r

    def ensure_folder(self):
        r = self.s.request("PROPFIND", self.url, headers={"Depth": "0"}, timeout=TIMEOUT)
        if r.status_code != 404:
            self._check(r, "accès au dossier")
            return
        r = self.s.request("MKCOL", self.url, timeout=TIMEOUT)
        if r.status_code == 409:
            # dossiers parents absents : on les crée un par un
            u = urlparse(self.url)
            parts = [p for p in u.path.split("/") if p]
            for i in range(1, len(parts) + 1):
                sub = f"{u.scheme}://{u.netloc}/" + "/".join(parts[:i]) + "/"
                if self.s.request("PROPFIND", sub, headers={"Depth": "0"}, timeout=TIMEOUT).status_code == 404:
                    self._check(self.s.request("MKCOL", sub, timeout=TIMEOUT), "création du dossier")
            return
        self._check(r, "création du dossier")

    def list(self):
        r = self._check(self.s.request("PROPFIND", self.url, headers={"Depth": "1"}, timeout=TIMEOUT),
                        "lecture du dossier")
        root = ET.fromstring(r.content)
        names = []
        for href in root.iter("{DAV:}href"):
            name = unquote(urlparse(href.text or "").path.rstrip("/").rsplit("/", 1)[-1])
            if name.endswith(".json.gz"):
                names.append(name)
        return names

    def get(self, name):
        return self._check(self.s.get(self.url + quote(name), timeout=TIMEOUT), f"lecture de {name}").content

    def put(self, name, data):
        self._check(self.s.put(self.url + quote(name), data=data, timeout=TIMEOUT,
                               headers={"Content-Type": "application/gzip"}), f"envoi de {name}")


def device_id(db):
    d = db.get_meta("device_id")
    if not d:
        d = uuid.uuid4().hex[:12]
        db.set_meta("device_id", d)
    return d


def device_name():
    import importlib.util
    if importlib.util.find_spec("jnius") is not None:   # présent seulement sur Android
        return "Android"
    return f"{platform.system()} {socket.gethostname()}"


def snapshot(db):
    """Toutes les opérations et tous les QSO de cette base (suppressions comprises)."""
    ops, by_id = [], {}
    for r in db.conn.execute("SELECT * FROM operations").fetchall():
        d = dict(r)
        if not d.get("uuid"):
            d["uuid"] = str(uuid.uuid4())
            db.conn.execute("UPDATE operations SET uuid=? WHERE id=?", (d["uuid"], d["id"]))
        by_id[d["id"]] = d["uuid"]
        ops.append({"uuid": d["uuid"], **{k: d.get(k) for k in OP_FIELDS}})
    qsos = []
    for r in db.conn.execute("SELECT * FROM qsos").fetchall():
        d = dict(r)
        if d["op_id"] not in by_id:
            continue
        if not d.get("uuid"):
            d["uuid"] = str(uuid.uuid4())
            db.conn.execute("UPDATE qsos SET uuid=? WHERE id=?", (d["uuid"], d["id"]))
        qsos.append({"uuid": d["uuid"], "op": by_id[d["op_id"]], **{k: d.get(k) for k in QSO_FIELDS}})
    db.conn.commit()
    return {"format": FORMAT, "device": device_id(db), "device_name": device_name(), "version": VERSION,
            "generated": iso(now_utc()), "operations": ops, "qsos": qsos}


def _newer(remote, local):
    return (remote or "") > (local or "")


def merge(db, snap):
    """Intègre le contenu d'un autre appareil. Retourne (opérations reçues, QSO reçus)."""
    if snap.get("format") != FORMAT:
        return 0, 0
    n_ops = n_qsos = 0
    op_ids = {r["uuid"]: (r["id"], r["updated"]) for r in db.conn.execute("SELECT id, uuid, updated FROM operations")}
    for o in snap.get("operations", []):
        vals = {k: o.get(k) for k in OP_FIELDS}
        if o["uuid"] not in op_ids:
            cols = ("uuid", "vfo") + OP_FIELDS
            cur = db.conn.execute(f"INSERT INTO operations({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                                  (o["uuid"], "{}", *vals.values()))
            op_ids[o["uuid"]] = (cur.lastrowid, o.get("updated"))
            n_ops += 1
        elif _newer(o.get("updated"), op_ids[o["uuid"]][1]):
            db.conn.execute(f"UPDATE operations SET {', '.join(k + '=?' for k in vals)} WHERE uuid=?",
                            (*vals.values(), o["uuid"]))
            op_ids[o["uuid"]] = (op_ids[o["uuid"]][0], o.get("updated"))
            n_ops += 1
    q_known = {r["uuid"]: r["updated"] for r in db.conn.execute("SELECT uuid, updated FROM qsos")}
    for q in snap.get("qsos", []):
        if q.get("op") not in op_ids:
            continue
        vals = {k: q.get(k) for k in QSO_FIELDS}
        if q["uuid"] not in q_known:
            cols = ("uuid", "op_id") + QSO_FIELDS
            db.conn.execute(f"INSERT INTO qsos({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                            (q["uuid"], op_ids[q["op"]][0], *vals.values()))
            n_qsos += 1
        elif _newer(q.get("updated"), q_known[q["uuid"]]):
            db.conn.execute(f"UPDATE qsos SET op_id=?, {', '.join(k + '=?' for k in vals)} WHERE uuid=?",
                            (op_ids[q["op"]][0], *vals.values(), q["uuid"]))
            n_qsos += 1
    db.conn.commit()
    return n_ops, n_qsos


def is_configured(settings):
    return bool(settings.get("sync_url") and settings.get("sync_user") and settings.get("sync_password"))


def synchronize(db, settings, progress=None):
    """Échange complet avec le dossier partagé. Retourne un résumé (dict)."""
    if not is_configured(settings):
        raise RuntimeError("synchronisation non configurée (Réglages → Synchronisation)")
    dav = WebDAV(settings["sync_url"], settings["sync_user"], settings["sync_password"])
    if progress:
        progress(5, "Connexion au dossier partagé…")
    dav.ensure_folder()
    mine = f"appareil-{device_id(db)}.json.gz"
    others = [n for n in dav.list() if n.startswith("appareil-") and n != mine]
    got_ops = got_qsos = 0
    devices = []
    for i, name in enumerate(others):
        if progress:
            progress(10 + int(70 * i / max(1, len(others))), f"Lecture de {name}…")
        try:
            snap = json.loads(gzip.decompress(dav.get(name)).decode("utf-8"))
        except (OSError, ValueError) as e:
            raise RuntimeError(f"fichier {name} illisible ({e})")
        o, q = merge(db, snap)
        got_ops += o
        got_qsos += q
        devices.append(snap.get("device_name") or name)
    if progress:
        progress(85, "Envoi de vos QSO…")
    data = gzip.compress(json.dumps(snapshot(db), ensure_ascii=False).encode("utf-8"))
    dav.put(mine, data)
    db.set_meta("sync_last", iso(now_utc()))
    if progress:
        progress(100, "Synchronisation terminée")
    return {"devices": devices, "ops": got_ops, "qsos": got_qsos, "sent": len(data)}


def summary_text(res):
    dev = ", ".join(res["devices"]) if res["devices"] else "aucun autre appareil pour l'instant"
    return (f"Synchronisation terminée — reçu {res['qsos']} QSO et {res['ops']} opération(s) "
            f"modifiés ; autres appareils : {dev}.")
