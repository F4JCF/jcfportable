"""Recherche d'indicatifs : HamQTH (gratuit) ou QRZ.com (abonnement XML)."""
import xml.etree.ElementTree as ET

import requests

from jcfportable import USER_AGENT

TIMEOUT = 6


def _strip_ns(root):
    for el in root.iter():
        if "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
    return root


class Lookup:
    def __init__(self, settings):
        self.s = settings
        self.session = None

    @property
    def service(self):
        return self.s.get("lookup_service", "aucun")

    def _login(self):
        user, pwd = self.s.get("lookup_user", ""), self.s.get("lookup_password", "")
        if not user or not pwd:
            raise RuntimeError("Identifiants de recherche d'indicatif non renseignés")
        if self.service == "hamqth":
            r = requests.get("https://www.hamqth.com/xml.php", params={"u": user, "p": pwd},
                             headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT)
            root = _strip_ns(ET.fromstring(r.content))
            sid = root.findtext(".//session_id")
            if not sid:
                raise RuntimeError(root.findtext(".//error") or "Connexion HamQTH refusée")
            self.session = sid
        elif self.service == "qrz":
            r = requests.get("https://xmldata.qrz.com/xml/current/",
                             params={"username": user, "password": pwd, "agent": USER_AGENT},
                             headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT)
            root = _strip_ns(ET.fromstring(r.content))
            key = root.findtext(".//Key")
            if not key:
                raise RuntimeError(root.findtext(".//Error") or "Connexion QRZ refusée")
            self.session = key

    def lookup(self, call, retry=True):
        """Retourne un dict {name, qth, country, grid} ou None."""
        if self.service == "aucun":
            return None
        if not self.session:
            self._login()
        try:
            if self.service == "hamqth":
                r = requests.get("https://www.hamqth.com/xml.php",
                                 params={"id": self.session, "callsign": call, "prg": "JCFPortable"},
                                 headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT)
                root = _strip_ns(ET.fromstring(r.content))
                err = root.findtext(".//error")
                if err:
                    if "session" in err.lower() and retry:
                        self.session = None
                        return self.lookup(call, retry=False)
                    return None
                s = root.find(".//search")
                if s is None:
                    return None
                return {"name": s.findtext("nick") or s.findtext("adr_name") or "",
                        "qth": s.findtext("qth") or s.findtext("adr_city") or "",
                        "country": s.findtext("country") or "",
                        "grid": s.findtext("grid") or "",
                        "image": s.findtext("picture") or ""}
            r = requests.get("https://xmldata.qrz.com/xml/current/",
                             params={"s": self.session, "callsign": call},
                             headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT)
            root = _strip_ns(ET.fromstring(r.content))
            err = root.findtext(".//Error")
            if err and "session" in err.lower() and retry:
                self.session = None
                return self.lookup(call, retry=False)
            c = root.find(".//Callsign")
            if c is None:
                return None
            name = " ".join(x for x in (c.findtext("fname"), c.findtext("name")) if x)
            return {"name": name, "qth": c.findtext("addr2") or "", "country": c.findtext("country") or "",
                    "grid": c.findtext("grid") or "", "image": c.findtext("image") or ""}
        except ET.ParseError:
            return None

    def lookup_web(self, call):
        """Recherche « web » : service configuré (QRZ/HamQTH) puis, en secours, HamDB (gratuit, sans compte,
        surtout USA et Canada). Retourne (données, source) ou (None, message)."""
        base = call.split("/")[0] if len(call.split("/")[0]) > 2 else call
        err = ""
        if self.service != "aucun":
            try:
                data = self.lookup(base)
                if data:
                    return data, "QRZ.com" if self.service == "qrz" else "HamQTH"
            except Exception as e:  # noqa: BLE001
                err = str(e)
        try:
            data = hamdb(base)
            if data:
                return data, "HamDB"
        except Exception as e:  # noqa: BLE001
            err = err or str(e)
        return None, err or "indicatif introuvable"


def hamdb(call):
    """HamDB.org : base gratuite (FCC, Canada…), sans identifiant."""
    r = requests.get(f"https://api.hamdb.org/v1/{call}/json/JCFPortable",
                     headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT)
    r.raise_for_status()
    d = (r.json() or {}).get("hamdb", {})
    if (d.get("messages", {}) or {}).get("status", "").upper() != "OK":
        return None
    c = d.get("callsign") or {}
    if not c or (c.get("call") or "").upper() == "NOT_FOUND":
        return None
    name = " ".join(x for x in (c.get("fname"), c.get("name")) if x and x != "NOT_FOUND")
    qth = ", ".join(x for x in (c.get("addr2"), c.get("state")) if x and x != "NOT_FOUND")
    return {"name": name.title() if name.isupper() else name, "qth": qth.title() if qth.isupper() else qth,
            "country": c.get("country") or "", "grid": c.get("grid") or "", "image": ""}


def download_image(url, dest):
    """Télécharge la photo d'un indicatif (QRZ / HamQTH)."""
    r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=20)
    r.raise_for_status()
    if not r.headers.get("Content-Type", "image").startswith("image"):
        raise RuntimeError("le lien ne renvoie pas une image")
    with open(dest, "wb") as f:
        f.write(r.content)
    return dest
