"""Fenêtres secondaires : opération, recherche de référence, données hors ligne, réglages, édition de QSO."""
from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import QDateTime, Qt, QTimeZone
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDateTimeEdit, QDialog,
                               QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGridLayout,
                               QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
                               QProgressBar, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem,
                               QTabWidget, QTextEdit, QVBoxLayout, QWidget)

from jcfportable import cat
from jcfportable.bands import MODES, REGION_LABELS, band_for_freq
from jcfportable.db import iso, parse_iso
from jcfportable.geo import grid_distance, grid_to_latlon
from jcfportable.refs import (PROGRAM_KEYS, PROGRAMS, SPOT_PROGRAMS, download_program, expand_ref,
                             import_csv, is_downloadable)
from jcfportable.ui.workers import run_bg


def _item(text, data=None):
    it = QTableWidgetItem(str(text) if text is not None else "")
    it.setFlags(it.flags() & ~Qt.ItemIsEditable)
    if data is not None:
        it.setData(Qt.UserRole, data)
    return it


# ---------------------------------------------------------------------------
class RefSearchDialog(QDialog):
    def __init__(self, db, settings, program="POTA", grid="", parent=None):
        super().__init__(parent)
        self.db, self.settings, self.grid = db, settings, grid
        self.setWindowTitle("Rechercher une référence")
        self.resize(760, 520)
        self.selected = None
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        self.prog = QComboBox()
        self.prog.addItems(PROGRAM_KEYS)
        self.prog.setCurrentText(program)
        self.text = QLineEdit()
        self.text.setPlaceholderText("Référence ou nom (ex. FR-0123, 2518, Estérel…)")
        near = QPushButton("Autour de mon locator")
        row.addWidget(self.prog)
        row.addWidget(self.text, 1)
        row.addWidget(near)
        lay.addLayout(row)
        self.info = QLabel()
        lay.addWidget(self.info)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Référence", "Nom", "Locator", "Distance"])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.verticalHeader().hide()
        self.table.doubleClicked.connect(self.accept_current)
        lay.addWidget(self.table, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept_current)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.text.textChanged.connect(self.search)
        self.text.returnPressed.connect(self.accept_current)
        self.prog.currentTextChanged.connect(self.search)
        near.clicked.connect(self.search_near)
        if grid:
            self.search_near()
        else:
            self.search()

    def _fill(self, rows):
        self.table.setRowCount(0)
        for r in rows:
            i = self.table.rowCount()
            self.table.insertRow(i)
            dist = grid_distance(self.grid, r.get("grid")) if self.grid else None
            self.table.setItem(i, 0, _item(r["ref"], r))
            self.table.setItem(i, 1, _item(r.get("name")))
            self.table.setItem(i, 2, _item(r.get("grid")))
            self.table.setItem(i, 3, _item(f"{dist[0]:.1f} km" if dist else ""))
        if rows:
            self.table.selectRow(0)
        n = self.db.count_refs(self.prog.currentText())
        self.info.setText(f"{len(rows)} résultat(s) — {n} références {self.prog.currentText()} en mémoire"
                          if n else "⚠ Liste non téléchargée : menu Données hors ligne. "
                                    "Vous pouvez quand même saisir la référence à la main.")

    def search(self):
        t = self.text.text().strip()
        p = self.prog.currentText()
        if not t:
            if self.grid:
                self.search_near()
            else:
                self._fill([])
            return
        rows = self.db.search_refs(p, t)
        ref, hit = expand_ref(self.db, p, t, self.settings["default_prefix"].get(p, ""))
        if hit and all(r["ref"] != hit["ref"] for r in rows):
            rows.insert(0, hit)
        self._fill(rows)

    def search_near(self):
        ll = grid_to_latlon(self.grid)
        if not ll:
            self.info.setText("Renseignez votre locator (6 caractères) pour chercher autour de vous.")
            return
        self._fill(self.db.refs_near(self.prog.currentText(), ll[0], ll[1]))

    def accept_current(self):
        row = self.table.currentRow()
        if row >= 0:
            data = self.table.item(row, 0).data(Qt.UserRole)
            self.selected = {"program": self.prog.currentText(), "ref": data["ref"], "name": data.get("name", "")}
        elif self.text.text().strip():
            p = self.prog.currentText()
            ref, _ = expand_ref(self.db, p, self.text.text(), self.settings["default_prefix"].get(p, ""))
            self.selected = {"program": p, "ref": ref, "name": ""}
        else:
            return
        self.accept()


