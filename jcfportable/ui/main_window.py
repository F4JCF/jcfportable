"""Fenêtre principale : opérations, saisie rapide des QSO, spots, statistiques."""
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import (QAction, QColor, QDesktopServices, QFont, QIcon, QKeySequence, QLinearGradient,
                           QPainter, QPainterPath, QPen, QShortcut)
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDockWidget, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
                               QPushButton, QSizePolicy, QTableWidget, QTabWidget, QTextBrowser, QToolBar,
                               QToolButton, QVBoxLayout, QWidget)

from jcfportable import APP_NAME, VERSION, adif, commands, spots
from jcfportable.bands import (BAND_NAMES, MODES, REGION_LABELS, band_for_freq, band_in_region, bands_for_region,
                               default_freq_for_band, default_rst, fmt_freq, out_of_region_message,
                               region_for_dxcc, region_for_latlon, region_limits)
from jcfportable.config import config_dir, data_dir
from jcfportable.db import iso, now_utc, parse_iso
from jcfportable.geo import grid_distance
from jcfportable.lookup import Lookup
from jcfportable import dxcc
from jcfportable.refs import PROGRAM_KEYS, PROGRAMS, SPOT_PROGRAMS, expand_ref
from jcfportable.ui import icons
from jcfportable.ui.dialogs import (DataDialog, OperationDialog, OperationForm, QsoEditDialog, SettingsDialog,
                                    _item)
from jcfportable.ui.workers import CatThread, run_bg
from jcfportable.updater import PAGE as RELEASES_PAGE
from jcfportable.updater import Updater, can_self_update, install_and_restart, is_newer

BIG = QFont()
BIG.setPointSize(15)


class SpaceToNext(QObject):
    """Dans le champ indicatif, la barre d'espace passe au champ suivant."""

    def __init__(self, nxt):
        super().__init__()
        self.nxt = nxt

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.KeyPress and ev.key() == Qt.Key_Space and obj.text().strip():
            self.nxt.setFocus()
            self.nxt.selectAll()
            return True
        return False


class Banner(QWidget):
    """Bandeau montagnes + pylône à droite de la barre d'outils : indicatif, nom et photo (ou logo) de
    l'opérateur qui détient le logiciel."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pix = icons.asset("banner.png")
        self.call = ""
        self.name = ""
        self.photo = None
        self.setMinimumWidth(150)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

    def set_owner(self, call, name="", photo_path=""):
        self.call = (call or "").split("/")[0].upper()
        self.name = name or ""
        self.photo = None
        if photo_path and Path(photo_path).exists():
            from PySide6.QtGui import QPixmap
            pm = QPixmap(str(photo_path))
            self.photo = pm if not pm.isNull() else None
        tip = " — ".join(x for x in (self.call, self.name) if x)
        self.setToolTip(f"{tip}\nPhoto, logo et nom : Réglages → Station" if tip else "")
        self.update()

    def set_call(self, call):  # compatibilité
        self.set_owner(call, self.name)

    def _photo_circle(self, size):
        from PySide6.QtGui import QPixmap
        pm = self.photo.scaled(size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        out = QPixmap(size, size)
        out.fill(Qt.transparent)
        q = QPainter(out)
        q.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addEllipse(0, 0, size, size)
        q.setClipPath(path)
        q.drawPixmap((size - pm.width()) // 2, (size - pm.height()) // 2, pm)
        q.end()
        return out

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        h = self.height()
        W = self.width()
        if not self.pix.isNull():
            w = int(self.pix.width() * h / self.pix.height())
            x = W - w
            p.drawPixmap(QRectF(x, 0, w, h), self.pix, QRectF(self.pix.rect()))
            # fondu vers la barre d'outils à gauche
            fx = max(0, x)
            g = QLinearGradient(fx, 0, fx + 70, 0)
            g.setColorAt(0, QColor(10, 40, 75, 255))
            g.setColorAt(1, QColor(10, 40, 75, 0))
            p.fillRect(QRectF(fx, 0, 70, h), g)
        vis_x = max(0, W - (int(self.pix.width() * h / self.pix.height()) if not self.pix.isNull() else W))
        vis_w = W - vis_x
        # photo / logo de l'opérateur, dans un médaillon
        left = vis_x + vis_w * 0.10
        if self.photo is not None:
            d = int(h * 0.80)
            px, py = int(left), int((h - d) / 2)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 20, 50, 140))
            p.drawEllipse(px + 2, py + 3, d, d)
            p.drawPixmap(px, py, self._photo_circle(d))
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor("#ffffff"), 2.5))
            p.drawEllipse(px, py, d, d)
            p.setPen(QPen(QColor("#f49a12"), 1.5))
            p.drawEllipse(px - 2, py - 2, d + 4, d + 4)
            left = px + d + 10
        if self.call:
            f = QFont("Segoe UI", 1, QFont.Black)
            f.setItalic(True)
            area_l, area_r = left, W - 8
            size = int(h * (0.46 if self.name else 0.50))
            while True:   # l'indicatif rétrécit pour tenir dans la place disponible
                f.setPixelSize(size)
                p.setFont(f)
                tw = p.fontMetrics().horizontalAdvance(self.call)
                if tw <= area_r - area_l or size <= 12:
                    break
                size -= 1
            cx = max(area_l, min(area_l + (area_r - area_l - tw) / 2, area_r - tw))
            base = h * (0.58 if self.name else 0.66)
            path = QPainterPath()
            path.addText(cx, base, f, self.call)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 20, 50, 170))
            p.drawPath(path.translated(3, 3))
            g = QLinearGradient(0, base - h * 0.42, 0, base)
            g.setColorAt(0, QColor("#ffffff"))
            g.setColorAt(0.55, QColor("#e3eef9"))
            g.setColorAt(1, QColor("#9fb4c9"))
            p.setBrush(g)
            p.setPen(QPen(QColor(20, 45, 80, 200), 1.2))
            p.drawPath(path)
            if self.name and size >= h * 0.30:
                fn = QFont("Segoe UI", 1, QFont.Bold)
                fn.setPixelSize(max(10, int(h * 0.17)))
                p.setFont(fn)
                nw = p.fontMetrics().horizontalAdvance(self.name)
                nx = cx + (tw - nw) / 2
                p.setPen(QColor(0, 20, 50, 200))
                p.drawText(int(nx + 1), int(h * 0.86 + 1), self.name)
                p.setPen(QColor("#ffd27a"))
                p.drawText(int(nx), int(h * 0.86), self.name)
        p.end()


class ElidedLabel(QLabel):
    """Libellé qui se raccourcit avec « … » au lieu d'élargir la fenêtre (texte complet en info-bulle)."""

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self._full = text
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setMinimumWidth(60)

    def setText(self, text):
        self._full = text
        self.setToolTip(text)
        super().setText(text)
        self._elide()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._elide()

    def _elide(self):
        el = self.fontMetrics().elidedText(self._full, Qt.ElideRight, max(20, self.width() - 4))
        if el != super().text():
            super().setText(el)


