"""Pays (DXCC) d'un indicatif d'après la base cty.csv de country-files.com (la même que JCFLog).

La base est embarquée dans le logiciel (téléchargée au moment de la construction) et peut être mise à jour
depuis « Données hors ligne » ; la copie à jour est alors rangée dans le dossier du carnet.
"""
import os
import re
from pathlib import Path

import requests

from jcfportable import USER_AGENT
from jcfportable.config import data_dir

URL = "https://www.country-files.com/cty/cty.csv"
BUNDLED = Path(__file__).resolve().parent / "assets" / "cty.csv"
SUFFIXES = {"P", "M", "MM", "AM", "QRP", "A", "B", "LH", "LGT"}


class DXCC:
    def __init__(self):
        self.exact, self.prefix, self.entities = {}, {}, {}
        self.load()

    @staticmethod
    def local_path():
        return data_dir() / "cty.csv"

    def path(self):
        p = self.local_path()
        return p if p.exists() else BUNDLED

    def update(self, progress=None):
        r = requests.get(URL, headers={"User-Agent": USER_AGENT}, timeout=60)
        r.raise_for_status()
        if r.content.count(b";") < 200:
            raise RuntimeError("fichier cty.csv inattendu")
        tmp = self.local_path().with_suffix(".tmp")
        tmp.write_bytes(r.content)
        os.replace(tmp, self.local_path())
        self.load()
        return len(self.entities)

    def load(self):
        p = self.path()
        self.exact.clear()
        self.prefix.clear()
        self.entities.clear()
        if not p.exists():
            return
        for line in open(p, encoding="latin-1"):
            parts = line.strip().rstrip(";").split(",")
            if len(parts) < 10:
                continue
            try:
                base = dict(name=parts[1], dxcc=parts[2].lstrip("*"), cont=parts[3],
                            lat=float(parts[6]), lon=-float(parts[7]), pfx=parts[0].lstrip("*"))
            except ValueError:
                continue
            if not parts[0].startswith("*"):
                self.entities[base["dxcc"]] = base
            for tok in parts[9].split():
                tok = tok.strip(";")
                key = re.sub(r"[\(\[\{<~].*", "", tok)
                if key.startswith("="):
                    self.exact[key[1:]] = base
                elif key:
                    self.prefix[key] = base

    def lookup(self, call):
        """Retourne {'name', 'dxcc', 'cont', 'lat', 'lon', 'pfx'} ou None."""
        call = (call or "").upper().strip()
        if not call:
            return None
        if call in self.exact:
            return self.exact[call]
        parts = call.split("/")
        if len(parts) > 1:
            cands = [p for p in parts if p and p not in SUFFIXES and not p.isdigit()]
            if cands:
                short = min(cands, key=len)
                call = short if len(cands) > 1 and len(short) < len(max(cands, key=len)) else cands[0]
            if call in self.exact:
                return self.exact[call]
        for i in range(len(call), 0, -1):
            e = self.prefix.get(call[:i])
            if e:
                return e
        return None


_instance = None


def get():
    global _instance
    if _instance is None:
        _instance = DXCC()
    return _instance


def country(call):
    e = get().lookup(call)
    return e["name"] if e else ""