# ---------------------------------------------------------------------------
class OperationForm(QWidget):
    """Formulaire d'opération : indicatif, locator, activations…"""

    def __init__(self, db, settings, parent=None):
        super().__init__(parent)
        self.db, self.settings = db, settings
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.title = QLineEdit()
        self.title.setPlaceholderText("ex. Activation Estérel")
        self.station = QLineEdit()
        self.station.setPlaceholderText("Indicatif utilisé à l'antenne, ex. F4JCF/P")
        self.operator = QLineEdit()
        self.grid = QLineEdit()
        self.grid.setMaxLength(8)
        gl = QHBoxLayout()
        gl.addWidget(self.grid)
        b = QPushButton("Mon locator")
        b.clicked.connect(lambda: self.grid.setText(self.settings["grid"]))
        gl.addWidget(b)
        self.power = QLineEdit()
        form.addRow("Titre", self.title)
        form.addRow("Indicatif station", self.station)
        form.addRow("Opérateur", self.operator)
        form.addRow("Locator", gl)
        form.addRow("Puissance (W)", self.power)
        lay.addLayout(form)
        box = QGroupBox("Activations (références activées pendant cette opération)")
        bl = QVBoxLayout(box)
        self.refs = QTableWidget(0, 3)
        self.refs.setHorizontalHeaderLabels(["Programme", "Référence", "Nom"])
        self.refs.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.refs.verticalHeader().hide()
        self.refs.setSelectionBehavior(QAbstractItemView.SelectRows)
        bl.addWidget(self.refs)
        br = QHBoxLayout()
        add = QPushButton("Ajouter une référence…")
        rem = QPushButton("Retirer")
        add.clicked.connect(self.add_ref)
        rem.clicked.connect(lambda: self.refs.removeRow(self.refs.currentRow()))
        br.addWidget(add)
        br.addWidget(rem)
        br.addStretch()
        bl.addLayout(br)
        lay.addWidget(box)
        lay.addWidget(QLabel("Notes"))
        self.notes = QTextEdit()
        self.notes.setMaximumHeight(90)
        lay.addWidget(self.notes)

    def add_ref(self):
        prog = "POTA"
        if self.refs.rowCount():
            prog = self.refs.item(self.refs.rowCount() - 1, 0).text()
        dlg = RefSearchDialog(self.db, self.settings, prog, self.grid.text(), self)
        if dlg.exec() and dlg.selected:
            s = dlg.selected
            self._add_row(s["program"], s["ref"], s.get("name", ""))
            if not self.grid.text():
                hit = self.db.find_ref(s["program"], s["ref"])
                if hit and hit.get("grid"):
                    self.grid.setText(hit["grid"])
            if not self.title.text():
                self.title.setText(f"{s['program']} {s['ref']} {s.get('name', '')}".strip())

    def _add_row(self, prog, ref, name):
        i = self.refs.rowCount()
        self.refs.insertRow(i)
        self.refs.setItem(i, 0, _item(prog))
        self.refs.setItem(i, 1, _item(ref))
        self.refs.setItem(i, 2, _item(name))

    def load(self, op=None):
        s = self.settings
        op = op or {}
        self.title.setText(op.get("title", ""))
        self.station.setText(op.get("station_call") or s["station_call"])
        self.operator.setText(op.get("operator_call") or s["operator_call"] or s["station_call"])
        self.grid.setText(op.get("grid") or s["grid"])
        self.power.setText(op.get("power") or s["power"])
        self.refs.setRowCount(0)
        for r in op.get("refs", []):
            hit = self.db.find_ref(r["program"], r["ref"])
            self._add_row(r["program"], r["ref"], hit["name"] if hit else "")
        self.notes.setPlainText(op.get("notes", ""))

    def values(self):
        refs = [{"program": self.refs.item(i, 0).text(), "ref": self.refs.item(i, 1).text()}
                for i in range(self.refs.rowCount())]
        title = self.title.text().strip() or datetime.now().strftime("Opération du %d/%m/%Y")
        return {"title": title, "station_call": self.station.text().strip().upper(),
                "operator_call": self.operator.text().strip().upper(), "grid": self.grid.text().strip(),
                "power": self.power.text().strip(), "refs": refs, "notes": self.notes.toPlainText()}


