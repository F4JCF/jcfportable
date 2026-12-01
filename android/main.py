"""JCF Portable pour Android (téléphone et tablette) — interface tactile Kivy.

Le moteur est le même que sur PC (paquet jcfportable : base, programmes, commandes, spots, ADIF,
synchronisation) ; seule l'interface change.
"""
import os
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.lang import Builder
from kivy.metrics import dp, sp
from kivy.properties import BooleanProperty, ListProperty, NumericProperty, StringProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.recycleview import RecycleView
from kivy.uix.screenmanager import NoTransition, Screen, ScreenManager
from kivy.uix.scrollview import ScrollView
from kivy.utils import platform

HERE = Path(__file__).resolve().parent
ON_ANDROID = platform == "android"


def _setup_dirs():
    """Sur Android, le carnet et les réglages vont dans le dossier privé de l'application."""
    if ON_ANDROID:
        from android.storage import app_storage_path  # noqa: PLC0415  (module fourni par python-for-android)
        base = Path(app_storage_path())
    else:
        base = Path(os.environ.get("JCF_ANDROID_TEST_DIR", Path.home() / ".jcfportable-android"))
    os.environ["XDG_DATA_HOME"] = str(base / "data")
    os.environ["XDG_CONFIG_HOME"] = str(base / "config")


_setup_dirs()

from jcfportable import APP_NAME, VERSION, adif, commands, dxcc, spots, sync  # noqa: E402
from jcfportable.bands import (MODES, REGION_LABELS, band_in_region, bands_for_region,  # noqa: E402
                               default_freq_for_band, default_rst, fmt_freq, out_of_region_message,
                               region_for_dxcc, region_for_latlon)
from jcfportable.config import Settings, data_dir  # noqa: E402
from jcfportable.db import Database, iso, now_utc, parse_iso  # noqa: E402
from jcfportable.flags import flag_file  # noqa: E402
from jcfportable.geo import grid_distance, grid_to_latlon  # noqa: E402
from jcfportable.lookup import Lookup  # noqa: E402
from jcfportable.refs import PROGRAM_KEYS, PROGRAMS, SPOT_PROGRAMS, download_program, expand_ref  # noqa: E402

ASSETS = HERE / "jcfportable" / "assets"
ICONS = HERE / "icons"
BLUE, DARK, ORANGE = "#1f7ad6", "#05132a", "#f49a12"

KV = """
#:import dp kivy.metrics.dp
#:import sp kivy.metrics.sp

<Lbl@Label>:
    color: 0.92, 0.96, 1, 1
    font_size: sp(15)
    text_size: self.width, None
    size_hint_y: None
    height: self.texture_size[1] + dp(6)
    halign: 'left'
    markup: True

<Btn@Button>:
    background_normal: ''
    background_down: ''
    background_color: (0.09, 0.38, 0.72, 1) if self.state == 'normal' else (0.96, 0.6, 0.07, 1)
    color: 1, 1, 1, 1
    font_size: sp(16)
    bold: True
    size_hint_y: None
    height: dp(48)

<OrangeBtn@Btn>:
    background_color: (0.96, 0.55, 0.04, 1) if self.state == 'normal' else (0.78, 0.37, 0, 1)
    font_size: sp(19)
    height: dp(56)

<Field@TextInput>:
    multiline: False
    write_tab: False
    font_size: sp(18)
    size_hint_y: None
    height: dp(50)
    padding: dp(10), dp(12)
    background_normal: ''
    background_active: ''
    background_color: 0.02, 0.07, 0.15, 1
    foreground_color: 0.95, 0.97, 1, 1
    hint_text_color: 0.5, 0.6, 0.73, 1
    cursor_color: 0.96, 0.6, 0.07, 1
    canvas.after:
        Color:
            rgba: (0.31, 0.71, 1, 1) if self.focus else (0.18, 0.5, 0.82, 1)
        Line:
            rounded_rectangle: self.x, self.y, self.width, self.height, dp(6)
            width: dp(1.4) if self.focus else dp(1)

<Choice@Spinner>:
    background_normal: ''
    background_color: 0.08, 0.29, 0.53, 1
    color: 1, 1, 1, 1
    font_size: sp(16)
    bold: True
    size_hint_y: None
    height: dp(50)

<Panel@BoxLayout>:
    canvas.before:
        Color:
            rgba: 0.03, 0.1, 0.21, 1
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [dp(8)]
        Color:
            rgba: 0.12, 0.44, 0.76, 1
        Line:
            rounded_rectangle: self.x, self.y, self.width, self.height, dp(8)
            width: dp(1)

<QsoRow>:
    orientation: 'horizontal'
    size_hint_y: None
    height: dp(46)
    padding: dp(8), 0
    spacing: dp(6)
    canvas.before:
        Color:
            rgba: (0.05, 0.13, 0.25, 1) if self.index % 2 else (0.03, 0.09, 0.19, 1)
        Rectangle:
            pos: self.pos
            size: self.size
    Label:
        text: root.time
        size_hint_x: None
        width: dp(46)
        color: 0.75, 0.85, 0.95, 1
        font_size: sp(14)
        strikethrough: root.deleted
    Image:
        source: root.flag
        size_hint_x: None
        width: dp(26) if root.flag else 0
        opacity: 1 if root.flag else 0
    Label:
        text: root.call
        bold: True
        font_size: sp(17)
        text_size: self.size
        halign: 'left'
        valign: 'middle'
        color: (0.55, 0.6, 0.66, 1) if root.deleted else (1, 1, 1, 1)
        strikethrough: root.deleted
    Label:
        text: root.detail
        font_size: sp(13)
        text_size: self.size
        halign: 'right'
        valign: 'middle'
        color: 0.75, 0.85, 0.95, 1
    Label:
        text: root.count
        size_hint_x: None
        width: dp(40)
        bold: True
        color: (1, 0.7, 0.25, 1) if root.count.startswith('×') else (0.75, 0.85, 0.95, 1)

<ListRow>:
    size_hint_y: None
    height: dp(64)
    padding: dp(10), dp(6)
    spacing: dp(10)
    canvas.before:
        Color:
            rgba: (0.1, 0.45, 0.81, 1) if self.selected else ((0.05, 0.13, 0.25, 1) if self.index % 2 else (0.03, 0.09, 0.19, 1))
        Rectangle:
            pos: self.pos
            size: self.size
    Image:
        source: root.icon
        size_hint_x: None
        width: dp(34) if root.icon else 0
    BoxLayout:
        orientation: 'vertical'
        Label:
            text: root.title
            bold: True
            font_size: sp(16)
            markup: True
            text_size: self.size
            halign: 'left'
            valign: 'middle'
            shorten: True
            shorten_from: 'right'
        Label:
            text: root.subtitle
            font_size: sp(13)
            markup: True
            color: 0.8, 0.88, 0.97, 1
            text_size: self.size
            halign: 'left'
            valign: 'middle'
            shorten: True

<NavButton>:
    orientation: 'vertical'
    padding: 0, dp(4)
    canvas.before:
        Color:
            rgba: (0.96, 0.6, 0.07, 1) if self.active else (0.04, 0.14, 0.28, 1)
        Rectangle:
            pos: self.pos
            size: self.size
    Image:
        source: root.icon
        size_hint_y: 0.62
    Label:
        text: root.label
        font_size: sp(12)
        bold: True
        size_hint_y: 0.38
        color: (0.1, 0.05, 0, 1) if root.active else (1, 1, 1, 1)
"""

from kivy.uix.behaviors import ButtonBehavior  # noqa: E402


class NavButton(ButtonBehavior, BoxLayout):
    icon = StringProperty("")
    label = StringProperty("")
    active = BooleanProperty(False)


Builder.load_string(KV)


def ic(name):
    return str(ICONS / f"{name}.png")


def flag_path(country):
    p = flag_file(country)
    return str(p) if p else ""