class InfoBar(QFrame):
    """Ligne d'information sous le carnet : indicatif, drapeau, nom, QTH, pays…"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("infobar")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 6, 12, 6)
        lay.setSpacing(12)
        self.call = QLabel()
        self.call.setObjectName("infocall")
        self.flag = QLabel()
        self.body = QLabel(" ")
        self.body.setTextFormat(Qt.RichText)
        self.body.setWordWrap(True)
        lay.addWidget(self.call)
        lay.addWidget(self.flag)
        lay.addWidget(self.body, 1)
        self.setMinimumHeight(46)
        self.setText(" ")

    def text(self):
        return self.body.text()

    def setText(self, html):
        self.call.hide()
        self.flag.hide()
        self.body.setText(html)

    def show_call(self, call, flag_pm, html):
        self.call.setText(call)
        self.call.show()
        if flag_pm is not None and not flag_pm.isNull():
            self.flag.setPixmap(flag_pm.scaledToHeight(22, Qt.SmoothTransformation))
            self.flag.show()
        else:
            self.flag.hide()
        self.body.setText(html)


class MainWindow(QMainWindow):
    def __init__(self, db, settings):
        super().__init__()
        self.db, self.s = db, settings
        self.op = None
        self.qsos = []
        self.frozen = None          # heure fixée à la main (saisie a posteriori)
        self.vfo = {}
        self.cat = None
        self.cat_ok = False
        self.spots_list = []
        self.lookup = Lookup(settings)
        self.lookup_data = {}
        self.setWindowTitle(f"{APP_NAME} {VERSION}")
        self.setWindowIcon(icons.icon("antenna", 64))
        from PySide6.QtWidgets import QApplication
        scr = QApplication.primaryScreen()
        av = scr.availableGeometry() if scr else None
        if av is not None:
            self.resize(min(1360, av.width() - 16), min(820, av.height() - 48))
        else:
            self.resize(1360, 820)
        self._build_toolbar()
        self._build_ops_dock()
        self._build_center()
        self._build_statusbar()
        self.clock = QTimer(self, interval=1000, timeout=self._tick)
        self.clock.start()
        self._tick()
        self.spot_timer = QTimer(self, timeout=self.refresh_spots)
        self.auto_timer = QTimer(self, timeout=lambda: self.self_spot("", auto=True))
        self.lookup_timer = QTimer(self, singleShot=True, interval=500, timeout=self._lookup_now)
        self.status_timer = QTimer(self, singleShot=True, timeout=lambda: self.set_status("Prêt"))
        self.apply_settings()
        self.load_operations()
        QTimer.singleShot(300, self._first_run)
        self._init_updates()
        self._syncing = False
        QShortcut(QKeySequence("Ctrl+S"), self, activated=lambda: self.sync_now(manual=True))
        self.sync_timer = QTimer(self, timeout=lambda: self.sync_now(manual=False))
        self.sync_timer.start(10 * 60 * 1000)
        QTimer.singleShot(6000, lambda: self.sync_now(manual=False))

    # ------------------------------------------------------------------ construction
    def _build_toolbar(self):
        tb = QToolBar("Actions")
        tb.setObjectName("maintoolbar")
        tb.setMovable(False)
        tb.setIconSize(QSize(40, 40))
        tb.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        self.addToolBar(tb)

        def act(text, ico, slot, key=None, primary=False):
            a = QAction(icons.icon(ico, 40), text, self)
            a.triggered.connect(slot)
            if key:
                a.setShortcut(QKeySequence(key))
                a.setToolTip(f"{text} ({key})")
            tb.addAction(a)
            btn = tb.widgetForAction(a)
            if isinstance(btn, QToolButton):
                btn.setObjectName("primary" if primary else "tool")
                btn.setMinimumWidth(78)
            return a

        act("Nouvelle opération", "home", self.new_operation, "Ctrl+N", primary=True)
        act("Dupliquer", "folder", self.duplicate_operation)
        act("Supprimer", "trash", self.delete_operation)
        act("Exporter ADIF", "export", self.export_logs, "Ctrl+E")
        act("Carte des QSO", "database", self.show_map, "Ctrl+M")
        act("Données hors ligne", "chart", self.open_data)
        act("Réglages", "gear", self.open_settings, "Ctrl+,")
        act("Aide", "help", self.show_help, "F1")
        self.banner = Banner()
        tb.addWidget(self.banner)

    def _build_ops_dock(self):
        dock = QDockWidget(self)
        dock.setObjectName("opsdock")
        dock.setFeatures(QDockWidget.NoDockWidgetFeatures)
        title = QWidget()
        title.setObjectName("docktitle")
        tl = QHBoxLayout(title)
        tl.setContentsMargins(12, 8, 12, 8)
        ic = QLabel()
        ic.setPixmap(icons.pixmap("operators", 26))
        lab = QLabel("Opérations")
        lab.setObjectName("docktitletext")
        tl.addWidget(ic)
        tl.addWidget(lab, 1)
        self.b_sync = QToolButton()
        self.b_sync.setIcon(icons.icon("sync", 24))
        self.b_sync.setIconSize(QSize(22, 22))
        self.b_sync.setAutoRaise(True)
        self.b_sync.setToolTip("Synchroniser avec vos autres appareils (Ctrl+S)")
        self.b_sync.clicked.connect(lambda: self.sync_now(manual=True))
        tl.addWidget(self.b_sync)
        dock.setTitleBarWidget(title)
        body = QWidget()
        body.setObjectName("dockbody")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)
        self.ops = QListWidget()
        self.ops.setObjectName("opslist")
        self.ops.setIconSize(QSize(34, 34))
        self.ops.currentItemChanged.connect(lambda cur, _: cur and self.select_operation(cur.data(Qt.UserRole)))
        bl.addWidget(self.ops, 1)
        self.side_art = QLabel()
        self.side_art.setObjectName("sideart")
        self._side_pix = icons.asset("side.png")
        self.side_art.setAlignment(Qt.AlignBottom | Qt.AlignHCenter)
        bl.addWidget(self.side_art)
        dock.setWidget(body)
        dock.setMinimumWidth(190)
        dock.setMaximumWidth(330)
        self.addDockWidget(Qt.LeftDockWidgetArea, dock)
        self.ops_dock = dock

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if not self._side_pix.isNull():
            w = max(200, self.ops_dock.width() - 2)
            pm = self._side_pix.scaledToWidth(w, Qt.SmoothTransformation)
            max_h = max(120, int(self.height() * 0.45))
            if pm.height() > max_h:
                pm = pm.copy(0, pm.height() - max_h, pm.width(), max_h)
            self.side_art.setPixmap(pm)

    def _vsep(self):
        s = QFrame()
        s.setObjectName("vsep")
        s.setFixedWidth(1)
        s.setMinimumHeight(30)
        return s

    def _build_center(self):
        central = QWidget()
        central.setObjectName("central")
        v = QVBoxLayout(central)
        v.setContentsMargins(8, 8, 8, 4)
        # Bandeau d'opération
        head = QFrame()
        head.setObjectName("header")
        h = QHBoxLayout(head)
        h.setContentsMargins(14, 10, 16, 10)
        cal = QLabel()
        cal.setPixmap(icons.pixmap("calendar", 40))
        h.addWidget(cal)
        left = QVBoxLayout()
        left.setSpacing(0)
        self.op_title = ElidedLabel("Aucune opération")
        self.op_title.setObjectName("optitle")
        self.op_refs = QLabel("")
        self.op_refs.setObjectName("opsub")
        self.op_refs.setTextFormat(Qt.RichText)
        self.op_refs.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        left.addWidget(self.op_title)
        left.addWidget(self.op_refs)
        h.addLayout(left, 1)
        sig = QLabel()
        sig.setPixmap(icons.pixmap("signal", 22))
        h.addWidget(sig)
        self.vfo_label = QLabel()
        self.vfo_label.setObjectName("headval")
        self.vfo_label.setTextFormat(Qt.RichText)
        self.vfo_label.setCursor(Qt.PointingHandCursor)
        self.vfo_label.setToolTip("Cliquez pour choisir la bande, la fréquence, le mode et la puissance")
        self.vfo_label.mousePressEvent = lambda e: self.open_vfo_dialog()
        sig.setCursor(Qt.PointingHandCursor)
        sig.mousePressEvent = lambda e: self.open_vfo_dialog()
        h.addWidget(self.vfo_label)
        h.addSpacing(10)
        h.addWidget(self._vsep())
        h.addSpacing(10)
        clk = QLabel()
        clk.setPixmap(icons.pixmap("clock", 24))
        h.addWidget(clk)
        self.clock_label = QLabel()
        self.clock_label.setObjectName("headval")
        self.clock_label.setTextFormat(Qt.RichText)
        self.clock_label.setCursor(Qt.PointingHandCursor)
        self.clock_label.setToolTip("Cliquez pour revenir à l'heure actuelle")
        self.clock_label.mousePressEvent = lambda e: self._set_frozen(None)
        h.addWidget(self.clock_label)
        h.addSpacing(10)
        h.addWidget(self._vsep())
        h.addSpacing(10)
        self.cat_dot = QLabel()
        self.cat_dot.setPixmap(icons.pixmap("dot_grey", 16))
        self.cat_label = QLabel("CAT inactif")
        self.cat_label.setObjectName("headsmall")
        h.addWidget(self.cat_dot)
        h.addWidget(self.cat_label)
        v.addWidget(head)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("maintabs")
        self.tabs.setIconSize(QSize(22, 22))
        self.tabs.addTab(self._build_qso_tab(), icons.icon("pulse", 22), "QSO")
        self.tabs.addTab(self._build_spots_tab(), icons.icon("pin", 22), "Spots")
        self.tabs.addTab(self._build_op_tab(), icons.icon("bars", 22), "Opération")
        self.stats = QTextBrowser()
        self.tabs.addTab(self.stats, icons.icon("pie", 22), "Statistiques")
        self.tabs.currentChanged.connect(self._tab_changed)
        v.addWidget(self.tabs, 1)
        self.setCentralWidget(central)

    def _build_statusbar(self):
        sb = self.statusBar()
        sb.setObjectName("status")
        sb.setSizeGripEnabled(False)
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(10, 2, 10, 2)
        lay.setSpacing(12)
        self.st_dot = QLabel()
        self.st_dot.setPixmap(icons.pixmap("dot_green", 18))
        self.st_msg = QLabel("Prêt")
        self.st_msg.setObjectName("stmsg")
        self.st_count = QLabel("Enregistrements : 0")
        st_keys = ElidedLabel("Espace : champ suivant · Échap : effacer · ⏎ : enregistrer")
        st_cmds = ElidedLabel("Commandes : 20m · CW · 14.250 · .247 · 5W · OP/ · 14:30 · +15m · NOW · QRV · QRT · SPME")
        st_cmds.setToolTip("Tapez ces commandes dans le champ indicatif puis ⏎ (voir Aide, F1)")
        st_cmds.setMinimumWidth(10)
        lay.addWidget(self.st_dot)
        lay.addWidget(self.st_msg)
        for wdg in (self.st_count, st_keys, st_cmds):
            lay.addWidget(self._vsep())
            lay.addWidget(wdg)
        lay.addStretch(1)
        self.b_upd = QPushButton("Nouvelle version")
        self.b_upd.setObjectName("updbadge")
        self.b_upd.setCursor(Qt.PointingHandCursor)
        self.b_upd.clicked.connect(lambda: self.upd.check(manual=True))
        self.b_upd.hide()
        lay.addWidget(self.b_upd)
        bars = QLabel()
        bars.setPixmap(icons.pixmap("signal", 26, 80))
        lay.addWidget(bars)
        sb.addPermanentWidget(w, 1)

    def set_status(self, msg, timeout=0):
        self.st_msg.setText(msg)
        if timeout:
            self.status_timer.start(timeout)

    def _build_qso_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(6, 8, 6, 6)
        self.log = QTableWidget(0, 11)
        self.log.setHorizontalHeaderLabels(["Heure", "Indicatif", "Bande", "Fréq.", "Mode", "Env.", "Reçu",
                                            "Réf. P2P", "Nom QTH / Pays", "Contacts", "Notes"])
        self.log.horizontalHeaderItem(9).setToolTip("Nombre de contacts avec cet indicatif, toutes opérations "
                                                    "confondues (détail au survol)")
        hh = self.log.horizontalHeader()
        hh.setStretchLastSection(False)
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        for col, wdt in enumerate((64, 112, 60, 74, 62, 52, 56, 96, 200, 84, 170)):
            self.log.setColumnWidth(col, wdt)
        # « Nom QTH / Pays » prend la place restante : tout le carnet reste visible sans défiler
        from PySide6.QtWidgets import QHeaderView
        hh.setSectionResizeMode(8, QHeaderView.Stretch)
        hh.setMinimumSectionSize(40)
        self.log.verticalHeader().hide()
        self.log.verticalHeader().setDefaultSectionSize(32)
        self.log.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.log.setAlternatingRowColors(True)
        self.log.setShowGrid(True)
        self.log.doubleClicked.connect(self.edit_qso)
        self.log.setContextMenuPolicy(Qt.CustomContextMenu)
        self.log.customContextMenuRequested.connect(self._log_menu)
        QShortcut(QKeySequence("Ctrl+R"), self, activated=lambda: self.update_contacts_web())
        v.addWidget(self.log, 1)

        self.info = InfoBar()
        v.addWidget(self.info)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.e_call = QLineEdit()
        self.e_call.setPlaceholderText("Indicatif ou commande")
        self.e_call.setToolTip("Indicatif, ou commande : 20m · 14.250 · CW · .247 · 5W · 14:30 · QRV…")
        self.e_call.setMinimumWidth(150)
        self.e_sent = QLineEdit()
        self.e_rcvd = QLineEdit()
        for e, ph in ((self.e_sent, "Env."), (self.e_rcvd, "Reçu")):
            e.setPlaceholderText(ph)
            e.setFixedWidth(76)
        self.e_p2p_prog = QComboBox()
        self.e_p2p_prog.setObjectName("bigcombo")
        self.e_p2p_prog.addItems(PROGRAM_KEYS)
        self.e_p2p_prog.setMinimumWidth(100)
        self.e_p2p_prog.setMaximumWidth(100)
        self.e_p2p = QComboBox()
        self.e_p2p.setObjectName("bigcombo")
        self.e_p2p.setEditable(True)
        self.e_p2p.setInsertPolicy(QComboBox.NoInsert)
        self.e_p2p.lineEdit().setPlaceholderText("Réf. P2P")
        self.e_p2p.setMinimumWidth(125)
        self.e_p2p.setMaximumWidth(150)
        self.e_notes = QLineEdit()
        self.e_notes.setPlaceholderText("Notes")
        self.e_notes.setMinimumWidth(90)
        self.b_log = QPushButton("  Enregistrer")
        self.b_log.setObjectName("save")
        self.b_log.setIcon(icons.icon("edit", 26))
        self.b_log.setIconSize(QSize(26, 26))
        self.b_log.setMinimumWidth(200)
        self.b_log.clicked.connect(self.submit)
        for wdg in (self.e_call, self.e_sent, self.e_rcvd, self.e_notes):
            wdg.setObjectName("big")
        for wdg in (self.e_call, self.e_sent, self.e_rcvd, self.e_p2p_prog, self.e_p2p, self.e_notes):
            row.addWidget(wdg)
        row.setStretchFactor(self.e_notes, 1)
        row.addWidget(self.b_log)
        v.addLayout(row)
        self._space = SpaceToNext(self.e_sent)
        self.e_call.installEventFilter(self._space)
        for e in (self.e_call, self.e_sent, self.e_rcvd, self.e_p2p.lineEdit(), self.e_notes):
            e.returnPressed.connect(self.submit)
        self.e_call.textEdited.connect(self._call_edited)
        QShortcut(QKeySequence(Qt.Key_Escape), w, activated=self.clear_entry)
        return w

    def _build_spots_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        row = QHBoxLayout()
        self.spot_filters = {}
        for p in SPOT_PROGRAMS:
            cb = QCheckBox(p)
            cb.stateChanged.connect(self.fill_spots)
            self.spot_filters[p] = cb
            row.addWidget(cb)
        self.f_band = QComboBox()
        self.f_band.addItem("Toutes bandes")
        self.f_band.addItems(BAND_NAMES)
        self.f_band.setToolTip("Les spots hors des bandes de votre région IARU sont grisés")
        self.f_mode = QComboBox()
        self.f_mode.addItem("Tous modes")
        self.f_mode.addItems(MODES)
        self.f_band.currentIndexChanged.connect(self.fill_spots)
        self.f_mode.currentIndexChanged.connect(self.fill_spots)
        row.addStretch()
        v.addLayout(row)
        row2 = QHBoxLayout()
        row2.addWidget(self.f_band)
        row2.addWidget(self.f_mode)
        self.spot_status = ElidedLabel("")
        row2.addWidget(self.spot_status, 1)
        b = QPushButton("Actualiser")
        b.clicked.connect(self.refresh_spots)
        row2.addWidget(b)
        v.addLayout(row2)
        self.spot_table = QTableWidget(0, 8)
        self.spot_table.setHorizontalHeaderLabels(["Heure", "Programme", "Indicatif", "Fréq.", "Mode", "Référence",
                                                   "Nom", "Commentaire"])
        self.spot_table.horizontalHeader().setStretchLastSection(True)
        self.spot_table.verticalHeader().hide()
        self.spot_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.spot_table.doubleClicked.connect(self.use_spot)
        v.addWidget(self.spot_table, 1)
        v.addWidget(QLabel("Double-clic sur un spot : la saisie est pré-remplie et, avec le CAT, la radio se cale "
                           "sur la fréquence."))
        box = QFrame()
        box.setFrameShape(QFrame.StyledPanel)
        b = QHBoxLayout(box)
        b.addWidget(QLabel("<b>Self-spot</b>"))
        self.spot_comment = QLineEdit()
        self.spot_comment.setPlaceholderText("Commentaire (facultatif)")
        b.addWidget(self.spot_comment, 1)
        for word in ("QRV", "QSY", "QRT"):
            btn = QPushButton(word)
            btn.clicked.connect(lambda _=False, wd=word: self.self_spot(
                (wd + " " + self.spot_comment.text()).strip()))
            b.addWidget(btn)
        sb = QPushButton("Spotter")
        sb.clicked.connect(lambda: self.self_spot(self.spot_comment.text()))
        b.addWidget(sb)
        self.auto_cb = QCheckBox("Auto-spot")
        self.auto_cb.toggled.connect(self._toggle_auto)
        b.addWidget(self.auto_cb)
        v.addWidget(box)
        return w

    def _build_op_tab(self):
        from PySide6.QtWidgets import QScrollArea
        outer = QWidget()
        ov = QVBoxLayout(outer)
        ov.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        w = QWidget()
        v = QVBoxLayout(w)
        self.op_form = OperationForm(self.db, self.s, w)
        v.addWidget(self.op_form, 1)
        scroll.setWidget(w)
        ov.addWidget(scroll, 1)
        row = QHBoxLayout()
        row.setContentsMargins(8, 4, 8, 8)
        save = QPushButton("Enregistrer l'opération")
        save.clicked.connect(self.save_op_form)
        upd = QPushButton("Mettre à jour les contacts (web)")
        upd.setToolTip("Recherche nom, QTH et locator de chaque correspondant sur Internet (Ctrl+R)")
        upd.clicked.connect(lambda: self.update_contacts_web())
        exp = QPushButton("Exporter les fichiers ADIF")
        exp.clicked.connect(self.export_logs)
        mp = QPushButton("Carte des QSO")
        mp.clicked.connect(self.show_map)
        row.addWidget(save)
        row.addStretch()
        row.addWidget(upd)
        row.addWidget(exp)
        row.addWidget(mp)
        ov.addLayout(row)
        return outer

    # ------------------------------------------------------------------ réglages / CAT
    def apply_settings(self):
        if hasattr(self, "banner"):
            self._update_banner()
        for p, cb in self.spot_filters.items():
            cb.blockSignals(True)
            cb.setChecked(p in self.s["spots_programs"])
            cb.blockSignals(False)
        self.spot_timer.setInterval(int(self.s["spots_refresh_s"]) * 1000)
        self.lookup = Lookup(self.s)
        self.restart_cat()

    def restart_cat(self):
        if self.cat:
            self.cat.stop()
            self.cat = None
        self.cat_ok = False
        if self.s.get("cat_mode", "aucun") == "aucun":
            self.cat_dot.setPixmap(icons.pixmap("dot_grey", 16))
            self.cat_label.setText("CAT inactif")
            return
        self.cat = CatThread(self.s)
        self.cat.vfo.connect(self._cat_vfo)
        self.cat.status.connect(self._cat_status)
        self.cat.start()

    def _cat_status(self, ok, msg):
        self.cat_ok = ok
        self.cat_dot.setPixmap(icons.pixmap("dot_green" if ok else "dot_red", 16))
        self.cat_label.setText("CAT connecté" if ok else "CAT déconnecté")
        self.cat_label.setToolTip(msg)
        self.set_status(msg, 8000)

    def _cat_vfo(self, khz, mode):
        reg = self.region()
        if khz and not band_in_region(khz, reg):
            self.flash("⚠ Radio hors bande : " + out_of_region_message(khz, reg), True)
        self.vfo["freq"] = khz
        self.vfo["band"] = band_for_freq(khz) or self.vfo.get("band")
        if mode:
            self.vfo["mode"] = mode
        self._vfo_changed(save=False)

    def closeEvent(self, ev):
        if self.op:
            self.db.update_operation(self.op["id"], vfo=self.vfo)
        if self.cat:
            self.cat.stop()
        super().closeEvent(ev)

    def _first_run(self):
        if not self.s["station_call"]:
            QMessageBox.information(self, "Bienvenue", "Bienvenue dans JCF Portable !\n\nCommencez par indiquer "
                                    "votre indicatif et votre locator, puis téléchargez les listes de références.")
            self.open_settings()
            self.open_data()

    # ------------------------------------------------------------------ opérations
    def load_operations(self, select_id=None):
        self.ops.blockSignals(True)
        self.ops.clear()
        target = None
        for op in self.db.list_operations():
            refs = " ".join(r["ref"] for r in op["refs"]) or "chasse / trafic libre"
            when = parse_iso(op["first_qso"] or op["created"]).strftime("%d/%m/%Y")
            it = QListWidgetItem()
            it.setData(Qt.UserRole, op["id"])
            row = QWidget()
            row.setObjectName("opitem")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(10, 8, 8, 8)
            rl.setSpacing(10)
            ic = QLabel()
            ic.setPixmap(icons.pixmap("calendar", 30))
            txt = QVBoxLayout()
            txt.setSpacing(1)
            t1 = QLabel(op["title"])
            t1.setObjectName("optitleitem")
            t2 = QLabel(f"{when} · {op['qso_count']} QSO · {refs}")
            t2.setObjectName("opsubitem")
            txt.addWidget(t1)
            txt.addWidget(t2)
            rl.addWidget(ic)
            rl.addLayout(txt, 1)
            row.setAttribute(Qt.WA_TransparentForMouseEvents)
            it.setSizeHint(QSize(200, 62))
            self.ops.addItem(it)
            self.ops.setItemWidget(it, row)
            if op["id"] == (select_id or (self.op and self.op["id"])):
                target = it
        self.ops.blockSignals(False)
        if target is None and self.ops.count():
            target = self.ops.item(0)
        if target:
            self.ops.setCurrentItem(target)
            self.select_operation(target.data(Qt.UserRole))
        else:
            self.op = None
            self.refresh_op_view()

    def select_operation(self, op_id):
        if self.op and self.op["id"] != op_id:
            self.db.update_operation(self.op["id"], vfo=self.vfo)
        self.op = self.db.get_operation(op_id)
        if not self.op:
            return
        saved = self.op.get("vfo") or {}
        if not self.cat_ok:
            self.vfo = dict(saved)
        else:
            self.vfo.update({k: v for k, v in saved.items() if k in ("power", "operator")})
        self.vfo.setdefault("power", self.op.get("power") or self.s["power"])
        self.vfo.setdefault("operator", self.op.get("operator_call") or self.op.get("station_call"))
        self.vfo.setdefault("mode", "SSB")
        acts = [r["program"] for r in self.op["refs"]]
        if acts:
            self.e_p2p_prog.setCurrentText(acts[0])
        self.op_form.load(self.op)
        self.refresh_op_view()
        self.e_call.setFocus()

    def refresh_op_view(self):
        if not self.op:
            self.op_title.setText("Aucune opération — Ctrl+N pour en créer une")
            self.op_refs.setText("")
            self.log.setRowCount(0)
            self.st_count.setText("Enregistrements : 0")
            self._update_banner()
            self._vfo_changed(save=False)
            return
        self.qsos = self.db.list_qsos(self.op["id"])
        self.op_title.setText(f"{self.op['title']} — {self.op['station_call']}")
        self._update_banner()
        live = [q for q in self.qsos if not q["deleted"]]
        self.st_count.setText(f"Enregistrements : {len(live)}")
        parts = [f"{len(live)} QSO"]
        for r in self.op["refs"]:
            thr = PROGRAMS.get(r["program"], {}).get("threshold")
            n = len({q["call"] for q in live})
            if not thr:
                parts.append(f"<span style='color:#9fd2ff'><b>{r['program']} {r['ref']}</b></span>")
                continue
            color = "#5ee05a" if n >= thr else "#ffb340"
            parts.append(f"<span style='color:{color}'><b>{r['program']} {r['ref']}</b> {n}/{thr}</span>")
        self.op_refs.setText("  ·  ".join(parts))
        self.fill_log()
        self._vfo_changed(save=False)
        if self.tabs.currentIndex() == 3:
            self.fill_stats()

    def fill_log(self):
        self.log.setRowCount(0)
        strike = QFont()
        strike.setStrikeOut(True)
        bold = QFont()
        bold.setBold(True)
        # nombre de contacts avec chaque indicatif dans cette opération (QSO supprimés exclus)
        # nombre de contacts avec chaque indicatif sur TOUTES les opérations (QSO supprimés exclus)
        hist = self.db.call_history({q["call"] for q in self.qsos})
        for q in self.qsos:
            i = self.log.rowCount()
            self.log.insertRow(i)
            t = parse_iso(q["start"])
            vals = [t.strftime("%H:%M"), q["call"], q["band"] or "", fmt_freq(q["freq"]) if q["freq"] else "",
                    q["mode"] or "", q["rst_sent"], q["rst_rcvd"],
                    " ".join(r["ref"] for r in q["their_refs"]),
                    " · ".join(x for x in (q["name"], q["qth"], q["country"] or dxcc.country(q["call"])) if x),
                    "", q["notes"]]
            h = hist.get(q["call"], [])
            n = len(h)
            here = sum(1 for x in h if x[4] == q["op_id"])
            vals[9] = f"× {n}" if n > 1 else ("1" if n else "")
            fl = icons.flag(q["country"]) or icons.flag(dxcc.country(q["call"]))
            for c, val in enumerate(vals):
                it = _item(val, q["id"])
                if c == 1 and fl is not None:
                    it.setIcon(QIcon(fl))
                if c == 9:
                    it.setTextAlignment(Qt.AlignCenter)
                    if n > 1:
                        it.setFont(bold)
                        it.setForeground(QColor("#ffb340"))
                        lines = [f"{parse_iso(t).strftime('%d/%m/%Y %H:%M')}  {b or ''} {m or ''}  —  {ti}"
                                 for t, b, m, ti, _ in h[:25]]
                        it.setToolTip(f"{q['call']} : {n} contacts au total, dont {here} dans cette opération\n\n"
                                      + "\n".join(lines) + ("\n…" if n > 25 else ""))
                if q["deleted"]:
                    it.setFont(strike)
                    it.setForeground(QColor("gray"))
                self.log.setItem(i, c, it)
        self.log.scrollToBottom()

    def new_operation(self):
        dlg = OperationDialog(self.db, self.s, None, self)
        if dlg.exec():
            v = dlg.form.values()
            op_id = self.db.create_operation(**v)
            self.load_operations(op_id)
            self.tabs.setCurrentIndex(0)

    def duplicate_operation(self):
        if not self.op:
            return
        new_id = self.db.duplicate_operation(self.op["id"])
        self.load_operations(new_id)
        dlg = OperationDialog(self.db, self.s, self.db.get_operation(new_id), self)
        if dlg.exec():
            self.db.update_operation(new_id, **dlg.form.values())
            self.load_operations(new_id)

    def delete_operation(self):
        if not self.op:
            return
        n = len([q for q in self.qsos if not q["deleted"]])
        if QMessageBox.question(self, "Supprimer", f"Supprimer l'opération « {self.op['title']} » ({n} QSO) ?") \
                == QMessageBox.Yes:
            self.db.delete_operation(self.op["id"])
            self.op = None
            self.load_operations()

    def save_op_form(self):
        if not self.op:
            return
        v = self.op_form.values()
        self.db.update_operation(self.op["id"], **v)
        self.op = self.db.get_operation(self.op["id"])
        self.load_operations(self.op["id"])
        self.set_status("Opération enregistrée", 4000)

    # ------------------------------------------------------------------ horloge / VFO
    def current_time(self):
        return self.frozen or now_utc()

    def _set_frozen(self, dt):
        self.frozen = dt
        self._tick()

    def _tick(self):
        t = self.current_time()
        if self.frozen:
            self.clock_label.setText(f"<span style='color:#ff6b5a'>⏸ {t.strftime('%d/%m %H:%M:%S')} UTC</span>")
        else:
            self.clock_label.setText(f"{t.strftime('%H:%M:%S')} UTC")

    def _vfo_changed(self, save=True):
        f = self.vfo.get("freq")
        band = self.vfo.get("band") or "—"
        txt = f"{fmt_freq(f)} MHz · " if f else (f"{band} · " if band != "—" else
                                                 "<span style='color:#ffb340'>Choisir la bande ▾</span> · ")
        txt += f"{self.vfo.get('mode', '')} {self.vfo.get('power', '')} W"
        if self.op and self.vfo.get("operator") and self.vfo.get("operator") != \
                (self.op.get("operator_call") or self.op.get("station_call")):
            txt += f" · op {self.vfo['operator']}"
        self.vfo_label.setText(txt if self.op else "")
        mode = self.vfo.get("mode", "SSB")
        self.e_sent.setPlaceholderText(default_rst(mode))
        self.e_rcvd.setPlaceholderText(default_rst(mode))
        if save and self.op:
            self.db.update_operation(self.op["id"], vfo=self.vfo)

    def region(self):
        """Région IARU de l'opérateur : réglage manuel, sinon d'après l'indicatif (DXCC) puis le locator."""
        r = self.s.get("iaru_region", "auto")
        if r in (1, 2, 3, "1", "2", "3"):
            return int(r)
        call = (self.op or {}).get("station_call") or self.s.get("station_call")
        reg = region_for_dxcc(dxcc.get().lookup(call)) if call else None
        if reg:
            return reg
        from jcfportable.geo import grid_to_latlon
        ll = grid_to_latlon((self.op or {}).get("grid") or self.s.get("grid"))
        return region_for_latlon(*ll) if ll else 1

    def _update_banner(self):
        """Le bandeau montre l'opérateur qui détient le logiciel (Réglages → Station)."""
        self.banner.set_owner(self.s.get("station_call") or (self.op or {}).get("station_call", ""),
                              self.s.get("operator_name", ""), self.s.get("operator_photo", ""))

    def open_vfo_dialog(self):
        """Choix à la souris de la bande, de la fréquence, du mode et de la puissance."""
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QGridLayout
        dlg = QDialog(self)
        dlg.setWindowTitle("Bande, fréquence et mode")
        lay = QVBoxLayout(dlg)
        reg = self.region()
        lay.addWidget(QLabel(f"<b>{REGION_LABELS[reg]}</b> — seules les bandes autorisées sont proposées.<br>"
                             "<b>Bande</b> (clic) — la fréquence se met au milieu de la bande, à ajuster :"))
        grid = QGridLayout()
        freq = QDoubleSpinBox()
        freq.setDecimals(3)
        freq.setRange(0, 1500)
        freq.setSuffix(" MHz")
        freq.setSingleStep(0.001)
        freq.setValue((self.vfo.get("freq") or 0) / 1000)
        freq.setObjectName("big")
        band_lbl = QLabel(self.vfo.get("band") or "—")
        band_lbl.setObjectName("headval")
        for i, b in enumerate(bands_for_region(reg)):
            btn = QPushButton(b)
            lo, hi = region_limits(b, reg)
            btn.setToolTip(f"{lo / 1000:g} – {hi / 1000:g} MHz")
            btn.setCheckable(True)
            btn.setChecked(b == self.vfo.get("band"))
            btn.setAutoExclusive(True)
            btn.clicked.connect(lambda _=False, bb=b: (freq.setValue(default_freq_for_band(bb) / 1000),
                                                       band_lbl.setText(bb)))
            grid.addWidget(btn, i // 5, i % 5)
        lay.addLayout(grid)
        form = QFormLayout()
        form.addRow("Fréquence", freq)
        form.addRow("Bande", band_lbl)
        def show_band(v):
            b = band_in_region(v * 1000, reg)
            if b:
                lo, hi = region_limits(b, reg)
                band_lbl.setText(f"{b}  <small>({lo / 1000:g} – {hi / 1000:g} MHz)</small>")
            else:
                band_lbl.setText(f"<span style='color:#ff6b5a'>{out_of_region_message(v * 1000, reg)}</span>"
                                 if v else "—")
        band_lbl.setTextFormat(Qt.RichText)
        freq.valueChanged.connect(show_band)
        show_band(freq.value())
        mode = QComboBox()
        mode.addItems(MODES)
        mode.setCurrentText(self.vfo.get("mode", "SSB"))
        form.addRow("Mode", mode)
        power = QLineEdit(str(self.vfo.get("power", "")))
        power.setPlaceholderText("W")
        form.addRow("Puissance (W)", power)
        lay.addLayout(form)
        lay.addWidget(QLabel("Astuce : au clavier, tapez directement 20m, 14.285, CW ou 5W dans le champ indicatif."))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        def ok():
            k = round(freq.value() * 1000, 3)
            if k and not band_in_region(k, reg):
                QMessageBox.warning(dlg, "Fréquence non autorisée", out_of_region_message(k, reg))
                return
            dlg.accept()
        bb.accepted.connect(ok)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        if not dlg.exec():
            return
        khz = round(freq.value() * 1000, 3)
        if khz and band_in_region(khz, reg):
            self.tune(khz, mode.currentText())
        else:
            self.tune(None, mode.currentText())
        p = power.text().strip().upper().rstrip("W").strip()
        if p:
            self.vfo["power"] = p
        self._vfo_changed()
        self.e_call.setFocus()

    def tune(self, khz=None, mode=None):
        if khz:
            self.vfo["freq"] = khz
            self.vfo["band"] = band_for_freq(khz)
        if mode:
            self.vfo["mode"] = mode
        if self.cat and self.cat_ok:
            self.cat.tune(khz, mode)
        self._vfo_changed()

    # ------------------------------------------------------------------ saisie
    def clear_entry(self):
        for e in (self.e_call, self.e_sent, self.e_rcvd, self.e_notes):
            e.clear()
        self.e_p2p.clear()
        self.e_p2p.setEditText("")
        self.lookup_data = {}
        self.info.setText(" ")
        self.e_call.setFocus()

    def flash(self, msg, error=False):
        color = "#ff6b5a" if error else "#5ee05a"
        self.info.setText(f"<span style='color:{color}'>{msg}</span>")

    def apply_command(self, cmd):
        k = cmd.kind
        if k == "error":
            self.flash(cmd.message, True)
            return
        if k == "band":
            f = default_freq_for_band(cmd.value)
            if self.cat_ok:
                self.tune(f, None)
            else:
                self.vfo["band"] = cmd.value
                self.vfo["freq"] = None
                self._vfo_changed()
        elif k == "mode":
            self.tune(None, cmd.value)
        elif k == "freq":
            self.tune(cmd.value, None)
        elif k == "power":
            self.vfo["power"] = cmd.value
            self._vfo_changed()
        elif k == "operator":
            self.vfo["operator"] = cmd.value
            self._vfo_changed()
        elif k == "time":
            base = self.frozen or now_utc()
            hh, mm, ss = cmd.value
            self._set_frozen(base.replace(hour=hh, minute=mm, second=ss))
        elif k == "date":
            base = self.frozen or now_utc()
            y, mo, d = cmd.value
            try:
                self._set_frozen(base.replace(year=y or base.year, month=mo, day=d))
            except ValueError:
                self.flash("Date invalide", True)
                return
        elif k == "offset":
            self._set_frozen((self.frozen or now_utc()) + cmd.value)
        elif k == "now":
            self._set_frozen(None)
        elif k == "spot":
            self.self_spot(cmd.value)
        self.flash("✓ " + cmd.message)

    def submit(self):
        text = self.e_call.text().strip()
        if not text:
            return
        cmd = commands.parse(text, self.vfo.get("freq"), self.region())
        if cmd:
            self.apply_command(cmd)
            self.e_call.clear()
            self.e_call.setFocus()
            return
        if not self.op:
            QMessageBox.information(self, "Opération", "Créez d'abord une opération (Ctrl+N).")
            return
        if self.vfo.get("band") and not region_limits(self.vfo["band"], self.region()):
            self.flash(f"La bande {self.vfo['band']} n'est pas autorisée en Région {self.region()}", True)
            return
        if not self.vfo.get("band"):
            self.flash("Choisissez d'abord une bande ou une fréquence : tapez par ex. 20m ou 14.250 puis ⏎", True)
            return
        reg = self.region()
        if self.vfo.get("freq") and not band_in_region(self.vfo["freq"], reg):
            self.flash("QSO refusé : " + out_of_region_message(self.vfo["freq"], reg) +
                       ". Changez de fréquence (ex. tapez 7.150).", True)
            return
        calls = commands.split_calls(text)
        mode = self.vfo.get("mode", "SSB")
        their_refs = []
        if self.e_p2p.currentText().strip():
            prog = self.e_p2p_prog.currentText()
            ref, _ = expand_ref(self.db, prog, self.e_p2p.currentText(), self.s["default_prefix"].get(prog, ""))
            their_refs = [{"program": prog, "ref": ref}]
        for n, call in enumerate(calls):
            info = self.lookup_data if (len(calls) == 1 and self.lookup_data.get("call") == call) else \
                (self.db.cached_call(call) or {})
            t = self.current_time()
            self.db.add_qso(self.op["id"], call=call, start=iso(t), freq=self.vfo.get("freq"),
                            band=self.vfo.get("band"), mode=mode,
                            rst_sent=self.e_sent.text().strip() or default_rst(mode),
                            rst_rcvd=self.e_rcvd.text().strip() or default_rst(mode),
                            their_refs=their_refs, name=info.get("name", ""), qth=info.get("qth", ""),
                            country=info.get("country", "") or dxcc.country(call), their_grid=info.get("grid", ""),
                            notes=self.e_notes.text().strip(), operator_call=self.vfo.get("operator", ""),
                            power=self.vfo.get("power", ""))
            if self.frozen:
                self.frozen = self.frozen + timedelta(minutes=1)
            if not info and self.lookup.service != "aucun":
                run_bg(self._fetch_lookup, call, on_result=self._fill_lookup_later)
        msg = f"✓ {', '.join(calls)} enregistré{'s' if len(calls) > 1 else ''}"
        bad = [c for c in calls if not commands.looks_like_call(c)]
        self.clear_entry()
        self.flash(msg + (f" — ⚠ indicatif inhabituel : {', '.join(bad)}" if bad else ""))
        self.refresh_op_view()
        self.load_operations(self.op["id"])

    def _call_edited(self, text):
        t = text.strip().upper()
        if not t or commands.parse(t, self.vfo.get("freq"), self.region()) or "," in t:
            self.info.setText(" ")
            return
        self.lookup_timer.start()

    def _lookup_now(self):
        call = commands.split_calls(self.e_call.text())
        if len(call) != 1:
            return
        call = call[0]
        self.lookup_data = {"call": call}
        self._show_info(call)
        cached = self.db.cached_call(call)
        if cached:
            self.lookup_data.update(cached)
            self._show_info(call)
        elif self.lookup.service != "aucun":
            run_bg(self._fetch_lookup, call, on_result=self._lookup_result)

    def _fetch_lookup(self, call):
        data = self.lookup.lookup(call.split("/")[0] if len(call.split("/")[0]) > 2 else call)
        if data:
            self.db.cache_call(call, data)
        return call, data

    def _lookup_result(self, res):
        call, data = res
        if data and self.lookup_data.get("call") == call:
            self.lookup_data.update(data)
            self._show_info(call)

    def _fill_lookup_later(self, res):
        call, data = res
        if not data or not self.op:
            return
        for q in self.db.list_qsos(self.op["id"]):
            if q["call"] == call and not q["name"] and not q["country"]:
                self.db.update_qso(q["id"], name=data.get("name", ""), qth=data.get("qth", ""),
                                   country=data.get("country", ""), their_grid=data.get("grid", ""))
        self.refresh_op_view()

    def _show_info(self, call):
        d = self.lookup_data
        parts = []
        country = d.get("country") or dxcc.country(call)
        ident = " - ".join(x for x in (d.get("name"), d.get("qth"), country) if x)
        if ident:
            parts.append(f"<b>{ident}</b>")
        if d.get("grid") and self.op and self.op.get("grid"):
            db_ = grid_distance(self.op["grid"], d["grid"])
            if db_:
                parts.append(f"{d['grid']} — {db_[0]:.0f} km, cap {db_[1]:.0f}°")
        prev = self.db.previous_contacts(call, exclude_op=self.op["id"] if self.op else None)
        if prev:
            parts.append(f"déjà contacté {len(prev)} fois (dernier : {parse_iso(prev[0]).strftime('%d/%m/%Y')})")
        if self.op:
            band, mode = self.vfo.get("band"), self.vfo.get("mode")
            dupe = [q for q in self.qsos if not q["deleted"] and q["call"] == call]
            if any(q["band"] == band and q["mode"] == mode for q in dupe):
                parts.append("<span style='color:#ff6b5a'><b>DOUBLON</b> sur cette bande et ce mode</span>")
            elif dupe:
                parts.append(f"déjà dans ce log ({', '.join(q['band'] or '?' for q in dupe)})")
        self.info.show_call(call, icons.flag(d.get("country")) or icons.flag(country), "  ·  ".join(parts))

    def edit_qso(self, index):
        qso_id = self.log.item(index.row(), 0).data(Qt.UserRole)
        q = self.db.get_qso(qso_id)
        dlg = QsoEditDialog(q, self)
        if dlg.exec() and dlg.action:
            self.db.update_qso(qso_id, **dlg.action[1])
            self.refresh_op_view()
            self.load_operations(self.op["id"])

    # ------------------------------------------------------------------ synchronisation entre appareils
    def sync_now(self, manual=False):
        from jcfportable import sync
        if self._syncing:
            return
        if not sync.is_configured(self.s):
            if manual:
                QMessageBox.information(self, "Synchronisation",
                                        "La synchronisation n'est pas encore configurée.\n\nRéglages → "
                                        "Synchronisation : votre Nextcloud (ou un autre serveur WebDAV), puis le "
                                        "même réglage sur votre téléphone ou tablette.")
            return
        if not manual and not self.s.get("sync_auto", True):
            return
        self._syncing = True
        self.b_sync.setEnabled(False)
        if self.op:
            self.db.update_operation(self.op["id"], vfo=self.vfo)

        def done(res):
            self._syncing = False
            self.b_sync.setEnabled(True)
            self.after_sync(res)
            self.set_status(sync.summary_text(res), 15000)

        def fail(e):
            self._syncing = False
            self.b_sync.setEnabled(True)
            self.set_status(f"Synchronisation impossible : {e}", 15000)
            if manual:
                QMessageBox.warning(self, "Synchronisation", f"Synchronisation impossible :\n{e}")

        self.set_status("Synchronisation…")
        run_bg(sync.synchronize, self.db, dict(self.s.data), on_result=done, on_error=fail)

    def after_sync(self, res):
        if res.get("ops") or res.get("qsos"):
            self.load_operations(self.op["id"] if self.op else None)

    # ------------------------------------------------------------------ mise à jour des contacts (web)
    def _log_menu(self, pos):
        from PySide6.QtWidgets import QMenu
        rows = sorted({i.row() for i in self.log.selectedIndexes()} or
                      ({self.log.rowAt(pos.y())} if self.log.rowAt(pos.y()) >= 0 else set()))
        ids = [self.log.item(r, 0).data(Qt.UserRole) for r in rows if self.log.item(r, 0)]
        m = QMenu(self)
        if ids:
            n = len(ids)
            m.addAction(f"Mettre à jour {'ce contact' if n == 1 else f'ces {n} contacts'} (recherche web)",
                        lambda: self.update_contacts_web(ids))
        m.addAction("Mettre à jour tous les contacts de l'opération (Ctrl+R)", lambda: self.update_contacts_web())
        if len(ids) == 1:
            call = self.db.get_qso(ids[0])["call"].split("/")[0] if len(
                self.db.get_qso(ids[0])["call"].split("/")[0]) > 2 else self.db.get_qso(ids[0])["call"]
            m.addSeparator()
            m.addAction(f"Ouvrir {call} sur QRZ.com",
                        lambda: QDesktopServices.openUrl(QUrl(f"https://www.qrz.com/db/{call}")))
            m.addAction(f"Ouvrir {call} sur HamQTH",
                        lambda: QDesktopServices.openUrl(QUrl(f"https://www.hamqth.com/{call}")))
            m.addSeparator()
            m.addAction("Modifier / supprimer…", lambda: self.edit_qso(self.log.model().index(rows[0], 0)))
        m.exec(self.log.viewport().mapToGlobal(pos))

    def update_contacts_web(self, qso_ids=None):
        """Complète nom, QTH, pays et locator des correspondants par une recherche sur Internet."""
        if not self.op:
            return
        qsos = [q for q in self.db.list_qsos(self.op["id"], include_deleted=False)
                if qso_ids is None or q["id"] in qso_ids]
        calls = sorted({q["call"] for q in qsos})
        if not calls:
            return
        self.set_status(f"Recherche web de {len(calls)} indicatif(s)…")
        lk = self.lookup

        def job(progress):
            res = {}
            for i, c in enumerate(calls):
                progress(int(i * 100 / len(calls)), c)
                res[c] = lk.lookup_web(c)
            return res

        def done(res):
            found, sources, missing = 0, Counter(), []
            for c, (data, src) in res.items():
                if not data:
                    missing.append(c)
                    continue
                found += 1
                sources[src] += 1
                self.db.cache_call(c, data)
                for q in qsos:
                    if q["call"] != c:
                        continue
                    upd = {k: data[v] for k, v in (("name", "name"), ("qth", "qth"), ("country", "country"),
                                                     ("their_grid", "grid")) if data.get(v)}
                    if upd:
                        self.db.update_qso(q["id"], **upd)
            self.refresh_op_view()
            srcs = ", ".join(f"{s} : {n}" for s, n in sources.items())
            msg = f"Contacts mis à jour : {found} sur {len(calls)}" + (f" ({srcs})" if srcs else "")
            self.set_status(msg, 15000)
            if missing:
                hint = "" if self.lookup.service != "aucun" else (
                    "\n\nAstuce : sans compte, seule la base HamDB (surtout USA/Canada) est interrogée. "
                    "Un compte HamQTH gratuit (Réglages → Recherche d'indicatifs) couvre aussi l'Europe.")
                QMessageBox.information(self, "Mise à jour des contacts",
                                        msg + f"\n\nNon trouvés : {', '.join(missing[:30])}"
                                        + ("…" if len(missing) > 30 else "") + hint)

        run_bg(job, on_result=done, on_error=lambda e: self.set_status(f"Recherche web impossible : {e}", 10000),
               on_progress=lambda v, c: self.set_status(f"Recherche web… {v} % ({c})"))

    # ------------------------------------------------------------------ spots
    def _tab_changed(self, idx):
        if idx == 1:
            if not self.spots_list:
                self.refresh_spots()
            self.spot_timer.start()
        else:
            self.spot_timer.stop()
        if idx == 3:
            self.fill_stats()

    def refresh_spots(self):
        progs = [p for p, cb in self.spot_filters.items() if cb.isChecked()]
        self.spot_status.setText("Chargement…")
        if "GMA" in progs and not self.s.get("gma_read_key"):
            progs = [p for p in progs if p != "GMA"]
        if "PARC" in progs and not self.s.get("parc_api_key"):
            progs = [p for p in progs if p != "PARC"]
        run_bg(spots.fetch_all, progs, int(self.s["spots_max_age_min"]), self._gma_keys(),
               on_result=self._spots_loaded,
               on_error=lambda e: self.spot_status.setText(f"⚠ {e}"))

    def _gma_keys(self):
        return {"gma_read": self.s.get("gma_read_key", ""), "gms_submit": self.s.get("gma_submit_key", ""),
                "parc": self.s.get("parc_api_key", "")}

    def _spots_loaded(self, res):
        self.spots_list, errors = res
        stamp = datetime.now(timezone.utc).strftime("%H:%M UTC")
        self.spot_status.setText(f"{len(self.spots_list)} spots à {stamp}"
                                 + (f" — ⚠ {'; '.join(errors)}" if errors else ""))
        self.spot_status.setToolTip("\n".join(errors))
        self.fill_spots()

    def fill_spots(self):
        progs = {p for p, cb in self.spot_filters.items() if cb.isChecked()}
        band = self.f_band.currentText() if self.f_band.currentIndex() > 0 else None
        mode = self.f_mode.currentText() if self.f_mode.currentIndex() > 0 else None
        worked = {q["call"] for q in self.qsos if not q["deleted"]}
        reg = self.region()
        self.spot_table.setRowCount(0)
        for s in self.spots_list:
            if s.program not in progs or (band and s.band != band) or (mode and s.mode != mode):
                continue
            i = self.spot_table.rowCount()
            self.spot_table.insertRow(i)
            vals = [s.time.strftime("%H:%M"), s.program, s.call, fmt_freq(s.freq), s.mode, s.ref, s.name, s.comment]
            fl = icons.flag(dxcc.country(s.call))
            hors = bool(s.freq) and not band_in_region(s.freq, reg)
            for c, v in enumerate(vals):
                it = _item(v, i)
                it.setData(Qt.UserRole, self.spots_list.index(s))
                if c == 2 and fl is not None:
                    it.setIcon(QIcon(fl))
                if hors:
                    it.setForeground(QColor("#7a6a8a"))
                    it.setToolTip("Hors de vos bandes : " + out_of_region_message(s.freq, reg))
                if s.call in worked:
                    it.setForeground(QColor("gray"))
                self.spot_table.setItem(i, c, it)
        self.spot_table.resizeColumnsToContents()

    def use_spot(self, index):
        s = self.spots_list[self.spot_table.item(index.row(), 0).data(Qt.UserRole)]
        reg = self.region()
        if s.freq and not band_in_region(s.freq, reg):
            QMessageBox.warning(self, "Fréquence non autorisée",
                                f"{s.call} est spotté sur une fréquence que vous ne pouvez pas utiliser :\n"
                                f"{out_of_region_message(s.freq, reg)}.")
            return
        self.tune(s.freq or None, s.mode if s.mode in MODES else None)
        self.tabs.setCurrentIndex(0)
        self.clear_entry()
        self.e_call.setText(s.call)
        if s.ref:
            self.e_p2p_prog.setCurrentText(s.program)
            self.e_p2p.clear()
            self.e_p2p.addItems(s.ref.split())
            self.e_p2p.setEditText(s.ref.split()[0])
        self._lookup_now()
        self.e_sent.setFocus()

    def self_spot(self, comment, auto=False):
        if not self.op:
            self.flash("Pas d'opération en cours", True)
            return
        f = self.vfo.get("freq")
        if not f:
            self.flash("Indiquez la fréquence exacte avant de vous spotter (ex. 14.285)", True)
            return
        acts = {}
        for r in self.op["refs"]:
            if r["program"] in SPOT_PROGRAMS:
                acts.setdefault(r["program"], []).append(r["ref"])
        if not acts:
            self.flash("Aucune référence de cette opération n'a de réseau de spots "
                       "(POTA, WWFF, GMA, WWBOTA, PARC)", True)
            return
        call = self.op["station_call"]
        mode = self.vfo.get("mode", "SSB")

        def job():
            results = []
            for prog, refs in acts.items():
                extra = f"{len(refs)}-fer: {' '.join(refs)}" if prog == "POTA" and len(refs) > 1 else ""
                err = spots.post_spot(prog, call, call, f, mode, refs[0], " ".join(x for x in (comment, extra) if x),
                                      keys=self._gma_keys())
                results.append(f"{prog} ✗ {err}" if err else f"{prog} ✓")
            return results

        def done(results):
            ok = all("✓" in r for r in results)
            self.flash(("Auto-spot : " if auto else "Spot : ") + " · ".join(results), not ok)
            self.set_status(" · ".join(results), 10000)

        run_bg(job, on_result=done, on_error=lambda e: self.flash(f"Spot impossible : {e}", True))

    def _toggle_auto(self, on):
        if on:
            self.auto_timer.start(int(self.s["autospot_interval_min"]) * 60000)
            self.self_spot("", auto=True)
        else:
            self.auto_timer.stop()

    # ------------------------------------------------------------------ stats / export / carte
    def fill_stats(self):
        if not self.op:
            self.stats.setHtml("")
            return
        live = [q for q in self.qsos if not q["deleted"]]
        calls = {q["call"] for q in live}
        by_band = Counter(q["band"] or "?" for q in live)
        by_mode = Counter(q["mode"] or "?" for q in live)
        by_day = Counter(q["start"][:10] for q in live)
        p2p = [q for q in live if q["their_refs"]]
        html = [f"<h2>{self.op['title']}</h2><p><b>{len(live)}</b> QSO, <b>{len(calls)}</b> indicatifs différents, "
                f"<b>{len(p2p)}</b> contacts P2P/S2S.</p>"]
        if live:
            t0, t1 = parse_iso(live[0]["start"]), parse_iso(live[-1]["start"])
            mins = max(1, (t1 - t0).total_seconds() / 60)
            html.append(f"<p>De {t0.strftime('%H:%M')} à {t1.strftime('%H:%M')} UTC — "
                        f"{len(live) / mins * 60:.0f} QSO/heure en moyenne.</p>")
        html.append("<h3>Validation des activations</h3><ul>")
        for r in self.op["refs"]:
            thr = PROGRAMS.get(r["program"], {}).get("threshold")
            note = PROGRAMS.get(r["program"], {}).get("note")
            if not thr:
                html.append(f"<li>{r['program']} {r['ref']} : {len(calls)} indicatifs "
                            f"(pas de minimum connu)</li>")
                continue
            if note:
                html.append(f"<li><i>{r['program']} : {note}</i></li>")
            if r["program"] in ("POTA", "PARC"):
                for day, _ in sorted(by_day.items()):
                    n = len({q["call"] for q in live if q["start"].startswith(day)})
                    html.append(f"<li>{r['program']} {r['ref']} — {day} UTC : {n}/{thr} "
                                f"{'✅ validée' if n >= thr else '⏳'}</li>")
            else:
                html.append(f"<li>{r['program']} {r['ref']} : {len(calls)}/{thr} "
                            f"{'✅ validée' if len(calls) >= thr else '⏳'}</li>")
        html.append("</ul><h3>Par bande</h3><ul>")
        html += [f"<li>{b} : {n}</li>" for b, n in sorted(by_band.items(), key=lambda x: -x[1])]
        html.append("</ul><h3>Par mode</h3><ul>")
        html += [f"<li>{m} : {n}</li>" for m, n in sorted(by_mode.items(), key=lambda x: -x[1])]
        html.append("</ul>")
        hist = self.db.call_history(calls)
        multi = sorted(((c, len(h)) for c, h in hist.items() if len(h) > 1), key=lambda x: (-x[1], x[0]))
        if multi:
            html.append("<h3>Indicatifs contactés plusieurs fois (toutes opérations)</h3><ul>")
            for c, n in multi:
                here = sum(1 for x in hist[c] if x[4] == self.op["id"])
                ops = len({x[4] for x in hist[c]})
                html.append(f"<li><b>{c}</b> : {n} fois au total, dont {here} ici "
                            f"({ops} opération{'s' if ops > 1 else ''})</li>")
            html.append("</ul>")
        if p2p:
            html.append("<h3>Contacts P2P / S2S</h3><ul>")
            html += [f"<li>{q['call']} — {' '.join(r['program'] + ' ' + r['ref'] for r in q['their_refs'])}</li>"
                     for q in p2p]
            html.append("</ul>")
        self.stats.setHtml("".join(html))

    def export_logs(self):
        if not self.op:
            return
        live = [q for q in self.qsos if not q["deleted"]]
        if not live:
            QMessageBox.information(self, "Export", "Aucun QSO à exporter.")
            return
        folder = Path(self.s["export_dir"]).expanduser() / adif.safe_name(self.op["title"])
        try:
            paths = adif.export_operation(self.op, self.qsos, folder)
        except OSError as e:
            QMessageBox.critical(self, "Export", f"Écriture impossible : {e}")
            return
        box = QMessageBox(self)
        box.setWindowTitle("Export ADIF")
        box.setText(f"{len(paths)} fichier(s) créé(s) dans :\n{folder}\n\n"
                    + "\n".join("• " + p.name for p in paths)
                    + "\n\nLes fichiers « @référence » sont à envoyer au programme (POTA, WWFF…) ; "
                      "le fichier « complet » est à importer dans votre carnet (JCFLog, QLog…).")
        open_b = box.addButton("Ouvrir le dossier", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Ok)
        box.exec()
        if box.clickedButton() == open_b:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def show_map(self):
        if not self.op:
            return
        from jcfportable.ui.mapview import MapWindow
        self._map_win = MapWindow(self.op, self.qsos, self)
        self._map_win.show()
        self._map_win.raise_()

    # ------------------------------------------------------------------ mises à jour
    def _init_updates(self):
        self.upd = Updater()
        self.upd.checked.connect(self.on_update_checked)
        self.upd.progress.connect(self.on_update_progress)
        self.upd.downloaded.connect(self.on_update_downloaded)
        self._upd_dialog = None
        self._silent_check = False
        QShortcut(QKeySequence("Ctrl+U"), self, activated=lambda: self.upd.check(manual=True))
        if self.s.get("update_check", True):
            QTimer.singleShot(4000, lambda: self.upd.check(manual=False))
        # vérification discrète toutes les 6 heures : le bouton orange apparaît, sans fenêtre
        self._upd_timer = QTimer(self, timeout=self._periodic_update_check)
        self._upd_timer.start(6 * 3600 * 1000)

    def _periodic_update_check(self):
        if self.s.get("update_check", True):
            self._silent_check = True
            self.upd.check(manual=False)

    def set_update_flag(self, on, version=""):
        self.b_upd.setVisible(on)
        if on:
            self.b_upd.setText(f"⬆ Nouvelle version {version}")
            self.b_upd.setToolTip("Cliquez pour installer la mise à jour (Ctrl+U)")

    def open_releases_page(self):
        QDesktopServices.openUrl(QUrl(RELEASES_PAGE))

    def on_update_checked(self, info, manual):
        silent, self._silent_check = self._silent_check, False
        if isinstance(info, Exception):
            if manual:
                QMessageBox.warning(self, "Mise à jour", f"Impossible de vérifier les mises à jour.\n\n{info}")
            return
        if not is_newer(info["version"]):
            self.set_update_flag(False)
            if manual:
                QMessageBox.information(self, "Mise à jour",
                                        f"Vous avez déjà la dernière version ({VERSION}).")
            return
        self.set_update_flag(True, info["version"])
        if silent and not manual:
            self.set_status(f"Nouvelle version disponible : {info['version']}")
            return
        if not manual and self.s.get("update_skip", "") == info["version"]:
            return
        self.set_status(f"Nouvelle version disponible : {info['version']}")
        notes = info["notes"].strip()
        if len(notes) > 1200:
            notes = notes[:1200] + "…"
        auto = can_self_update() and info.get("url")
        box = QMessageBox(self)
        box.setWindowTitle("Mise à jour disponible")
        box.setIconPixmap(icons.pixmap("antenna", 56))
        box.setText(f"<h3>JCF Portable {info['version']} est disponible</h3>"
                    f"<p>Vous utilisez la version {VERSION}.</p>")
        box.setInformativeText((notes + "\n\n" if notes else "") +
                               ("JCF Portable va se fermer, se mettre à jour puis se relancer tout seul. "
                                "Votre carnet et vos réglages sont conservés." if auto else
                                "Cette installation (paquet .deb ou version non compilée) se met à jour depuis "
                                "la page de téléchargement, qui va s'ouvrir."))
        b_now = box.addButton("Mettre à jour maintenant" if auto else "Ouvrir la page de téléchargement",
                              QMessageBox.AcceptRole)
        box.addButton("Plus tard", QMessageBox.RejectRole)
        b_skip = box.addButton("Ignorer cette version", QMessageBox.DestructiveRole) if not manual else None
        box.setDefaultButton(b_now)
        box.exec()
        if b_skip is not None and box.clickedButton() is b_skip:
            self.s["update_skip"] = info["version"]
            self.s.save()
            return
        if box.clickedButton() is not b_now:
            return
        if not auto:
            QDesktopServices.openUrl(QUrl(info.get("page") or RELEASES_PAGE))
            return
        from PySide6.QtWidgets import QProgressDialog
        self._upd_dialog = QProgressDialog(f"Téléchargement de JCF Portable {info['version']}…",
                                           "Annuler", 0, 100, self)
        self._upd_dialog.setWindowTitle("Mise à jour")
        self._upd_dialog.setWindowModality(Qt.WindowModal)
        self._upd_dialog.setMinimumDuration(0)
        self._upd_dialog.canceled.connect(self.upd.cancel)
        self._upd_dialog.setValue(0)
        self.upd.download(info)

    def on_update_progress(self, done, total):
        dlg = self._upd_dialog
        if dlg and total:
            dlg.setLabelText(f"Téléchargement… {done / 1e6:.1f} / {total / 1e6:.1f} Mo")
            dlg.setValue(min(99, int(done * 100 / total)))

    def on_update_downloaded(self, path):
        if self._upd_dialog:
            self._upd_dialog.reset()
            self._upd_dialog = None
        if isinstance(path, Exception):
            if "annulé" not in str(path):
                QMessageBox.warning(self, "Mise à jour", f"Le téléchargement a échoué.\n\n{path}")
            return
        try:
            install_and_restart(path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Mise à jour", f"L'installation n'a pas pu démarrer.\n\n{e}")
            return
        self.set_status("Mise à jour : redémarrage de JCF Portable…")
        self.close()

    # ------------------------------------------------------------------ fenêtres
    def open_settings(self):
        if SettingsDialog(self.s, self).exec():
            self.apply_settings()
            self.refresh_op_view()

    def open_data(self):
        DataDialog(self.db, self.s, self).exec()
        self.refresh_op_view()

    def save_manual(self):
        """Enregistre le mode d'emploi en PDF à l'endroit choisi, puis l'ouvre."""
        from PySide6.QtWidgets import QFileDialog

        from jcfportable.manual import export_pdf
        default = Path.home() / ("Documents" if (Path.home() / "Documents").is_dir() else "") / \
            f"JCF Portable {VERSION} - Mode d'emploi.pdf"
        path, _ = QFileDialog.getSaveFileName(self, "Enregistrer le mode d'emploi", str(default),
                                              "Document PDF (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        try:
            export_pdf(path)
        except OSError as e:
            QMessageBox.warning(self, "Mode d'emploi", f"Enregistrement impossible : {e}")
            return
        self.set_status(f"Mode d'emploi enregistré : {path}", 10000)
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def show_help(self):
        box = QMessageBox(self)
        box.setWindowTitle("Aide")
        box.setIconPixmap(icons.pixmap("help", 48))
        box.setText(f"""<h3>{APP_NAME} {VERSION}</h3>
<p>Carnet de trafic d'activation portable pour radioamateurs.</p>
<p><b>Démarrer :</b> Ctrl+N crée une opération (ajoutez la référence du parc ou du sommet), tapez la bande
(<code>20m</code>) ou la fréquence (<code>14.285</code>), puis les indicatifs.</p>
<p><b>Commandes dans le champ indicatif :</b><br>
<code>20m</code> bande · <code>CW</code> mode · <code>14.070</code> fréquence · <code>.247</code> derniers chiffres ·
<code>5W</code> puissance · <code>OP/F4XXX</code> opérateur · <code>14:30</code>, <code>05-09</code>,
<code>+15m</code> heure/date (saisie a posteriori) · <code>NOW</code> heure actuelle ·
<code>QRV</code> <code>QSY</code> <code>QRT</code> <code>SPME</code> self-spot.</p>
<p><b>Raccourcis :</b> Espace = champ suivant, ⏎ = enregistrer, Échap = effacer, virgules = plusieurs QSO,
« . » = « / ». Réf. P2P : tapez juste le numéro (<code>2518</code>).</p>
<p>Double-clic sur un QSO pour le corriger ou le supprimer (il reste barré et peut être restauré).</p>
<p>Carnet : {data_dir()}<br>Réglages : {config_dir()}</p>
<p>Mises à jour : vérifiées au démarrage (Ctrl+U pour vérifier tout de suite).</p>
<p>Licence GPL v3 — F4JCF.</p>""")
        b_pdf = box.addButton("Mode d'emploi (PDF)", QMessageBox.ActionRole)
        b_upd = box.addButton("Vérifier les mises à jour", QMessageBox.ActionRole)
        b_all = box.addButton("Toutes les versions", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Ok)
        box.setDefaultButton(b_pdf)
        box.exec()
        if box.clickedButton() is b_pdf:
            self.save_manual()
        elif box.clickedButton() is b_upd:
            self.upd.check(manual=True)
        elif box.clickedButton() is b_all:
            QDesktopServices.openUrl(QUrl(f"https://github.com/{'F4JCF/jcfportable'}/releases"))