class OperationDialog(QDialog):
    def __init__(self, db, settings, op=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Nouvelle opération" if not op else "Opération")
        self.resize(620, 560)
        lay = QVBoxLayout(self)
        self.form = OperationForm(db, settings, self)
        self.form.load(op)
        lay.addWidget(self.form)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _ok(self):
        if not self.form.station.text().strip():
            QMessageBox.warning(self, "Indicatif manquant", "Indiquez l'indicatif de la station.")
            return
        self.accept()


# ---------------------------------------------------------------------------
class DataDialog(QDialog):
    """Listes de références pour un usage hors ligne, et base des pays (DXCC)."""

    def __init__(self, db, settings=None, parent=None):
        super().__init__(parent)
        self.db = db
        self.settings = settings
        self.setWindowTitle("Données hors ligne")
        self.resize(860, 680)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Téléchargez les listes à la maison : elles servent ensuite sur le terrain, "
                             "sans réseau.\nPOTA et WWFF changent souvent : une mise à jour par mois est conseillée.\n"
                             "DFCF, DMF, DPLF, IOTA, ARLHS et WCA ne publient pas de liste téléchargeable : saisissez "
                             "la référence à la main, ou importez un fichier CSV (référence ; nom ; latitude ; longitude)."))
        self.rows = PROGRAM_KEYS + ["DXCC"]
        self.table = QTableWidget(len(self.rows), 4)
        self.table.setHorizontalHeaderLabels(["Programme", "Références", "Mise à jour", ""])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setColumnWidth(1, 110)
        self.table.setColumnWidth(2, 150)
        self.table.setColumnWidth(3, 130)
        self.table.verticalHeader().hide()
        for i, p in enumerate(self.rows):
            label = "Pays des indicatifs (DXCC, cty.csv) — drapeaux" if p == "DXCC" else PROGRAMS[p]["label"]
            self.table.setItem(i, 0, _item(label))
            if p == "DXCC" or is_downloadable(p):
                b = QPushButton("Télécharger")
                b.clicked.connect(lambda _=False, prog=p: self.download([prog]))
            else:
                b = QPushButton("Importer CSV…")
                b.clicked.connect(lambda _=False, prog=p: self.import_file(prog))
            self.table.setCellWidget(i, 3, b)
        lay.addWidget(self.table)
        self.bar = QProgressBar()
        self.msg = QLabel()
        self.msg.setWordWrap(True)
        lay.addWidget(self.bar)
        lay.addWidget(self.msg)
        row = QHBoxLayout()
        all_b = QPushButton("Tout télécharger")
        all_b.clicked.connect(lambda: self.download([p for p in self.rows if p == "DXCC" or (
            is_downloadable(p) and (p != "PARC" or self._keys().get("parc")))]))
        close = QPushButton("Fermer")
        close.clicked.connect(self.accept)
        row.addWidget(all_b)
        row.addStretch()
        row.addWidget(close)
        lay.addLayout(row)
        self.queue = []
        self.refresh()

    def _keys(self):
        return {"parc": (self.settings.get("parc_api_key", "") if self.settings else "")}

    def refresh(self):
        from jcfportable import dxcc
        for i, p in enumerate(self.rows):
            if p == "DXCC":
                d = dxcc.get()
                n = len(d.entities)
                loc = dxcc.DXCC.local_path()
                when = datetime.fromtimestamp(loc.stat().st_mtime).strftime("%d/%m/%Y %H:%M") if loc.exists() \
                    else ("fournie" if n else "jamais")
                self.table.setItem(i, 1, _item(f"{n} pays"))
                self.table.setItem(i, 2, _item(when))
                continue
            self.table.setItem(i, 1, _item(f"{self.db.count_refs(p):,}".replace(",", " ")))
            upd = self.db.get_meta(f"refs_updated_{p}")
            txt = parse_iso(upd).strftime("%d/%m/%Y %H:%M") if upd else (
                "jamais" if is_downloadable(p) else "saisie manuelle")
            self.table.setItem(i, 2, _item(txt))

    def import_file(self, program):
        path, _ = QFileDialog.getOpenFileName(self, f"Importer une liste {program}", "",
                                              "Fichiers CSV (*.csv *.txt);;Tous les fichiers (*)")
        if not path:
            return
        try:
            n = import_csv(self.db, program, path)
        except (OSError, ValueError) as e:
            self.msg.setText(f"⚠ {program} : import impossible ({e})")
            return
        self.msg.setText(f"{program} : {n} références importées")
        self.refresh()

    def download(self, programs):
        if self.queue:
            return
        self.queue = list(programs)
        self._next()

    def _next(self):
        if not self.queue:
            self.refresh()
            return
        p = self.queue.pop(0)
        if p == "DXCC":
            from jcfportable import dxcc
            job, args = dxcc.get().update, ()
            done = "pays"
        else:
            job, args = download_program, (self.db, p)
            done = "références enregistrées"
        kwargs = {} if p == "DXCC" else {"keys": self._keys()}
        run_bg(job, *args, **kwargs,
               on_result=lambda n: (self.msg.setText(f"{p} : {n} {done}"), self.refresh(), self._next()),
               on_error=lambda e: (self.msg.setText(f"⚠ {p} : {e}"), self._next()),
               on_progress=lambda v, m: (self.bar.setValue(v), self.msg.setText(m)))