def run_bg(fn, on_ok=None, on_err=None):
    def work():
        try:
            res = fn()
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            if on_err:
                Clock.schedule_once(lambda dt, err=e: on_err(err))
            return
        if on_ok:
            Clock.schedule_once(lambda dt: on_ok(res))
    threading.Thread(target=work, daemon=True).start()


def toast(text, long=False):
    """Message bref en bas de l'écran (toast Android, sinon une petite fenêtre)."""
    if ON_ANDROID:
        try:
            from jnius import autoclass
            from android.runnable import run_on_ui_thread  # noqa: PLC0415

            @run_on_ui_thread
            def show():
                Toast = autoclass("android.widget.Toast")
                act = autoclass("org.kivy.android.PythonActivity").mActivity
                Toast.makeText(act, autoclass("java.lang.String")(text), 1 if long else 0).show()
            show()
            return
        except Exception:  # noqa: BLE001
            pass
    print("TOAST:", text)


def open_url(url):
    if ON_ANDROID:
        from jnius import autoclass
        Intent = autoclass("android.content.Intent")
        Uri = autoclass("android.net.Uri")
        act = autoclass("org.kivy.android.PythonActivity").mActivity
        act.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
    else:
        import webbrowser
        webbrowser.open(url)


def share_text(subject, text):
    """Partage par le menu Android (mail, messagerie, Nextcloud…)."""
    if not ON_ANDROID:
        print("PARTAGE:", subject, len(text))
        return
    from jnius import autoclass, cast
    Intent = autoclass("android.content.Intent")
    String = autoclass("java.lang.String")
    act = autoclass("org.kivy.android.PythonActivity").mActivity
    it = Intent(Intent.ACTION_SEND)
    it.setType("text/plain")
    it.putExtra(Intent.EXTRA_SUBJECT, cast("java.lang.CharSequence", String(subject)))
    it.putExtra(Intent.EXTRA_TEXT, cast("java.lang.CharSequence", String(text)))
    act.startActivity(Intent.createChooser(it, cast("java.lang.CharSequence", String("Envoyer le log"))))


def save_to_downloads(path):
    """Copie un fichier dans Téléchargements/JCFPortable (Android 10 et plus). Retourne le lieu, ou ''."""
    if not ON_ANDROID:
        return str(path)
    try:
        from jnius import autoclass
        Build = autoclass("android.os.Build$VERSION")
        act = autoclass("org.kivy.android.PythonActivity").mActivity
        if Build.SDK_INT >= 29:
            ContentValues = autoclass("android.content.ContentValues")
            MediaStore = autoclass("android.provider.MediaStore$Downloads")
            Columns = autoclass("android.provider.MediaStore$MediaColumns")
            cv = ContentValues()
            cv.put(Columns.DISPLAY_NAME, Path(path).name)
            cv.put(Columns.MIME_TYPE, "text/plain")
            cv.put(Columns.RELATIVE_PATH, "Download/JCFPortable")
            resolver = act.getContentResolver()
            uri = resolver.insert(MediaStore.EXTERNAL_CONTENT_URI, cv)
            out = resolver.openOutputStream(uri)
            out.write(Path(path).read_bytes())
            out.close()
            return "Téléchargements/JCFPortable"
        Env = autoclass("android.os.Environment")
        d = Path(Env.getExternalStoragePublicDirectory(Env.DIRECTORY_DOWNLOADS).getAbsolutePath()) / "JCFPortable"
        d.mkdir(parents=True, exist_ok=True)
        (d / Path(path).name).write_bytes(Path(path).read_bytes())
        return str(d)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return ""


# ---------------------------------------------------------------------------- widgets de liste
def _is_tap(touch):
    """Vrai pour un simple appui (pas un glissement pour faire défiler la liste)."""
    if getattr(touch, "is_mouse_scrolling", False):
        return False
    ox, oy = touch.opos
    return abs(touch.x - ox) < dp(12) and abs(touch.y - oy) < dp(12) and touch.time_end - touch.time_start < 0.8


class QsoRow(BoxLayout):
    index = NumericProperty(0)
    time = StringProperty("")
    call = StringProperty("")
    detail = StringProperty("")
    count = StringProperty("")
    flag = StringProperty("")
    deleted = BooleanProperty(False)
    qso_id = NumericProperty(0)

    def on_touch_up(self, touch):
        if self.collide_point(*touch.pos) and _is_tap(touch):
            App.get_running_app().edit_qso(self.qso_id)
            return True
        return super().on_touch_up(touch)


class ListRow(BoxLayout):
    index = NumericProperty(0)
    title = StringProperty("")
    subtitle = StringProperty("")
    icon = StringProperty("")
    selected = BooleanProperty(False)
    key = StringProperty("")

    def on_touch_up(self, touch):
        if self.collide_point(*touch.pos) and _is_tap(touch):
            cb = getattr(self.parent.parent, "on_pick", None) if self.parent else None
            if cb:
                cb(self.key)
            return True
        return super().on_touch_up(touch)


def make_rv(viewclass, on_pick=None):
    from kivy.uix.recycleboxlayout import RecycleBoxLayout
    rv = RecycleView(do_scroll_x=False)
    box = RecycleBoxLayout(default_size=(None, dp(46)), default_size_hint=(1, None), size_hint_y=None,
                           orientation="vertical")
    box.bind(minimum_height=box.setter("height"))
    rv.add_widget(box)
    rv.viewclass = viewclass
    box.viewclass = viewclass
    rv.on_pick = on_pick
    return rv


def section(text):
    w = lbl(f"[b]{text}[/b]", 16, (1, 0.82, 0.48, 1))
    w.padding = (0, dp(8), 0, 0)
    return w


def lbl(text, size=15, color=(0.92, 0.96, 1, 1)):
    w = Label(text=text, markup=True, font_size=sp(size), color=color, size_hint_y=None, halign="left",
              valign="top")
    w.bind(width=lambda *a: setattr(w, "text_size", (w.width, None)),
           texture_size=lambda *a: setattr(w, "height", w.texture_size[1] + dp(6)))
    return w


def field(hint="", text="", password=False, numeric=False):
    from kivy.factory import Factory
    f = Factory.Field(hint_text=hint, text=text, password=password)
    if numeric:
        f.input_filter = "float"
        f.input_type = "number"
    return f


def btn(text, cb, orange=False, height=None):
    from kivy.factory import Factory
    b = (Factory.OrangeBtn if orange else Factory.Btn)(text=text)
    if height:
        b.height = height
    b.bind(on_release=lambda *_: cb())
    return b


def choice(values, text):
    from kivy.factory import Factory
    return Factory.Choice(values=values, text=text)


def scroll_form():
    sv = ScrollView(do_scroll_x=False)
    g = GridLayout(cols=1, spacing=dp(8), padding=dp(12), size_hint_y=None)
    g.bind(minimum_height=g.setter("height"))
    sv.add_widget(g)
    return sv, g


def ask(title, text, buttons):
    """Petite fenêtre de choix : buttons = [(libellé, fonction ou None)]."""
    box = BoxLayout(orientation="vertical", spacing=dp(10), padding=dp(12))
    box.add_widget(lbl(text, 15))
    row = BoxLayout(size_hint_y=None, height=dp(50), spacing=dp(8))
    pop = Popup(title=title, content=box, size_hint=(0.92, None), height=dp(300), auto_dismiss=True,
                title_color=(1, 0.82, 0.48, 1), separator_color=(0.96, 0.6, 0.07, 1),
                background_color=(0.02, 0.07, 0.16, 1))
    for label, cb in buttons:
        row.add_widget(btn(label, (lambda c=cb: (pop.dismiss(), c and c()))))
    box.add_widget(row)
    pop.open()
    return pop


