"""Fenêtre « Carte des QSO » : carte dessinée par le logiciel, tuiles téléchargées puis gardées sur le PC."""
import math
import time
from collections import OrderedDict

import requests
from PySide6.QtCore import QObject, QPointF, QRectF, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QToolTip,
                               QVBoxLayout, QWidget)

from jcfportable import maps
from jcfportable.config import data_dir

TILE = 256
CACHE_DAYS = 30


class _TileSignals(QObject):
    done = Signal(str, int, int, int, bytes, int)   # source, z, x, y, données, code HTTP


class _TileJob(QRunnable):
    def __init__(self, source, z, x, y):
        super().__init__()
        self.args = (source, z, x, y)
        self.signals = _TileSignals()

    def run(self):
        source, z, x, y = self.args
        try:
            r = requests.get(maps.tile_url(source, z, x, y), headers=maps.TILE_HEADERS, timeout=15)
            code, data = r.status_code, (r.content if r.status_code == 200 else b"")
        except requests.RequestException:
            code, data = 0, b""
        try:
            self.signals.done.emit(source, z, x, y, data, code)
        except RuntimeError:  # fenêtre fermée entre-temps
            pass


class MapCanvas(QWidget):
    status = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumSize(400, 300)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.source = maps.SOURCE_NAMES[0]
        self.z = 5
        self.cx, self.cy = maps.to_pixels(46.5, 2.5, self.z)   # centre en pixels monde
        self.me = None
        self.points = []
        self.mem = OrderedDict()          # (source, z, x, y) -> QPixmap
        self.pending = set()
        self.failed = {}                  # source -> nombre d'échecs
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)    # règle d'usage d'OpenStreetMap : 2 connexions au plus
        self._drag = None
        self._hover = None

    # ------------------------------------------------------------------ données
    def set_points(self, me, points):
        self.me, self.points = me, points
        self.fit()

    def all_latlon(self):
        out = [(p["lat"], p["lon"]) for p in self.points]
        if self.me:
            out.append(tuple(self.me))
        return out

    def fit(self):
        pts = self.all_latlon()
        zmax = min(12, maps.SOURCES[self.source][3])
        self.z = maps.fit_zoom(pts, max(400, self.width()), max(300, self.height()), zmax)
        if pts:
            xs, ys = zip(*(maps.to_pixels(la, lo, self.z) for la, lo in pts))
            self.cx, self.cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        else:
            self.cx, self.cy = maps.to_pixels(46.5, 2.5, self.z)
        self.update()

    def set_source(self, name):
        self.source = name
        self.z = min(self.z, maps.SOURCES[name][3])
        self.update()

    def zoom_at(self, delta, px=None, py=None):
        nz = max(2, min(maps.SOURCES[self.source][3], self.z + delta))
        if nz == self.z:
            return
        px = self.width() / 2 if px is None else px
        py = self.height() / 2 if py is None else py
        # garder le point sous la souris au même endroit
        wx = self.cx + (px - self.width() / 2)
        wy = self.cy + (py - self.height() / 2)
        lat, lon = maps.to_latlon(wx, wy, self.z)
        self.z = nz
        nx, ny = maps.to_pixels(lat, lon, nz)
        self.cx = nx - (px - self.width() / 2)
        self.cy = ny - (py - self.height() / 2)
        self.update()

    # ------------------------------------------------------------------ tuiles
    def _cache_path(self, source, z, x, y):
        key = maps.SOURCES[source][0]
        return data_dir() / "tuiles" / key / str(z) / str(x) / f"{y}.png"

    def _tile(self, z, x, y):
        n = 2 ** z
        if y < 0 or y >= n:
            return None
        x %= n
        k = (self.source, z, x, y)
        if k in self.mem:
            self.mem.move_to_end(k)
            return self.mem[k]
        path = self._cache_path(self.source, z, x, y)
        fresh = path.exists() and (time.time() - path.stat().st_mtime) < CACHE_DAYS * 86400
        if path.exists():
            pm = QPixmap(str(path))
            if not pm.isNull():
                self._remember(k, pm)
                if fresh:
                    return pm
        if k not in self.pending and self.failed.get(self.source, 0) < 25:
            self.pending.add(k)
            job = _TileJob(self.source, z, x, y)
            job.signals.done.connect(self._tile_done)
            self.pool.start(job)
        return self.mem.get(k)

    def _remember(self, k, pm):
        self.mem[k] = pm
        while len(self.mem) > 600:
            self.mem.popitem(last=False)

    def _tile_done(self, source, z, x, y, data, code):
        k = (source, z, x, y)
        self.pending.discard(k)
        if data:
            path = self._cache_path(source, z, x, y)
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            except OSError:
                pass
            pm = QPixmap()
            if pm.loadFromData(data):
                self._remember(k, pm)
                self.failed[source] = 0
        else:
            self.failed[source] = self.failed.get(source, 0) + 1
            if self.failed[source] in (5, 25):
                why = "pas de connexion Internet" if code == 0 else f"le serveur refuse (code {code})"
                self.status.emit(f"Fond « {source} » indisponible : {why}. Essayez un autre fond ; "
                                 "les zones déjà vues restent disponibles hors ligne.")
        if source == self.source and z == self.z:
            self.update()

    # ------------------------------------------------------------------ dessin
    def _screen(self, lat, lon):
        x, y = maps.to_pixels(lat, lon, self.z)
        n = 256 * 2 ** self.z
        # choisir la copie du monde la plus proche du centre (passage de l'antiméridien)
        x += round((self.cx - x) / n) * n
        return QPointF(x - self.cx + self.width() / 2, y - self.cy + self.height() / 2)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#cfd8e3"))
        W, H = self.width(), self.height()
        left, top = self.cx - W / 2, self.cy - H / 2
        x0, y0 = int(math.floor(left / TILE)), int(math.floor(top / TILE))
        x1, y1 = int(math.floor((left + W) / TILE)), int(math.floor((top + H) / TILE))
        for tx in range(x0, x1 + 1):
            for ty in range(y0, y1 + 1):
                rx, ry = tx * TILE - left, ty * TILE - top
                pm = self._tile(self.z, tx, ty)
                if pm is not None:
                    p.drawPixmap(QRectF(rx, ry, TILE, TILE), pm, QRectF(pm.rect()))
                else:
                    p.setPen(QPen(QColor("#b7c3d0"), 1))
                    p.drawRect(QRectF(rx, ry, TILE, TILE))
        # liaisons
        me = self._screen(*self.me) if self.me else None
        for pt in self.points:
            s = self._screen(pt["lat"], pt["lon"])
            if me is not None:
                pen = QPen(QColor(31, 122, 214, 170) if not pt["approx"] else QColor(110, 125, 140, 160),
                           2 if not pt["approx"] else 1.4)
                if pt["approx"]:
                    pen.setDashPattern([4, 5])
                p.setPen(pen)
                p.drawLine(me, s)
        # points
        f = QFont()
        f.setPointSize(8)
        f.setBold(True)
        p.setFont(f)
        show_labels = len(self.points) <= 60 or self.z >= 7
        for pt in self.points:
            s = self._screen(pt["lat"], pt["lon"])
            r = 5 if pt["approx"] else 7
            p.setPen(QPen(QColor("#ffffff"), 1.6))
            p.setBrush(QColor("#9aa7b5") if pt["approx"] else QColor("#1f7ad6"))
            p.drawEllipse(s, r, r)
            if show_labels:
                p.setPen(QColor(255, 255, 255, 230))
                p.drawText(s + QPointF(r + 3 + 1, 4 + 1), pt["call"])
                p.setPen(QColor("#0b2a50"))
                p.drawText(s + QPointF(r + 3, 4), pt["call"])
        if me is not None:
            p.setPen(QPen(QColor("#ffffff"), 2.2))
            p.setBrush(QColor("#e74c3c"))
            p.drawEllipse(me, 9, 9)
        # attribution et échelle
        att = maps.SOURCES[self.source][2]
        p.setFont(QFont())
        fm = p.fontMetrics()
        rect = QRectF(W - fm.horizontalAdvance(att) - 14, H - fm.height() - 6, fm.horizontalAdvance(att) + 10,
                      fm.height() + 4)
        p.fillRect(rect, QColor(255, 255, 255, 200))
        p.setPen(QColor("#333333"))
        p.drawText(rect, Qt.AlignCenter, att)
        self._draw_scale(p, H)
        p.end()

    def _draw_scale(self, p, H):
        lat, _ = maps.to_latlon(self.cx, self.cy, self.z)
        m_per_px = 156543.03392 * math.cos(math.radians(lat)) / (2 ** self.z)
        target = m_per_px * 120
        for nice in (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000, 100000,
                     200000, 500000, 1000000, 2000000, 5000000):
            if nice >= target:
                break
        px = nice / m_per_px
        txt = f"{nice // 1000} km" if nice >= 1000 else f"{nice} m"
        p.fillRect(QRectF(8, H - 30, px + 12, 24), QColor(255, 255, 255, 200))
        p.setPen(QPen(QColor("#222222"), 2))
        p.drawLine(QPointF(14, H - 12), QPointF(14 + px, H - 12))
        p.drawLine(QPointF(14, H - 16), QPointF(14, H - 8))
        p.drawLine(QPointF(14 + px, H - 16), QPointF(14 + px, H - 8))
        p.drawText(QPointF(18, H - 16), txt)

    # ------------------------------------------------------------------ souris
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = (e.position(), self.cx, self.cy)
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if self._drag:
            start, cx, cy = self._drag
            d = e.position() - start
            self.cx, self.cy = cx - d.x(), cy - d.y()
            self.update()
            return
        hit = self._hit(e.position())
        if hit is not self._hover:
            self._hover = hit
            if hit:
                QToolTip.showText(e.globalPosition().toPoint(), hit["label"], self)
            else:
                QToolTip.hideText()

    def mouseReleaseEvent(self, e):
        self._drag = None
        self.setCursor(Qt.ArrowCursor)

    def mouseDoubleClickEvent(self, e):
        self.zoom_at(+1, e.position().x(), e.position().y())

    def wheelEvent(self, e):
        self.zoom_at(1 if e.angleDelta().y() > 0 else -1, e.position().x(), e.position().y())

    def _hit(self, pos):
        best, bd = None, 12 ** 2
        for pt in self.points:
            s = self._screen(pt["lat"], pt["lon"])
            d = (s.x() - pos.x()) ** 2 + (s.y() - pos.y()) ** 2
            if d < bd:
                best, bd = pt, d
        return best