# ---------------------------------------------------------------------------
class SettingsDialog(QDialog):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.s = settings
        self.setWindowTitle("Réglages")
        self.resize(640, 520)
        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        lay.addWidget(tabs)

        # Station
        w = QWidget()
        f = QFormLayout(w)
        self.call = QLineEdit(settings["station_call"])
        self.oper = QLineEdit(settings["operator_call"])
        self.grid = QLineEdit(settings["grid"])
        self.power = QLineEdit(settings["power"])
        f.addRow("Indicatif par défaut", self.call)
        f.addRow("Opérateur", self.oper)
        self.op_name = QLineEdit(settings.get("operator_name", ""))
        self.op_name.setPlaceholderText("Prénom ou nom affiché dans le bandeau (facultatif)")
        f.addRow("Nom affiché", self.op_name)
        self.photo_path = settings.get("operator_photo", "")
        prow = QHBoxLayout()
        self.photo_prev = QLabel()
        self.photo_prev.setFixedSize(56, 56)
        self.photo_prev.setStyleSheet("border:1px solid #2f7fd0; border-radius:28px;")
        self._show_photo()
        b_pick = QPushButton("Choisir…")
        b_pick.clicked.connect(self._pick_photo)
        b_web = QPushButton("Récupérer (QRZ / HamQTH)")
        b_web.setToolTip("Télécharge la photo de votre fiche QRZ.com ou HamQTH (recherche d'indicatifs à "
                         "configurer dans l'onglet suivant)")
        b_web.clicked.connect(self._fetch_photo)
        b_del = QPushButton("Retirer")
        b_del.clicked.connect(lambda: (setattr(self, "photo_path", ""), self._show_photo()))
        prow.addWidget(self.photo_prev)
        prow.addWidget(b_pick)
        prow.addWidget(b_web)
        prow.addWidget(b_del)
        prow.addStretch()
        f.addRow("Photo ou logo", prow)
        self.photo_msg = QLabel("")
        self.photo_msg.setWordWrap(True)
        f.addRow("", self.photo_msg)
        f.addRow("Locator (6 caractères)", self.grid)
        f.addRow("Puissance par défaut (W)", self.power)
        self.region = QComboBox()
        self.region.addItem("Automatique (d'après l'indicatif)", "auto")
        for r in (1, 2, 3):
            self.region.addItem(REGION_LABELS[r], r)
        cur = settings.get("iaru_region", "auto")
        self.region.setCurrentIndex(max(0, self.region.findData(int(cur) if str(cur) in ("1", "2", "3")
                                                                else "auto")))
        f.addRow("Région IARU", self.region)
        f.addRow(QLabel("Les bandes et fréquences hors de votre région sont refusées à la saisie."))
        f.addRow(QLabel("<b>Préfixes pour la saisie courte</b> (taper « 123 » donne FR-0123)"))
        self.prefixes = {}
        for p in PROGRAM_KEYS:
            e = QLineEdit(settings["default_prefix"].get(p, ""))
            self.prefixes[p] = e
            f.addRow(f"Préfixe {p}", e)
        tabs.addTab(w, "Station")

        # Recherche d'indicatifs
        w = QWidget()
        f = QFormLayout(w)
        self.lk_service = QComboBox()
        self.lk_service.addItem("Aucune", "aucun")
        self.lk_service.addItem("HamQTH (gratuit)", "hamqth")
        self.lk_service.addItem("QRZ.com (abonnement XML)", "qrz")
        self.lk_service.setCurrentIndex(max(0, self.lk_service.findData(settings["lookup_service"])))
        self.lk_user = QLineEdit(settings["lookup_user"])
        self.lk_pass = QLineEdit(settings["lookup_password"])
        self.lk_pass.setEchoMode(QLineEdit.Password)
        f.addRow("Service", self.lk_service)
        f.addRow("Identifiant", self.lk_user)
        f.addRow("Mot de passe", self.lk_pass)
        f.addRow(QLabel("Le mot de passe est enregistré uniquement sur ce PC, dans le dossier des réglages."))
        tabs.addTab(w, "Recherche d'indicatifs")

        # CAT
        w = QWidget()
        f = QFormLayout(w)
        self.cat_mode = QComboBox()
        self.cat_mode.addItem("Pas de CAT (saisie manuelle de la fréquence)", "aucun")
        self.cat_mode.addItem("Radio branchée sur ce PC (le logiciel lance rigctld)", "rigctld_local")
        self.cat_mode.addItem("rigctld déjà lancé ailleurs (réseau, Raspberry…)", "rigctld_distant")
        self.cat_mode.setCurrentIndex(max(0, self.cat_mode.findData(settings["cat_mode"])))
        f.addRow("Mode CAT", self.cat_mode)
        self.rig_filter = QLineEdit()
        self.rig_filter.setPlaceholderText("Filtrer : yaesu 991, icom 705, kenwood…")
        self.rig = QComboBox()
        self.rigs = cat.list_rigs()
        f.addRow("Chercher la radio", self.rig_filter)
        f.addRow("Radio (Hamlib)", self.rig)
        self.rig_filter.textChanged.connect(self._fill_rigs)
        self._fill_rigs()
        if not self.rigs:
            f.addRow(QLabel("⚠ Hamlib introuvable : réinstallez JCF Portable (Windows) ou installez libhamlib-utils (Linux)."))
        prow = QHBoxLayout()
        self.port = QComboBox()
        self.port.setEditable(True)
        self.port.addItems(cat.serial_ports())
        self.port.setCurrentText(settings["cat_port"])
        rb = QPushButton("↻")
        rb.setMaximumWidth(36)
        rb.clicked.connect(lambda: (self.port.clear(), self.port.addItems(cat.serial_ports())))
        prow.addWidget(self.port, 1)
        prow.addWidget(rb)
        f.addRow("Port série", prow)
        self.baud = QComboBox()
        self.baud.addItems(["4800", "9600", "19200", "38400", "57600", "115200"])
        self.baud.setCurrentText(str(settings["cat_baud"]))
        f.addRow("Vitesse (bauds)", self.baud)
        self.civ = QLineEdit(str(settings.get("cat_civ", "")))
        self.civ.setPlaceholderText("Icom uniquement, ex. 0xA4 (laisser vide sinon)")
        f.addRow("Adresse CI-V", self.civ)
        self.host = QLineEdit(settings["cat_host"])
        self.tcp = QSpinBox()
        self.tcp.setRange(1, 65535)
        self.tcp.setValue(int(settings["cat_tcp_port"]))
        f.addRow("Hôte rigctld (mode réseau)", self.host)
        f.addRow("Port TCP rigctld", self.tcp)
        self.digital = QComboBox()
        self.digital.addItems(["FT8", "FT4", "RTTY", "PSK31", "JS8", "DATA"])
        self.digital.setCurrentText(settings["cat_digital_mode"])
        f.addRow("Mode noté quand la radio est en DATA", self.digital)
        self.extra = QLineEdit(settings.get("cat_extra", ""))
        self.extra.setPlaceholderText("Options rigctld avancées, ex. --set-conf=rts_state=OFF")
        f.addRow("Options supplémentaires", self.extra)
        test = QPushButton("Tester la liaison")
        test.clicked.connect(self.test_cat)
        self.test_msg = QLabel()
        self.test_msg.setWordWrap(True)
        f.addRow(test, self.test_msg)
        tabs.addTab(w, "CAT (Hamlib)")

        # Spots / export
        w = QWidget()
        f = QFormLayout(w)
        self.spot_prog = {}
        pl = QHBoxLayout()
        for p in SPOT_PROGRAMS:
            cb = QCheckBox(p)
            cb.setChecked(p in settings["spots_programs"])
            self.spot_prog[p] = cb
            pl.addWidget(cb)
        f.addRow("Spots à afficher", pl)
        self.gma_read = QLineEdit(settings.get("gma_read_key", ""))
        self.gma_read.setPlaceholderText("GMA-xxxxxxxx (lecture des spots GMA)")
        self.gma_submit = QLineEdit(settings.get("gma_submit_key", ""))
        self.gma_submit.setPlaceholderText("GMS-xxxxxxxx (envoi de spots GMA)")
        self.gma_submit.setEchoMode(QLineEdit.Password)
        f.addRow("Clé GMA de lecture", self.gma_read)
        self.parc_key = QLineEdit(settings.get("parc_api_key", ""))
        self.parc_key.setPlaceholderText("clé API PARC (liste des parcs et spots PARC)")
        self.parc_key.setEchoMode(QLineEdit.Password)
        f.addRow("Clé API PARC", self.parc_key)
        f.addRow("Clé GMS d'envoi", self.gma_submit)
        note = QLabel("GMA et PARC exigent des clés personnelles : GMA sur cqgma.org (page « API »), PARC sur "
                      "parc-community.com (page Contact). Sans clé, ces spots sont simplement ignorés.")
        note.setWordWrap(True)
        f.addRow(note)
        self.refresh = QSpinBox()
        self.refresh.setRange(30, 600)
        self.refresh.setValue(int(settings["spots_refresh_s"]))
        self.refresh.setSuffix(" s")
        f.addRow("Actualisation des spots", self.refresh)
        self.max_age = QSpinBox()
        self.max_age.setRange(5, 240)
        self.max_age.setValue(int(settings["spots_max_age_min"]))
        self.max_age.setSuffix(" min")
        f.addRow("Âge maximum des spots", self.max_age)
        self.auto = QSpinBox()
        self.auto.setRange(5, 60)
        self.auto.setValue(int(settings["autospot_interval_min"]))
        self.auto.setSuffix(" min")
        f.addRow("Intervalle de l'auto-spot", self.auto)
        el = QHBoxLayout()
        self.export_dir = QLineEdit(settings["export_dir"])
        eb = QPushButton("…")
        eb.setMaximumWidth(36)
        eb.clicked.connect(self._pick_dir)
        el.addWidget(self.export_dir, 1)
        el.addWidget(eb)
        f.addRow("Dossier des exports ADIF", el)
        self.upd_check = QCheckBox("Vérifier les nouvelles versions au démarrage")
        self.upd_check.setChecked(bool(settings.get("update_check", True)))
        f.addRow("Mises à jour", self.upd_check)
        tabs.addTab(w, "Spots et exports")

        # Synchronisation entre appareils (PC, téléphone, tablette)
        w = QWidget()
        f = QFormLayout(w)
        intro = QLabel("Vos opérations et QSO sont échangés entre vos appareils (PC Windows/Linux, téléphone ou "
                       "tablette Android) par un dossier de votre Nextcloud, de kDrive ou de tout serveur WebDAV. "
                       "Chaque appareil garde son propre carnet ; la modification la plus récente l'emporte.")
        intro.setWordWrap(True)
        f.addRow(intro)
        self.sync_kind = QComboBox()
        self.sync_kind.addItem("Nextcloud", "nextcloud")
        self.sync_kind.addItem("Autre serveur WebDAV (adresse complète du dossier)", "webdav")
        self.sync_kind.setCurrentIndex(max(0, self.sync_kind.findData(settings.get("sync_kind", "nextcloud"))))
        f.addRow("Service", self.sync_kind)
        self.sync_server = QLineEdit(settings.get("sync_server", ""))
        self.sync_server.setPlaceholderText("ex. https://cloud.mondomaine.fr")
        self.sync_folder = QLineEdit(settings.get("sync_folder", "JCFPortable"))
        self.sync_url = QLineEdit(settings.get("sync_url", "") if settings.get("sync_kind") == "webdav" else "")
        self.sync_url.setPlaceholderText("https://…/dossier/ (adresse WebDAV complète)")
        self.sync_user = QLineEdit(settings.get("sync_user", ""))
        self.sync_pass = QLineEdit(settings.get("sync_password", ""))
        self.sync_pass.setEchoMode(QLineEdit.Password)
        self.sync_pass.setPlaceholderText("mot de passe d'application conseillé")
        f.addRow("Adresse du serveur", self.sync_server)
        f.addRow("Dossier", self.sync_folder)
        f.addRow("Adresse WebDAV", self.sync_url)
        f.addRow("Identifiant", self.sync_user)
        f.addRow("Mot de passe", self.sync_pass)
        self.sync_auto = QCheckBox("Synchroniser automatiquement (au démarrage, puis toutes les 10 minutes)")
        self.sync_auto.setChecked(bool(settings.get("sync_auto", True)))
        f.addRow(self.sync_auto)
        tip = QLabel("Nextcloud : Paramètres personnels → Sécurité → « Créer un mot de passe d'application ». "
                     "Utilisez le même dossier sur tous vos appareils.")
        tip.setWordWrap(True)
        f.addRow(tip)
        tb = QPushButton("Tester et synchroniser maintenant")
        self.sync_msg = QLabel()
        self.sync_msg.setWordWrap(True)
        tb.clicked.connect(self.test_sync)
        f.addRow(tb, self.sync_msg)

        def kind_changed():
            nc = self.sync_kind.currentData() == "nextcloud"
            for wdg in (self.sync_server, self.sync_folder):
                wdg.setEnabled(nc)
            self.sync_url.setEnabled(not nc)
        self.sync_kind.currentIndexChanged.connect(kind_changed)
        kind_changed()
        tabs.addTab(w, "Synchronisation")

        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    # --- synchronisation -----------------------------------------------------------
    def test_sync(self):
        from jcfportable import sync
        tmp = dict(self.s.data)
        self._apply(tmp)
        db = getattr(self.parent(), "db", None)
        if db is None:
            return
        if not sync.is_configured(tmp):
            self.sync_msg.setText("Renseignez l'adresse, l'identifiant et le mot de passe.")
            return
        self.sync_msg.setText("Synchronisation en cours…")

        def ok(res):
            self.sync_msg.setText("✅ " + sync.summary_text(res))
            if hasattr(self.parent(), "after_sync"):
                self.parent().after_sync(res)

        run_bg(sync.synchronize, db, tmp, on_result=ok, on_error=lambda e: self.sync_msg.setText(f"❌ {e}"))

    # --- photo / logo de l'opérateur -------------------------------------------------
    def _show_photo(self):
        from PySide6.QtGui import QPixmap
        pm = QPixmap(self.photo_path) if self.photo_path and Path(self.photo_path).exists() else QPixmap()
        if pm.isNull():
            self.photo_prev.setText("—")
            self.photo_prev.setAlignment(Qt.AlignCenter)
            self.photo_prev.setPixmap(QPixmap())
        else:
            self.photo_prev.setPixmap(pm.scaled(56, 56, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def _store_photo(self, src_bytes, ext):
        from jcfportable.config import config_dir
        for old in config_dir().glob("photo-operateur.*"):
            old.unlink(missing_ok=True)
        dest = config_dir() / f"photo-operateur{ext}"
        dest.write_bytes(src_bytes)
        self.photo_path = str(dest)
        self._show_photo()

    def _pick_photo(self):
        path, _ = QFileDialog.getOpenFileName(self, "Photo ou logo", str(Path.home()),
                                              "Images (*.png *.jpg *.jpeg *.gif *.bmp *.webp)")
        if not path:
            return
        try:
            self._store_photo(Path(path).read_bytes(), Path(path).suffix.lower() or ".png")
            self.photo_msg.setText("Photo enregistrée (copiée dans le dossier des réglages).")
        except OSError as e:
            self.photo_msg.setText(f"⚠ {e}")

    def _fetch_photo(self):
        from jcfportable.lookup import Lookup
        tmp = dict(self.s.data)
        self._apply(tmp)
        call = tmp.get("station_call", "")
        if not call:
            self.photo_msg.setText("Indiquez d'abord votre indicatif.")
            return
        if tmp.get("lookup_service", "aucun") == "aucun":
            self.photo_msg.setText("Configurez d'abord la recherche d'indicatifs (QRZ.com ou HamQTH) dans "
                                   "l'onglet suivant, ou choisissez une image avec « Choisir… ».")
            return
        self.photo_msg.setText("Recherche de votre photo…")

        def job():
            import requests

            from jcfportable import USER_AGENT
            data = Lookup(tmp).lookup(call.split("/")[0])
            url = (data or {}).get("image")
            if not url:
                raise RuntimeError("aucune photo sur votre fiche")
            r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=20)
            r.raise_for_status()
            ext = Path(url.split("?")[0]).suffix.lower()
            return r.content, ext if ext in (".jpg", ".jpeg", ".png", ".gif", ".webp") else ".jpg"

        run_bg(job, on_result=lambda res: (self._store_photo(*res),
                                           self.photo_msg.setText("Photo récupérée depuis votre fiche.")),
               on_error=lambda e: self.photo_msg.setText(f"⚠ Photo introuvable : {e}"))

    def _fill_rigs(self):
        flt = self.rig_filter.text().lower().split()
        cur = int(self.s.get("cat_model", 0))
        self.rig.clear()
        for num, label in self.rigs:
            text = f"{label} (#{num})"
            if all(w in text.lower() for w in flt):
                self.rig.addItem(text, num)
        i = self.rig.findData(cur)
        if i >= 0:
            self.rig.setCurrentIndex(i)

    def _pick_dir(self):
        d = QFileDialog.getExistingDirectory(self, "Dossier des exports", self.export_dir.text())
        if d:
            self.export_dir.setText(d)

    def _apply(self, target):
        target["station_call"] = self.call.text().strip().upper()
        target["operator_call"] = self.oper.text().strip().upper()
        target["operator_name"] = self.op_name.text().strip()
        target["operator_photo"] = self.photo_path
        target["grid"] = self.grid.text().strip()
        target["power"] = self.power.text().strip()
        target["iaru_region"] = self.region.currentData()
        target["default_prefix"] = {p: e.text().strip().upper() for p, e in self.prefixes.items()}
        target["lookup_service"] = self.lk_service.currentData()
        target["lookup_user"] = self.lk_user.text().strip()
        target["lookup_password"] = self.lk_pass.text()
        target["cat_mode"] = self.cat_mode.currentData()
        if self.rig.currentData() is not None:
            target["cat_model"] = int(self.rig.currentData())
            target["cat_model_label"] = self.rig.currentText()
        target["cat_port"] = self.port.currentText().strip()
        target["cat_baud"] = int(self.baud.currentText())
        target["cat_civ"] = self.civ.text().strip()
        target["cat_host"] = self.host.text().strip()
        target["cat_tcp_port"] = self.tcp.value()
        target["cat_digital_mode"] = self.digital.currentText()
        target["cat_extra"] = self.extra.text().strip()
        target["gma_read_key"] = self.gma_read.text().strip()
        target["parc_api_key"] = self.parc_key.text().strip()
        target["gma_submit_key"] = self.gma_submit.text().strip()
        target["spots_programs"] = [p for p, cb in self.spot_prog.items() if cb.isChecked()]
        target["spots_refresh_s"] = self.refresh.value()
        target["spots_max_age_min"] = self.max_age.value()
        target["autospot_interval_min"] = self.auto.value()
        target["export_dir"] = self.export_dir.text().strip()
        target["update_check"] = self.upd_check.isChecked()
        from jcfportable.sync import nextcloud_url
        kind = self.sync_kind.currentData()
        target["sync_kind"] = kind
        target["sync_server"] = self.sync_server.text().strip()
        target["sync_folder"] = self.sync_folder.text().strip() or "JCFPortable"
        target["sync_user"] = self.sync_user.text().strip()
        target["sync_password"] = self.sync_pass.text()
        target["sync_auto"] = self.sync_auto.isChecked()
        if kind == "nextcloud":
            target["sync_url"] = (nextcloud_url(target["sync_server"], target["sync_user"], target["sync_folder"])
                                  if target["sync_server"] and target["sync_user"] else "")
        else:
            target["sync_url"] = self.sync_url.text().strip()

    def test_cat(self):
        tmp = dict(self.s.data)
        self._apply(tmp)
        tmp["cat_tcp_port"] = int(tmp["cat_tcp_port"]) + 7  # port à part pour ne pas gêner la liaison en cours
        self.test_msg.setText("Test en cours…")

        def job():
            rig = cat.RigCtl(tmp)
            if tmp["cat_mode"] == "rigctld_distant":
                tmp["cat_tcp_port"] -= 7
            if not rig.start():
                return f"❌ {rig.last_error}"
            try:
                f, m, hm = rig.read()
                return f"✅ Radio OK : {f / 1000:.4f} MHz, mode {hm}"
            except OSError as e:
                return f"❌ {e}"
            finally:
                rig.stop()

        run_bg(job, on_result=self.test_msg.setText, on_error=lambda e: self.test_msg.setText(f"❌ {e}"))

    def save(self):
        self._apply(self.s.data)
        self.s.save()
        self.accept()


# ---------------------------------------------------------------------------
def refs_to_text(refs):
    return ", ".join(f"{r['program']}:{r['ref']}" for r in refs)


def text_to_refs(text):
    out = []
    for part in text.split(","):
        part = part.strip()
        if ":" in part:
            p, r = part.split(":", 1)
            if p.strip().upper() in PROGRAMS and r.strip():
                out.append({"program": p.strip().upper(), "ref": r.strip().upper()})
    return out


class QsoEditDialog(QDialog):
    def __init__(self, qso, parent=None):
        super().__init__(parent)
        self.q = qso
        self.action = None
        self.setWindowTitle(f"QSO avec {qso['call']}")
        lay = QVBoxLayout(self)
        g = QGridLayout()
        self.call = QLineEdit(qso["call"])
        self.when = QDateTimeEdit()
        self.when.setTimeZone(QTimeZone.utc())
        self.when.setDisplayFormat("dd/MM/yyyy HH:mm:ss 'UTC'")
        self.when.setDateTime(QDateTime.fromSecsSinceEpoch(int(parse_iso(qso["start"]).timestamp()), QTimeZone.utc()))
        self.freq = QDoubleSpinBox()
        self.freq.setRange(0, 1500000)
        self.freq.setDecimals(1)
        self.freq.setSuffix(" kHz")
        self.freq.setValue(qso.get("freq") or 0)
        self.mode = QComboBox()
        self.mode.addItems(MODES)
        self.mode.setCurrentText(qso.get("mode") or "SSB")
        self.sent = QLineEdit(qso.get("rst_sent") or "")
        self.rcvd = QLineEdit(qso.get("rst_rcvd") or "")
        self.refs = QLineEdit(refs_to_text(qso.get("their_refs", [])))
        self.refs.setPlaceholderText("POTA:FR-0001, SOTA:F/AM-468")
        self.name = QLineEdit(qso.get("name") or "")
        self.qth = QLineEdit(qso.get("qth") or "")
        self.country = QLineEdit(qso.get("country") or "")
        self.grid = QLineEdit(qso.get("their_grid") or "")
        self.notes = QLineEdit(qso.get("notes") or "")
        rows = [("Indicatif", self.call), ("Date / heure", self.when), ("Fréquence", self.freq), ("Mode", self.mode),
                ("RST envoyé", self.sent), ("RST reçu", self.rcvd), ("Réf. chassées (P2P)", self.refs),
                ("Nom", self.name), ("QTH", self.qth), ("Pays", self.country), ("Locator", self.grid),
                ("Notes", self.notes)]
        for i, (lab, wid) in enumerate(rows):
            g.addWidget(QLabel(lab), i, 0)
            g.addWidget(wid, i, 1)
        lay.addLayout(g)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        dele = bb.addButton("Restaurer" if qso.get("deleted") else "Supprimer", QDialogButtonBox.DestructiveRole)
        dele.clicked.connect(self._toggle_delete)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _toggle_delete(self):
        self.action = ("delete", {"deleted": 0 if self.q.get("deleted") else 1})
        self.accept()

    def _save(self):
        dt = datetime.fromtimestamp(self.when.dateTime().toSecsSinceEpoch(), timezone.utc)
        f = self.freq.value() or None
        self.action = ("save", {
            "call": self.call.text().strip().upper(), "start": iso(dt), "freq": f,
            "band": band_for_freq(f) if f else self.q.get("band"), "mode": self.mode.currentText(),
            "rst_sent": self.sent.text().strip(), "rst_rcvd": self.rcvd.text().strip(),
            "their_refs": text_to_refs(self.refs.text()), "name": self.name.text().strip(),
            "qth": self.qth.text().strip(), "country": self.country.text().strip(),
            "their_grid": self.grid.text().strip(), "notes": self.notes.text().strip()})
        self.accept()