# ---------------------------------------------------------------------------- application
class JCFPortableApp(App):
    title = APP_NAME
    op_title = StringProperty("Aucune opération")
    op_sub = StringProperty("")
    vfo_text = StringProperty("Choisir la bande ▾")
    clock_text = StringProperty("")
    info_text = StringProperty("")
    info_flag = StringProperty("")
    owner = StringProperty("")
    tab = StringProperty("log")
    p2p_programs = ListProperty(PROGRAM_KEYS)

    # ------------------------------------------------------------------ démarrage
    def build(self):
        self.icon = str(HERE / "icon.png")
        Window.clearcolor = (0.02, 0.07, 0.16, 1)
        Window.softinput_mode = "below_target"
        Window.bind(on_keyboard=self._on_key)
        self.s = Settings()
        self.db = Database(data_dir() / "jcfportable.db")
        self.lookup = Lookup(self.s)
        self.op = None
        self.qsos = []
        self.vfo = {}
        self.frozen = None
        self.spots_list = []
        self.lookup_data = {}
        self._syncing = False
        root = BoxLayout(orientation="vertical")
        root.add_widget(self._build_header())
        self.sm = ScreenManager(transition=NoTransition())
        for name, builder in (("log", self._build_log), ("ops", self._build_ops), ("spots", self._build_spots),
                              ("stats", self._build_stats), ("settings", self._build_settings)):
            sc = Screen(name=name)
            sc.add_widget(builder())
            self.sm.add_widget(sc)
        root.add_widget(self.sm)
        root.add_widget(self._build_nav())
        Clock.schedule_interval(self._tick, 1)
        Clock.schedule_once(lambda dt: self._start(), 0.3)
        return root

    def _start(self):
        self.owner = (self.s.get("station_call") or "").split("/")[0]
        ops = self.db.list_operations()
        if ops:
            self.select_op(ops[0]["id"])
        else:
            self.refresh()
        if not self.s.get("station_call"):
            self.go("settings")
            toast("Bienvenue ! Indiquez d'abord votre indicatif et votre locator.", True)
        if self.s.get("update_check", True):
            Clock.schedule_once(lambda dt: self.check_update(False), 5)
        Clock.schedule_once(lambda dt: self.sync_now(False), 4)
        Clock.schedule_interval(lambda dt: self.sync_now(False), 600)

    def on_pause(self):
        if self.op:
            self.db.update_operation(self.op["id"], vfo=self.vfo)
        return True

    def on_resume(self):
        self.sync_now(False)

    def _on_key(self, window, key, *args):
        if key == 27:   # bouton « retour » d'Android
            if self.sm.current != "log":
                self.go("log")
                return True
            return False
        return False

    # ------------------------------------------------------------------ en-tête et navigation
    def _build_header(self):
        from kivy.factory import Factory
        h = Factory.Panel(orientation="vertical", size_hint_y=None, height=dp(84), padding=(dp(10), dp(6)),
                          spacing=dp(2))
        top = BoxLayout(spacing=dp(8))
        t = Label(text=self.op_title, bold=True, font_size=sp(18), halign="left", valign="middle", shorten=True,
                  shorten_from="right")
        t.bind(size=lambda *a: setattr(t, "text_size", t.size))
        self.bind(op_title=lambda *a: setattr(t, "text", self.op_title))
        top.add_widget(t)
        sb = Button(background_normal=ic("sync"), background_down=ic("sync"), size_hint=(None, None),
                    size=(dp(34), dp(34)), pos_hint={"center_y": 0.5})
        sb.bind(on_release=lambda *_: self.sync_now(True))
        top.add_widget(sb)
        h.add_widget(top)
        bot = BoxLayout(spacing=dp(8))
        sub = Label(text="", markup=True, font_size=sp(13), halign="left", valign="middle", color=(0.8, 0.88, 0.97, 1),
                    shorten=True, shorten_from="right")
        sub.bind(size=lambda *a: setattr(sub, "text_size", sub.size))
        self.bind(op_sub=lambda *a: setattr(sub, "text", self.op_sub))
        bot.add_widget(sub)
        vb = Button(text=self.vfo_text, markup=True, bold=True, font_size=sp(15), background_normal="",
                    background_color=(0.06, 0.24, 0.45, 1), size_hint_x=None, width=dp(190))
        self.bind(vfo_text=lambda *a: setattr(vb, "text", self.vfo_text))
        vb.bind(on_release=lambda *_: self.vfo_popup())
        bot.add_widget(vb)
        ck = Label(text="", bold=True, font_size=sp(15), size_hint_x=None, width=dp(92), markup=True)
        self.bind(clock_text=lambda *a: setattr(ck, "text", self.clock_text))
        bot.add_widget(ck)
        h.add_widget(bot)
        return h

    def _build_nav(self):
        nav = BoxLayout(size_hint_y=None, height=dp(62))
        self.nav = {}
        for name, icon, label in (("log", "pulse_light", "QSO"), ("ops", "calendar", "Opérations"),
                                  ("spots", "pin", "Spots"), ("stats", "pie", "Bilan"), ("settings", "gear",
                                                                                         "Réglages")):
            b = NavButton(icon=ic(icon), label=label, active=(name == "log"))
            b.bind(on_release=lambda w, n=name: self.go(n))
            self.nav[name] = b
            nav.add_widget(b)
        return nav

    def go(self, name):
        self.sm.current = name
        for n, b in self.nav.items():
            b.active = n == name
        if name == "spots" and not self.spots_list:
            self.refresh_spots()
        if name == "stats":
            self.fill_stats()
        if name == "ops":
            self.fill_ops()

    def _tick(self, dt):
        t = self.frozen or now_utc()
        self.clock_text = (f"[color=#ff6b5a]⏸{t.strftime('%H:%M')}[/color]" if self.frozen
                           else t.strftime("%H:%M:%S"))

    # ------------------------------------------------------------------ écran QSO
    def _build_log(self):
        from kivy.factory import Factory
        root = BoxLayout(orientation="vertical", padding=dp(6), spacing=dp(6))
        self.rv_log = make_rv("QsoRow")
        root.add_widget(self.rv_log)
        info = Factory.Panel(size_hint_y=None, height=dp(48), padding=(dp(8), dp(4)), spacing=dp(8))
        fl = Factory.Image(size_hint_x=None, width=dp(30), source="", opacity=0)
        self.bind(info_flag=lambda *a: (setattr(fl, "source", self.info_flag),
                                        setattr(fl, "opacity", 1 if self.info_flag else 0)))
        it = Label(text="", markup=True, font_size=sp(14), halign="left", valign="middle")
        it.bind(size=lambda *a: setattr(it, "text_size", it.size))
        self.bind(info_text=lambda *a: setattr(it, "text", self.info_text))
        info.add_widget(fl)
        info.add_widget(it)
        root.add_widget(info)
        # zone de saisie : une ligne sur tablette, deux sur téléphone
        self.entry = GridLayout(cols=1, size_hint_y=None, spacing=dp(6))
        self.entry.bind(minimum_height=self.entry.setter("height"))
        self.e_call = field("Indicatif ou 20m, 14.285, CW…")
        self.e_call.font_size = sp(22)
        self.e_call.height = dp(58)
        self.e_call.bind(on_text_validate=lambda *_: self.submit(), text=self._call_changed)
        self.e_call.input_type = "text"
        self.e_call.keyboard_suggestions = False
        self.e_sent = field("Env.")
        self.e_rcvd = field("Reçu")
        for e in (self.e_sent, self.e_rcvd):
            e.input_type = "number"
            e.bind(on_text_validate=lambda *_: self.submit())
        self.e_prog = choice(PROGRAM_KEYS, "POTA")
        self.e_p2p = field("Réf. P2P")
        self.e_p2p.bind(on_text_validate=lambda *_: self.submit())
        self.e_notes = field("Notes")
        self.e_notes.bind(on_text_validate=lambda *_: self.submit())
        self.b_save = btn("Enregistrer", self.submit, orange=True)
        root.add_widget(self.entry)
        Window.bind(size=lambda *a: self._layout_entry())
        self._layout_entry()
        return root

    def _layout_entry(self):
        self.entry.clear_widgets()
        wide = Window.width > dp(760)
        for w in (self.e_call, self.e_sent, self.e_rcvd, self.e_prog, self.e_p2p, self.e_notes, self.b_save):
            if w.parent:
                w.parent.remove_widget(w)
        if wide:
            row = BoxLayout(size_hint_y=None, height=dp(58), spacing=dp(6))
            for w, x in ((self.e_call, 0.24), (self.e_sent, 0.08), (self.e_rcvd, 0.08), (self.e_prog, 0.11),
                         (self.e_p2p, 0.14), (self.e_notes, 0.17), (self.b_save, 0.18)):
                w.size_hint_x = x
                w.height = dp(58)
                row.add_widget(w)
            self.entry.add_widget(row)
        else:
            self.e_call.size_hint_x = 1
            self.entry.add_widget(self.e_call)
            r2 = BoxLayout(size_hint_y=None, height=dp(50), spacing=dp(6))
            for w, x in ((self.e_sent, 0.2), (self.e_rcvd, 0.2), (self.e_prog, 0.25), (self.e_p2p, 0.35)):
                w.size_hint_x = x
                w.height = dp(50)
                r2.add_widget(w)
            self.entry.add_widget(r2)
            r3 = BoxLayout(size_hint_y=None, height=dp(56), spacing=dp(6))
            self.e_notes.size_hint_x = 0.55
            self.e_notes.height = dp(56)
            self.b_save.size_hint_x = 0.45
            r3.add_widget(self.e_notes)
            r3.add_widget(self.b_save)
            self.entry.add_widget(r3)

    # ------------------------------------------------------------------ opérations
    def select_op(self, op_id):
        if self.op and self.op["id"] != op_id:
            self.db.update_operation(self.op["id"], vfo=self.vfo)
        self.op = self.db.get_operation(op_id)
        if not self.op:
            return
        self.vfo = dict(self.op.get("vfo") or {})
        self.vfo.setdefault("power", self.op.get("power") or self.s["power"])
        self.vfo.setdefault("mode", "SSB")
        self.vfo.setdefault("operator", self.op.get("operator_call") or self.op.get("station_call"))
        acts = [r["program"] for r in self.op["refs"]]
        if acts:
            self.e_prog.text = acts[0]
        self.refresh()

    def region(self):
        r = self.s.get("iaru_region", "auto")
        if str(r) in ("1", "2", "3"):
            return int(r)
        call = (self.op or {}).get("station_call") or self.s.get("station_call")
        reg = region_for_dxcc(dxcc.get().lookup(call)) if call else None
        if reg:
            return reg
        ll = grid_to_latlon((self.op or {}).get("grid") or self.s.get("grid"))
        return region_for_latlon(*ll) if ll else 1

    def refresh(self):
        if not self.op:
            self.op_title = "Aucune opération — onglet Opérations"
            self.op_sub = ""
            self.rv_log.data = []
            self._vfo_text()
            return
        self.qsos = self.db.list_qsos(self.op["id"])
        live = [q for q in self.qsos if not q["deleted"]]
        self.op_title = self.op["title"]
        parts = [f"{len(live)} QSO"]
        n = len({q["call"] for q in live})
        for r in self.op["refs"]:
            thr = PROGRAMS.get(r["program"], {}).get("threshold")
            col = "5ee05a" if thr and n >= thr else "ffb340"
            parts.append(f"[color={col}][b]{r['program']} {r['ref']}[/b]{f' {n}/{thr}' if thr else ''}[/color]")
        self.op_sub = " · ".join(parts)
        hist = self.db.call_history({q["call"] for q in self.qsos})
        rows = []
        for i, q in enumerate(reversed(self.qsos)):
            c = len(hist.get(q["call"], []))
            country = q["country"] or dxcc.country(q["call"])
            rows.append({"index": i, "time": parse_iso(q["start"]).strftime("%H:%M"), "call": q["call"],
                         "detail": f"{q['band'] or ''} {q['mode'] or ''} {q['rst_sent'] or ''}/{q['rst_rcvd'] or ''}"
                                   + (f" · {q['their_refs'][0]['ref']}" if q["their_refs"] else ""),
                         "count": f"× {c}" if c > 1 else "", "flag": flag_path(country),
                         "deleted": bool(q["deleted"]), "qso_id": q["id"]})
        self.rv_log.data = rows
        self._vfo_text()

    def _vfo_text(self):
        f = self.vfo.get("freq")
        band = self.vfo.get("band")
        head = f"{fmt_freq(f)}" if f else (band or "[color=#ffb340]Bande ▾[/color]")
        self.vfo_text = f"{head} · {self.vfo.get('mode', 'SSB')} {self.vfo.get('power', '')}W"
        mode = self.vfo.get("mode", "SSB")
        self.e_sent.hint_text = default_rst(mode)
        self.e_rcvd.hint_text = default_rst(mode)

    def save_vfo(self):
        self._vfo_text()
        if self.op:
            self.db.update_operation(self.op["id"], vfo=self.vfo)

    # ------------------------------------------------------------------ saisie
    def flash(self, text, error=False):
        self.info_flag = ""
        self.info_text = f"[color={'ff6b5a' if error else '5ee05a'}]{text}[/color]"

    def _call_changed(self, inst, value):
        up = value.upper()
        if up != value:
            inst.text = up
            return
        t = up.strip()
        Clock.unschedule(self._lookup_now)
        if t and "," not in t and not commands.parse(t, self.vfo.get("freq"), self.region()):
            Clock.schedule_once(self._lookup_now, 0.6)

    def _lookup_now(self, *_):
        calls = commands.split_calls(self.e_call.text)
        if len(calls) != 1:
            return
        call = calls[0]
        self.lookup_data = {"call": call}
        cached = self.db.cached_call(call)
        if cached:
            self.lookup_data.update(cached)
        self._show_info(call)
        if not cached and self.lookup.service != "aucun":
            def job():
                d, _src = self.lookup.lookup_web(call)
                if d:
                    self.db.cache_call(call, d)
                return d

            def ok(d):
                if d and self.lookup_data.get("call") == call:
                    self.lookup_data.update(d)
                    self._show_info(call)
            run_bg(job, ok)

    def _show_info(self, call):
        d = self.lookup_data
        country = d.get("country") or dxcc.country(call)
        parts = [f"[b][size={int(sp(17))}]{call}[/size][/b]"]
        ident = " - ".join(x for x in (d.get("name"), d.get("qth"), country) if x)
        if ident:
            parts.append(ident)
        if d.get("grid") and self.op and self.op.get("grid"):
            g = grid_distance(self.op["grid"], d["grid"])
            if g:
                parts.append(f"{g[0]:.0f} km")
        n_all = len(self.db.call_history([call]).get(call, []))
        if n_all:
            parts.append(f"[color=ffb340]déjà {n_all} contact(s)[/color]")
        dup = [q for q in self.qsos if not q["deleted"] and q["call"] == call and
               q["band"] == self.vfo.get("band") and q["mode"] == self.vfo.get("mode")]
        if dup:
            parts.append("[color=ff6b5a][b]DOUBLON[/b][/color]")
        self.info_flag = flag_path(country)
        self.info_text = "  ·  ".join(parts)

    def clear_entry(self):
        for e in (self.e_call, self.e_sent, self.e_rcvd, self.e_p2p, self.e_notes):
            e.text = ""
        self.lookup_data = {}
        Clock.schedule_once(lambda dt: setattr(self.e_call, "focus", True), 0.1)

    def tune(self, khz=None, mode=None):
        if khz:
            from jcfportable.bands import band_for_freq
            self.vfo["freq"] = khz
            self.vfo["band"] = band_for_freq(khz)
        if mode:
            self.vfo["mode"] = mode
        self.save_vfo()

    def apply_command(self, cmd):
        k = cmd.kind
        if k == "error":
            self.flash(cmd.message, True)
            return
        if k == "band":
            self.vfo["band"] = cmd.value
            self.vfo["freq"] = default_freq_for_band(cmd.value)
            self.save_vfo()
        elif k == "mode":
            self.tune(None, cmd.value)
        elif k == "freq":
            self.tune(cmd.value, None)
        elif k == "power":
            self.vfo["power"] = cmd.value
            self.save_vfo()
        elif k == "operator":
            self.vfo["operator"] = cmd.value
            self.save_vfo()
        elif k == "time":
            hh, mm, ss = cmd.value
            self.frozen = (self.frozen or now_utc()).replace(hour=hh, minute=mm, second=ss)
        elif k == "date":
            y, mo, d = cmd.value
            base = self.frozen or now_utc()
            try:
                self.frozen = base.replace(year=y or base.year, month=mo, day=d)
            except ValueError:
                self.flash("Date invalide", True)
                return
        elif k == "offset":
            self.frozen = (self.frozen or now_utc()) + cmd.value
        elif k == "now":
            self.frozen = None
        elif k == "spot":
            self.self_spot(cmd.value)
        self.flash("✓ " + cmd.message)

    def submit(self):
        text = self.e_call.text.strip()
        if not text:
            return
        reg = self.region()
        cmd = commands.parse(text, self.vfo.get("freq"), reg)
        if cmd:
            self.apply_command(cmd)
            self.e_call.text = ""
            return
        if not self.op:
            self.flash("Créez d'abord une opération (onglet Opérations)", True)
            return
        if not self.vfo.get("band"):
            self.flash("Choisissez d'abord la bande : touchez « Bande ▾ » en haut, ou tapez 20m", True)
            return
        if self.vfo.get("freq") and not band_in_region(self.vfo["freq"], reg):
            self.flash("QSO refusé : " + out_of_region_message(self.vfo["freq"], reg), True)
            return
        mode = self.vfo.get("mode", "SSB")
        their = []
        if self.e_p2p.text.strip():
            prog = self.e_prog.text
            ref, _ = expand_ref(self.db, prog, self.e_p2p.text, self.s["default_prefix"].get(prog, ""))
            their = [{"program": prog, "ref": ref}]
        calls = commands.split_calls(text)
        for call in calls:
            info = self.lookup_data if (len(calls) == 1 and self.lookup_data.get("call") == call) else \
                (self.db.cached_call(call) or {})
            t = self.frozen or now_utc()
            self.db.add_qso(self.op["id"], call=call, start=iso(t), freq=self.vfo.get("freq"),
                            band=self.vfo.get("band"), mode=mode,
                            rst_sent=self.e_sent.text.strip() or default_rst(mode),
                            rst_rcvd=self.e_rcvd.text.strip() or default_rst(mode), their_refs=their,
                            name=info.get("name", ""), qth=info.get("qth", ""),
                            country=info.get("country", "") or dxcc.country(call), their_grid=info.get("grid", ""),
                            notes=self.e_notes.text.strip(), operator_call=self.vfo.get("operator", ""),
                            power=self.vfo.get("power", ""))
            if self.frozen:
                from datetime import timedelta
                self.frozen += timedelta(minutes=1)
        self.clear_entry()
        self.flash(f"✓ {', '.join(calls)} enregistré{'s' if len(calls) > 1 else ''}")
        self.refresh()

    def edit_qso(self, qso_id):
        q = self.db.get_qso(qso_id)
        if not q:
            return
        sv, g = scroll_form()
        g.add_widget(lbl(f"[b]{q['call']}[/b] — {parse_iso(q['start']).strftime('%d/%m/%Y %H:%M')} UTC, "
                         f"{q['band'] or ''} {q['mode'] or ''}"))
        fields = {}
        for key, hint in (("call", "Indicatif"), ("rst_sent", "Report envoyé"), ("rst_rcvd", "Report reçu"),
                          ("name", "Nom"), ("qth", "QTH"), ("their_grid", "Locator"), ("notes", "Notes")):
            g.add_widget(lbl(hint, 13, (0.7, 0.8, 0.92, 1)))
            fields[key] = field(hint, str(q.get(key) or ""))
            g.add_widget(fields[key])
        pop = Popup(title="Modifier le QSO", content=BoxLayout(orientation="vertical"), size_hint=(0.95, 0.9),
                    title_color=(1, 0.82, 0.48, 1), background_color=(0.02, 0.07, 0.16, 1))
        pop.content.add_widget(sv)
        row = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(6), padding=dp(4))

        def save():
            self.db.update_qso(qso_id, **{k: (f.text.strip().upper() if k == "call" else f.text.strip())
                                          for k, f in fields.items()})
            pop.dismiss()
            self.refresh()

        def toggle_del():
            self.db.update_qso(qso_id, deleted=0 if q["deleted"] else 1)
            pop.dismiss()
            self.refresh()

        def web():
            def ok(res):
                d, src = res
                if d:
                    for k, v in (("name", "name"), ("qth", "qth"), ("their_grid", "grid")):
                        if d.get(v):
                            fields[k].text = d[v]
                    toast(f"Trouvé sur {src}")
                else:
                    toast(f"Introuvable ({src})")
            run_bg(lambda: self.lookup.lookup_web(q["call"]), ok, lambda e: toast(str(e)))

        row.add_widget(btn("Enregistrer", save, orange=True, height=dp(48)))
        row.add_widget(btn("Web", web, height=dp(48)))
        row.add_widget(btn("Restaurer" if q["deleted"] else "Supprimer", toggle_del, height=dp(48)))
        row.add_widget(btn("Fermer", pop.dismiss, height=dp(48)))
        pop.content.add_widget(row)
        pop.open()

    # ------------------------------------------------------------------ bande / fréquence / mode
    def vfo_popup(self):
        reg = self.region()
        box = BoxLayout(orientation="vertical", spacing=dp(8), padding=dp(8))
        box.add_widget(lbl(f"[b]{REGION_LABELS[reg]}[/b] — touchez une bande :", 14))
        grid = GridLayout(cols=5, spacing=dp(5), size_hint_y=None)
        grid.bind(minimum_height=grid.setter("height"))
        freq = field("Fréquence (MHz)", f"{self.vfo['freq'] / 1000:.3f}" if self.vfo.get("freq") else "",
                     numeric=True)
        msg = lbl("", 13)

        def pick_band(b):
            freq.text = f"{default_freq_for_band(b) / 1000:.3f}"

        for b in bands_for_region(reg):
            bt = btn(b, lambda bb=b: pick_band(bb), height=dp(46))
            if b == self.vfo.get("band"):
                bt.background_color = (0.96, 0.55, 0.04, 1)
            grid.add_widget(bt)
        box.add_widget(grid)
        box.add_widget(freq)
        mode = choice(MODES, self.vfo.get("mode", "SSB"))
        power = field("Puissance (W)", str(self.vfo.get("power", "")), numeric=True)
        r = BoxLayout(size_hint_y=None, height=dp(50), spacing=dp(6))
        r.add_widget(mode)
        r.add_widget(power)
        box.add_widget(r)
        box.add_widget(msg)
        pop = Popup(title="Bande, fréquence et mode", content=box, size_hint=(0.95, None), height=dp(560),
                    title_color=(1, 0.82, 0.48, 1), background_color=(0.02, 0.07, 0.16, 1))

        def ok():
            try:
                khz = round(float(freq.text.replace(",", ".")) * 1000, 3) if freq.text.strip() else None
            except ValueError:
                msg.text = "[color=ff6b5a]Fréquence illisible[/color]"
                return
            if khz and not band_in_region(khz, reg):
                msg.text = f"[color=ff6b5a]{out_of_region_message(khz, reg)}[/color]"
                return
            self.tune(khz, mode.text)
            if power.text.strip():
                self.vfo["power"] = power.text.strip()
                self.save_vfo()
            pop.dismiss()

        row = BoxLayout(size_hint_y=None, height=dp(54), spacing=dp(6))
        row.add_widget(btn("OK", ok, orange=True, height=dp(52)))
        row.add_widget(btn("Annuler", pop.dismiss, height=dp(52)))
        box.add_widget(row)
        pop.open()

    # ------------------------------------------------------------------ écran Opérations
    def _build_ops(self):
        root = BoxLayout(orientation="vertical", padding=dp(6), spacing=dp(6))
        row = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(6))
        row.add_widget(btn("+ Nouvelle opération", lambda: self.op_form(None), orange=True, height=dp(50)))
        row.add_widget(btn("Modifier l'opération", lambda: self.op_form(self.op), height=dp(50)))
        root.add_widget(row)
        self.rv_ops = make_rv("ListRow", on_pick=lambda k: (self.select_op(int(k)), self.go("log")))
        self.rv_ops.children[0].default_size = (None, dp(64))
        root.add_widget(self.rv_ops)
        return root

    def fill_ops(self):
        rows = []
        for i, o in enumerate(self.db.list_operations()):
            refs = " ".join(r["ref"] for r in o["refs"]) or "chasse / trafic libre"
            when = parse_iso(o["first_qso"] or o["created"]).strftime("%d/%m/%Y")
            rows.append({"index": i, "title": o["title"], "subtitle": f"{when} · {o['qso_count']} QSO · {refs}",
                         "icon": ic("calendar"), "selected": bool(self.op and o["id"] == self.op["id"]),
                         "key": str(o["id"])})
        self.rv_ops.data = rows

    def op_form(self, op):
        sv, g = scroll_form()
        s = self.s
        op = op or {}
        refs = list(op.get("refs", []))
        f = {}
        for key, hint, default in (("title", "Titre (facultatif)", ""), ("station_call", "Indicatif station",
                                                                         s["station_call"]),
                                   ("operator_call", "Opérateur", s["operator_call"] or s["station_call"]),
                                   ("grid", "Locator", s["grid"]), ("power", "Puissance (W)", s["power"])):
            g.add_widget(lbl(hint, 13, (0.7, 0.8, 0.92, 1)))
            f[key] = field(hint, str(op.get(key) or default or ""))
            g.add_widget(f[key])
        g.add_widget(section("Références activées"))
        ref_box = GridLayout(cols=1, size_hint_y=None, spacing=dp(4))
        ref_box.bind(minimum_height=ref_box.setter("height"))
        g.add_widget(ref_box)

        def show_refs():
            ref_box.clear_widgets()
            for r in refs:
                line = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(6))
                hit = self.db.find_ref(r["program"], r["ref"])
                line.add_widget(lbl(f"[b]{r['program']} {r['ref']}[/b] {hit['name'] if hit else ''}", 14))
                line.add_widget(btn("Retirer", lambda rr=r: (refs.remove(rr), show_refs()), height=dp(42)))
                line.children[0].size_hint_x = 0.3
                ref_box.add_widget(line)
            if not refs:
                ref_box.add_widget(lbl("Aucune (chasse ou trafic libre)", 13, (0.7, 0.8, 0.92, 1)))
        show_refs()
        prog = choice(PROGRAM_KEYS, refs[-1]["program"] if refs else "POTA")
        q = field("Numéro, référence ou nom (ex. 2518)")
        res = GridLayout(cols=1, size_hint_y=None, spacing=dp(3))
        res.bind(minimum_height=res.setter("height"))

        def search(*_):
            res.clear_widgets()
            p = prog.text
            t = q.text.strip()
            rows = []
            if t:
                rows = self.db.search_refs(p, t, limit=12)
                ref, hit = expand_ref(self.db, p, t, s["default_prefix"].get(p, ""))
                if hit and all(r["ref"] != hit["ref"] for r in rows):
                    rows.insert(0, hit)
                if not rows:
                    rows = [{"ref": ref, "name": "(saisie manuelle)"}]
            else:
                ll = grid_to_latlon(f["grid"].text)
                if ll:
                    rows = self.db.refs_near(p, ll[0], ll[1], limit=12)
            for r in rows:
                res.add_widget(btn(f"{r['ref']}  {r.get('name') or ''}"[:60],
                                   lambda rr=r: (refs.append({"program": prog.text, "ref": rr["ref"]}),
                                                 show_refs(), res.clear_widgets(), setattr(q, "text", ""),
                                                 (not f["title"].text and setattr(
                                                     f["title"], "text",
                                                     f"{prog.text} {rr['ref']} {rr.get('name') or ''}".strip()
                                                     .replace("(saisie manuelle)", "").strip()))),
                                   height=dp(44)))
            if not rows and not t:
                res.add_widget(lbl("Tapez un numéro ou un nom. (Listes à télécharger dans Réglages → Données.)", 13))
        r1 = BoxLayout(size_hint_y=None, height=dp(50), spacing=dp(6))
        prog.size_hint_x = 0.35
        r1.add_widget(prog)
        r1.add_widget(q)
        g.add_widget(r1)
        g.add_widget(btn("Chercher (vide = autour de moi)", search, height=dp(46)))
        g.add_widget(res)
        q.bind(on_text_validate=search)
        pop = Popup(title="Nouvelle opération" if not op else "Opération", content=BoxLayout(orientation="vertical"),
                    size_hint=(0.97, 0.94), title_color=(1, 0.82, 0.48, 1), background_color=(0.02, 0.07, 0.16, 1))
        pop.content.add_widget(sv)

        def save():
            if not f["station_call"].text.strip():
                toast("Indiquez l'indicatif de la station")
                return
            vals = {k: w.text.strip() for k, w in f.items()}
            vals["title"] = vals["title"] or datetime.now().strftime("Opération du %d/%m/%Y")
            vals["refs"] = refs
            if op.get("id"):
                self.db.update_operation(op["id"], **vals)
                self.select_op(op["id"])
            else:
                vals["notes"] = ""
                self.select_op(self.db.create_operation(**vals))
            pop.dismiss()
            self.go("log")

        row = BoxLayout(size_hint_y=None, height=dp(56), spacing=dp(6), padding=dp(4))
        row.add_widget(btn("Enregistrer", save, orange=True, height=dp(50)))
        if op.get("id"):
            row.add_widget(btn("Supprimer", lambda: ask(
                "Supprimer", f"Supprimer l'opération « {op['title']} » ?",
                [("Oui", lambda: (self.db.delete_operation(op["id"]), pop.dismiss(), setattr(self, "op", None),
                                  self.fill_ops(), self.refresh())), ("Non", None)]), height=dp(50)))
        row.add_widget(btn("Annuler", pop.dismiss, height=dp(50)))
        pop.content.add_widget(row)
        pop.open()

    # ------------------------------------------------------------------ spots
    def _build_spots(self):
        root = BoxLayout(orientation="vertical", padding=dp(6), spacing=dp(6))
        r = BoxLayout(size_hint_y=None, height=dp(50), spacing=dp(6))
        self.sp_prog = choice(["Tous"] + SPOT_PROGRAMS, "Tous")
        self.sp_band = choice(["Toutes bandes"] + bands_for_region(1), "Toutes bandes")
        for w in (self.sp_prog, self.sp_band):
            w.bind(text=lambda *a: self.fill_spots())
            r.add_widget(w)
        r.add_widget(btn("Actualiser", self.refresh_spots, height=dp(50)))
        root.add_widget(r)
        self.sp_status = lbl("", 13, (0.75, 0.85, 0.95, 1))
        root.add_widget(self.sp_status)
        self.rv_spots = make_rv("ListRow", on_pick=self.use_spot)
        self.rv_spots.children[0].default_size = (None, dp(64))
        root.add_widget(self.rv_spots)
        r2 = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(6))
        r2.add_widget(btn("Self-spot QRV", lambda: self.self_spot("QRV"), orange=True, height=dp(50)))
        r2.add_widget(btn("QSY", lambda: self.self_spot("QSY"), height=dp(50)))
        r2.add_widget(btn("QRT", lambda: self.self_spot("QRT"), height=dp(50)))
        root.add_widget(r2)
        return root

    def _keys(self):
        return {"gma_read": self.s.get("gma_read_key", ""), "gms_submit": self.s.get("gma_submit_key", ""),
                "parc": self.s.get("parc_api_key", "")}

    def refresh_spots(self):
        progs = [p for p in self.s["spots_programs"] if p in SPOT_PROGRAMS]
        self.sp_status.text = "Chargement…"

        def ok(res):
            self.spots_list, errors = res
            self.sp_status.text = (f"{len(self.spots_list)} spots à {now_utc().strftime('%H:%M')} UTC"
                                   + (f" — [color=ffb340]{'; '.join(errors)[:160]}[/color]" if errors else ""))
            self.fill_spots()
        run_bg(lambda: spots.fetch_all(progs, int(self.s["spots_max_age_min"]), self._keys()), ok,
               lambda e: setattr(self.sp_status, "text", f"Spots indisponibles : {e}"))

    def fill_spots(self):
        p = self.sp_prog.text
        b = self.sp_band.text
        reg = self.region()
        worked = {q["call"] for q in self.qsos if not q["deleted"]}
        rows = []
        for i, s in enumerate(self.spots_list):
            if (p != "Tous" and s.program != p) or (b != "Toutes bandes" and s.band != b):
                continue
            hors = bool(s.freq) and not band_in_region(s.freq, reg)
            col = "8a7a9a" if hors else ("9aa7b5" if s.call in worked else "ffffff")
            rows.append({"index": len(rows), "title": f"[color={col}]{s.call}[/color]  [color=ffd27a]{fmt_freq(s.freq)} "
                                                       f"{s.mode}[/color]",
                         "subtitle": f"{s.time.strftime('%H:%M')} · {s.program} {s.ref} {s.name}"[:90],
                         "icon": flag_path(dxcc.country(s.call)), "selected": False, "key": str(i)})
        self.rv_spots.data = rows

    def use_spot(self, key):
        s = self.spots_list[int(key)]
        reg = self.region()
        if s.freq and not band_in_region(s.freq, reg):
            toast(out_of_region_message(s.freq, reg), True)
            return
        self.tune(s.freq or None, s.mode if s.mode in MODES else None)
        self.go("log")
        self.clear_entry()
        self.e_call.text = s.call
        if s.ref:
            self.e_prog.text = s.program
            self.e_p2p.text = s.ref.split()[0]

    def self_spot(self, comment):
        if not self.op:
            toast("Pas d'opération en cours")
            return
        f = self.vfo.get("freq")
        if not f:
            toast("Indiquez la fréquence exacte (touchez la bande en haut)", True)
            return
        acts = {}
        for r in self.op["refs"]:
            if r["program"] in SPOT_PROGRAMS:
                acts.setdefault(r["program"], []).append(r["ref"])
        if not acts:
            toast("Aucune référence avec réseau de spots dans cette opération", True)
            return
        call, mode = self.op["station_call"], self.vfo.get("mode", "SSB")

        def job():
            out = []
            for prog, refs in acts.items():
                err = spots.post_spot(prog, call, call, f, mode, refs[0], comment, keys=self._keys())
                out.append(f"{prog} ✗ {err}" if err else f"{prog} ✓")
            return out
        run_bg(job, lambda res: toast(" · ".join(res), True), lambda e: toast(f"Spot impossible : {e}", True))

    # ------------------------------------------------------------------ bilan, export, mise à jour des contacts
    def _build_stats(self):
        root = BoxLayout(orientation="vertical", padding=dp(6), spacing=dp(6))
        sv, self.stats_box = scroll_form()
        root.add_widget(sv)
        r = GridLayout(cols=2, size_hint_y=None, height=dp(108), spacing=dp(6))
        r.add_widget(btn("Exporter ADIF", self.export, orange=True, height=dp(50)))
        r.add_widget(btn("Partager le log", self.share, height=dp(50)))
        r.add_widget(btn("Contacts (web)", self.update_contacts, height=dp(50)))
        r.add_widget(btn("Synchroniser", lambda: self.sync_now(True), height=dp(50)))
        root.add_widget(r)
        return root

    def fill_stats(self):
        g = self.stats_box
        g.clear_widgets()
        if not self.op:
            g.add_widget(lbl("Aucune opération."))
            return
        from collections import Counter
        live = [q for q in self.qsos if not q["deleted"]]
        calls = {q["call"] for q in live}
        g.add_widget(section(self.op["title"]))
        g.add_widget(lbl(f"[b]{len(live)}[/b] QSO, [b]{len(calls)}[/b] indicatifs différents."))
        for r in self.op["refs"]:
            thr = PROGRAMS.get(r["program"], {}).get("threshold")
            if thr:
                ok = len(calls) >= thr
                g.add_widget(lbl(f"{r['program']} {r['ref']} : {len(calls)}/{thr} "
                                 f"{'[color=5ee05a]validée[/color]' if ok else '[color=ffb340]en cours[/color]'}"))
        g.add_widget(section("Par bande"))
        for b, n in Counter(q["band"] or "?" for q in live).most_common():
            g.add_widget(lbl(f"{b} : {n}"))
        g.add_widget(section("Par mode"))
        for m, n in Counter(q["mode"] or "?" for q in live).most_common():
            g.add_widget(lbl(f"{m} : {n}"))
        hist = self.db.call_history(calls)
        multi = sorted(((c, len(h)) for c, h in hist.items() if len(h) > 1), key=lambda x: -x[1])
        if multi:
            g.add_widget(section("Contactés plusieurs fois (toutes opérations)"))
            for c, n in multi[:40]:
                g.add_widget(lbl(f"{c} : {n} fois"))
        last = self.db.get_meta("sync_last")
        g.add_widget(section("Synchronisation"))
        g.add_widget(lbl(f"Dernière : {parse_iso(last).strftime('%d/%m/%Y %H:%M')} UTC" if last else
                         ("Jamais" if sync.is_configured(self.s) else "Non configurée (Réglages)")))

    def export(self):
        if not self.op:
            return
        qsos = self.db.list_qsos(self.op["id"])
        out = data_dir() / "exports" / adif.safe_name(self.op["title"])
        paths = adif.export_operation(self.op, qsos, out)
        if not paths:
            toast("Aucun QSO à exporter")
            return
        places = {save_to_downloads(p) for p in paths}
        places.discard("")

        def up():
            if sync.is_configured(self.s):
                dav = sync.WebDAV(self.s["sync_url"] + "exports/" + adif.safe_name(self.op["title"]) + "/",
                                  self.s["sync_user"], self.s["sync_password"])
                dav.ensure_folder()
                for p in paths:
                    dav.put(p.name, p.read_bytes())
                return True
            return False
        msg = f"{len(paths)} fichier(s) ADIF" + (f" enregistrés dans {', '.join(places)}" if places else "")
        run_bg(up, lambda sent: toast(msg + (" et envoyés dans le dossier partagé (exports)" if sent else ""), True),
               lambda e: toast(msg + f" — envoi au dossier partagé impossible : {e}", True))

    def share(self):
        if not self.op:
            return
        paths = adif.export_operation(self.op, self.db.list_qsos(self.op["id"]), data_dir() / "exports" /
                                      adif.safe_name(self.op["title"]))
        if not paths:
            return
        names = [p for p in paths if "@" in p.name] or paths
        buttons = [(p.name[:28], (lambda pp=p: share_text(pp.name, pp.read_text(encoding="utf-8")))) for p in names[:3]]
        ask("Partager", "Quel fichier envoyer ? (le contenu ADIF est envoyé par le menu de partage)",
            buttons + [("Annuler", None)])

    def update_contacts(self):
        if not self.op:
            return
        qsos = [q for q in self.db.list_qsos(self.op["id"], include_deleted=False)]
        calls = sorted({q["call"] for q in qsos})
        toast(f"Recherche web de {len(calls)} indicatif(s)…")

        def job():
            return {c: self.lookup.lookup_web(c) for c in calls}

        def ok(res):
            found = 0
            for c, (d, _src) in res.items():
                if not d:
                    continue
                found += 1
                self.db.cache_call(c, d)
                for q in qsos:
                    if q["call"] == c:
                        upd = {k: d[v] for k, v in (("name", "name"), ("qth", "qth"), ("country", "country"),
                                                     ("their_grid", "grid")) if d.get(v)}
                        if upd:
                            self.db.update_qso(q["id"], **upd)
            self.refresh()
            self.fill_stats()
            toast(f"Contacts mis à jour : {found} sur {len(calls)}", True)
        run_bg(job, ok, lambda e: toast(f"Recherche impossible : {e}", True))

    # ------------------------------------------------------------------ synchronisation
    def sync_now(self, manual):
        if self._syncing:
            return
        if not sync.is_configured(self.s):
            if manual:
                ask("Synchronisation", "Configurez d'abord la synchronisation (Réglages → Synchronisation) avec le "
                    "même dossier Nextcloud ou WebDAV que sur votre PC.", [("OK", lambda: self.go("settings"))])
            return
        if not manual and not self.s.get("sync_auto", True):
            return
        self._syncing = True
        if self.op:
            self.db.update_operation(self.op["id"], vfo=self.vfo)
        if manual:
            toast("Synchronisation…")

        def ok(res):
            self._syncing = False
            if res.get("ops") or res.get("qsos"):
                if self.op:
                    self.select_op(self.op["id"])
                else:
                    ops = self.db.list_operations()
                    if ops:
                        self.select_op(ops[0]["id"])
                self.fill_ops()
            if manual or res.get("qsos"):
                toast(sync.summary_text(res), True)

        def err(e):
            self._syncing = False
            if manual:
                toast(f"Synchronisation impossible : {e}", True)
        run_bg(lambda: sync.synchronize(self.db, dict(self.s.data)), ok, err)

    # ------------------------------------------------------------------ réglages et données
    def _build_settings(self):
        sv, g = scroll_form()
        s = self.s
        self.cfg = {}

        def add(key, hint, password=False, value=None):
            g.add_widget(lbl(hint, 13, (0.7, 0.8, 0.92, 1)))
            w = field(hint, str(s.get(key, "") if value is None else value), password=password)
            self.cfg[key] = w
            g.add_widget(w)

        g.add_widget(section("Station"))
        add("station_call", "Votre indicatif")
        add("operator_call", "Opérateur")
        add("operator_name", "Nom affiché")
        add("grid", "Locator (6 caractères)")
        add("power", "Puissance par défaut (W)")
        g.add_widget(lbl("Région IARU", 13, (0.7, 0.8, 0.92, 1)))
        reg_vals = ["Automatique"] + [REGION_LABELS[r] for r in (1, 2, 3)]
        cur = s.get("iaru_region", "auto")
        self.cfg_region = choice(reg_vals, REGION_LABELS[int(cur)] if str(cur) in ("1", "2", "3") else "Automatique")
        g.add_widget(self.cfg_region)
        g.add_widget(section("Synchronisation avec le PC"))
        g.add_widget(lbl("Même réglage que sur le PC (Réglages → Synchronisation). Nextcloud : adresse du serveur, "
                         "identifiant et mot de passe d'application.", 13, (0.75, 0.85, 0.95, 1)))
        add("sync_server", "Adresse Nextcloud (https://…)")
        add("sync_folder", "Dossier (JCFPortable)")
        add("sync_user", "Identifiant")
        add("sync_password", "Mot de passe d'application", password=True)
        g.add_widget(lbl("Ou adresse WebDAV complète (autre serveur) :", 13, (0.7, 0.8, 0.92, 1)))
        self.cfg["sync_url_custom"] = field("https://…/dossier/",
                                            s.get("sync_url", "") if s.get("sync_kind") == "webdav" else "")
        g.add_widget(self.cfg["sync_url_custom"])
        g.add_widget(section("Recherche d'indicatifs"))
        g.add_widget(lbl("Service", 13, (0.7, 0.8, 0.92, 1)))
        self.cfg_lk = choice(["aucun", "hamqth", "qrz"], s.get("lookup_service", "aucun"))
        g.add_widget(self.cfg_lk)
        add("lookup_user", "Identifiant QRZ / HamQTH")
        add("lookup_password", "Mot de passe", password=True)
        g.add_widget(section("Spots"))
        add("gma_read_key", "Clé GMA de lecture (GMA-…)")
        add("gma_submit_key", "Clé GMS d'envoi (GMS-…)", password=True)
        add("parc_api_key", "Clé API PARC", password=True)
        g.add_widget(btn("Enregistrer les réglages", self.save_settings, orange=True))
        g.add_widget(section("Données hors ligne"))
        self.data_msg = lbl("", 13)
        g.add_widget(self.data_msg)
        dl = GridLayout(cols=2, size_hint_y=None, spacing=dp(6))
        dl.bind(minimum_height=dl.setter("height"))
        for p in ("POTA", "WWFF", "SOTA", "GMA", "WWBOTA", "PARC"):
            dl.add_widget(btn(f"Liste {p}", lambda pp=p: self.download(pp), height=dp(46)))
        dl.add_widget(btn("Pays (DXCC)", lambda: self.download("DXCC"), height=dp(46)))
        dl.add_widget(btn("Tester la synchro", lambda: (self.save_settings(), self.sync_now(True)), height=dp(46)))
        g.add_widget(dl)
        g.add_widget(section("À propos"))
        g.add_widget(lbl(f"{APP_NAME} {VERSION} — F4JCF — licence GPL v3"))
        g.add_widget(btn("Vérifier les mises à jour", lambda: self.check_update(True), height=dp(46)))
        return sv

    def save_settings(self):
        s = self.s
        for k, w in self.cfg.items():
            if k == "sync_url_custom":
                continue
            v = w.text.strip()
            s[k] = v.upper() if k in ("station_call", "operator_call") else v
        r = self.cfg_region.text
        s["iaru_region"] = next((k for k, v in REGION_LABELS.items() if v == r), "auto")
        s["lookup_service"] = self.cfg_lk.text
        custom = self.cfg["sync_url_custom"].text.strip()
        if custom:
            s["sync_kind"], s["sync_url"] = "webdav", custom
        elif s.get("sync_server") and s.get("sync_user"):
            s["sync_kind"] = "nextcloud"
            s["sync_url"] = sync.nextcloud_url(s["sync_server"], s["sync_user"], s.get("sync_folder") or "JCFPortable")
        s.save()
        self.lookup = Lookup(s)
        self.owner = (s.get("station_call") or "").split("/")[0]
        toast("Réglages enregistrés")

    def download(self, prog):
        self.data_msg.text = f"Téléchargement {prog}…"
        if prog == "DXCC":
            job = dxcc.get().update
        else:
            def job():
                return download_program(self.db, prog, keys=self._keys())
        run_bg(job, lambda n: setattr(self.data_msg, "text", f"{prog} : {n} enregistrés"),
               lambda e: setattr(self.data_msg, "text", f"[color=ff6b5a]{prog} : {e}[/color]"))

    # ------------------------------------------------------------------ mises à jour de l'application
    def check_update(self, manual):
        import json
        import urllib.request

        def job():
            req = urllib.request.Request("https://api.github.com/repos/F4JCF/jcfportable/releases/latest",
                                         headers={"User-Agent": f"JCFPortable-Android/{VERSION}"})
            with urllib.request.urlopen(req, timeout=15) as r:
                return json.loads(r.read().decode("utf-8"))

        def ok(rel):
            from jcfportable.updater_core import is_newer
            ver = rel.get("tag_name", "").lstrip("v")
            apk = next((a for a in rel.get("assets", []) if a.get("name") == "JCFPortable.apk"), None)
            if not is_newer(ver, VERSION) or not apk:
                if manual:
                    toast(f"Vous avez la dernière version ({VERSION})")
                return
            notes = (rel.get("body") or "").strip()[:700]
            ask("Mise à jour disponible", f"[b]JCF Portable {ver}[/b] est disponible (vous avez la {VERSION}).\n\n"
                f"{notes}\n\nLe fichier va se télécharger : ouvrez-le pour installer la mise à jour. "
                "Votre carnet est conservé.",
                [("Télécharger", lambda: open_url(apk["browser_download_url"])), ("Plus tard", None)])
        run_bg(job, ok, lambda e: manual and toast(f"Vérification impossible : {e}"))


def main():
    try:
        JCFPortableApp().run()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        raise


if __name__ == "__main__":
    sys.exit(main())