class MapWindow(QDialog):
    def __init__(self, op, qsos, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Carte des QSO — {op['title']}")
        self.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
        self.resize(1100, 720)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        me, pts = maps.map_points(op, qsos)
        n_ok = sum(1 for p in pts if not p["approx"])
        info = QLabel(f"<b>{len(pts)}</b> QSO sur la carte — <span style='color:#4fb6ff'>●</span> locator connu "
                      f"({n_ok}) &nbsp; <span style='color:#9aa7b5'>●</span> position approximative, centre du pays "
                      f"({len(pts) - n_ok}) &nbsp; <span style='color:#e74c3c'>●</span> ma station")
        info.setTextFormat(Qt.RichText)
        top.addWidget(info, 1)
        self.src = QComboBox()
        self.src.addItems(maps.SOURCE_NAMES)
        top.addWidget(QLabel("Fond :"))
        top.addWidget(self.src)
        for txt, slot in (("−", lambda: self.canvas.zoom_at(-1)), ("+", lambda: self.canvas.zoom_at(+1)),
                          ("Tout voir", lambda: self.canvas.fit())):
            b = QPushButton(txt)
            b.clicked.connect(slot)
            top.addWidget(b)
        lay.addLayout(top)
        self.canvas = MapCanvas(self)
        lay.addWidget(self.canvas, 1)
        self.msg = QLabel("Molette : zoom · glisser : déplacer · survol d'un point : détails · double-clic : zoom. "
                          "Les zones vues restent disponibles hors ligne.")
        self.msg.setWordWrap(True)
        lay.addWidget(self.msg)
        self.canvas.status.connect(self.msg.setText)
        self.src.currentTextChanged.connect(self.canvas.set_source)
        self.canvas.set_points(me, pts)

    def showEvent(self, e):
        super().showEvent(e)
        self.canvas.fit()
