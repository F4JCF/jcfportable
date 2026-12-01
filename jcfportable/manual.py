"""Mode d'emploi : document HTML intégré, exporté en PDF à la demande (Aide → Mode d'emploi)."""
from pathlib import Path

from PySide6.QtCore import QMarginsF, QSizeF, QUrl
from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument

from jcfportable import VERSION

MANUEL_DIR = Path(__file__).resolve().parent / "assets" / "manuel"


def manual_html():
    return (MANUEL_DIR / "manuel.html").read_text(encoding="utf-8").replace("@VERSION@", VERSION)


def export_pdf(path):
    """Écrit le mode d'emploi en PDF (A4). Demande une QGuiApplication existante."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = QTextDocument()
    doc.setBaseUrl(QUrl.fromLocalFile(str(MANUEL_DIR) + "/"))
    doc.setHtml(manual_html())
    writer = QPdfWriter(str(path))
    writer.setTitle(f"JCF Portable {VERSION} — Mode d'emploi")
    writer.setCreator("JCF Portable")
    writer.setResolution(150)
    writer.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait,
                                     QMarginsF(15, 15, 15, 15), QPageLayout.Millimeter))
    # largeur de mise en page en points écran pour garder des tailles de police lisibles
    doc.setPageSize(QSizeF(writer.width() * 72 / writer.resolution(), writer.height() * 72 / writer.resolution()))
    doc.print_(writer)
    return path
