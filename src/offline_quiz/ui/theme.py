"""Shared visual theme for the application."""

from PySide6.QtWidgets import QApplication


PALETTE = {
    "canvas": "#ECDFD2",
    "surface": "#F8F3EC",
    "ink": "#1C191C",
    "accent": "#8231A6",
}

APPLICATION_STYLESHEET = f"""
QWidget {{
    color: {PALETTE["ink"]};
    font-size: 14px;
}}
QMainWindow {{
    background-color: {PALETTE["canvas"]};
}}
QWidget#appSurface, QWidget#contentSurface {{
    background-color: {PALETTE["canvas"]};
}}
QWidget#sidebar {{
    background-color: {PALETTE["surface"]};
}}
QLabel#brand {{
    color: {PALETTE["ink"]};
    font-size: 17px;
    font-weight: 700;
}}
QLabel#navigationNote {{
    color: {PALETTE["ink"]};
    font-size: 12px;
}}
QLabel#offlineStatus {{
    color: {PALETTE["accent"]};
    background-color: {PALETTE["surface"]};
    border-radius: 12px;
    font-size: 11px;
    font-weight: 700;
    padding: 7px 12px;
}}
QLabel#dashboardTitle {{
    color: {PALETTE["ink"]};
    font-size: 30px;
    font-weight: 700;
}}
QLabel#dashboardDescription {{
    color: {PALETTE["ink"]};
    font-size: 15px;
}}
QLabel#reviewInstructions {{
    color: {PALETTE["ink"]};
    font-size: 14px;
}}
QLabel#parseWarnings, QLabel#reviewWarnings {{
    color: {PALETTE["accent"]};
    background-color: {PALETTE["surface"]};
    border: 1px solid {PALETTE["ink"]};
    padding: 8px;
}}
QLabel#savedStatus {{
    color: {PALETTE["accent"]};
    font-weight: 700;
}}
QListWidget#parsedQuestionList {{
    color: {PALETTE["ink"]};
    background-color: {PALETTE["surface"]};
    border: 1px solid {PALETTE["ink"]};
}}
QListWidget#parsedQuestionList::item {{
    padding: 8px;
}}
QListWidget#parsedQuestionList::item:selected {{
    color: {PALETTE["surface"]};
    background-color: {PALETTE["accent"]};
}}
QWidget#summaryStrip {{
    background-color: {PALETTE["surface"]};
}}
QWidget#metricCell {{
    background-color: {PALETTE["surface"]};
}}
QLabel[objectName$="MetricValue"] {{
    color: {PALETTE["ink"]};
    font-size: 27px;
    font-weight: 700;
}}
QLabel#metricLabel {{
    color: {PALETTE["ink"]};
    font-size: 12px;
}}
QFrame#metricSeparator, QFrame#sidebarDivider {{
    background-color: {PALETTE["ink"]};
    border: none;
    max-width: 1px;
}}
QLabel#emptyStateHeading {{
    color: {PALETTE["ink"]};
    font-size: 20px;
    font-weight: 700;
}}
QLabel#emptyStateDescription {{
    color: {PALETTE["ink"]};
    font-size: 14px;
}}
QTableWidget#pdfSourcesTable, QTableWidget#questionBankTable,
QTableWidget#quizHistoryTable {{
    color: {PALETTE["ink"]};
    background-color: {PALETTE["surface"]};
    alternate-background-color: {PALETTE["canvas"]};
    border: 1px solid {PALETTE["ink"]};
    gridline-color: {PALETTE["ink"]};
    selection-background-color: {PALETTE["accent"]};
    selection-color: {PALETTE["surface"]};
}}
QTableWidget#reviewOptionsTable {{
    color: {PALETTE["ink"]};
    background-color: {PALETTE["surface"]};
    alternate-background-color: {PALETTE["canvas"]};
    border: 1px solid {PALETTE["ink"]};
    gridline-color: {PALETTE["ink"]};
    selection-background-color: {PALETTE["accent"]};
    selection-color: {PALETTE["surface"]};
}}
QTableWidget#pdfSourcesTable::item {{
    padding: 8px;
}}
QHeaderView::section {{
    color: {PALETTE["ink"]};
    background-color: {PALETTE["surface"]};
    border: none;
    border-bottom: 1px solid {PALETTE["ink"]};
    padding: 8px;
    font-weight: 700;
}}
QLabel#welcomeHeading {{
    color: {PALETTE["ink"]};
    font-size: 34px;
    font-weight: 700;
}}
QLabel#welcomeDescription, QLabel#privacyNote {{
    color: {PALETTE["ink"]};
}}
QLabel#welcomeDescription {{
    font-size: 15px;
}}
QLabel#privacyNote {{
    font-size: 13px;
}}
QFrame#accentBand {{
    background-color: {PALETTE["accent"]};
    border: none;
}}
QPushButton#navigationItem {{
    color: {PALETTE["ink"]};
    background-color: {PALETTE["surface"]};
    border: 1px solid {PALETTE["surface"]};
    border-radius: 5px;
    padding: 10px 12px;
    text-align: left;
    font-weight: 500;
}}
QPushButton#navigationItem:hover:enabled {{
    background-color: {PALETTE["canvas"]};
    border-color: {PALETTE["ink"]};
}}
QPushButton#navigationItem:checked {{
    color: {PALETTE["surface"]};
    background-color: {PALETTE["accent"]};
    border-color: {PALETTE["accent"]};
    font-weight: 700;
}}
QPushButton#navigationItem:disabled {{
    color: {PALETTE["ink"]};
    background-color: {PALETTE["surface"]};
    border-color: {PALETTE["surface"]};
}}
QStatusBar {{
    color: {PALETTE["ink"]};
    background-color: {PALETTE["surface"]};
    border-top: 1px solid {PALETTE["ink"]};
}}
QStatusBar::item {{
    border: none;
}}
QPushButton, QToolButton {{
    color: {PALETTE["surface"]};
    background-color: {PALETTE["accent"]};
    border: 1px solid {PALETTE["accent"]};
    border-radius: 5px;
    padding: 8px 14px;
    font-weight: 600;
}}
QPushButton:hover, QToolButton:hover {{
    border-color: {PALETTE["ink"]};
}}
QPushButton:focus, QToolButton:focus {{
    border: 2px solid {PALETTE["ink"]};
}}
QPushButton:disabled, QToolButton:disabled {{
    color: {PALETTE["ink"]};
    background-color: {PALETTE["surface"]};
    border-color: {PALETTE["ink"]};
}}
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox {{
    color: {PALETTE["ink"]};
    background-color: {PALETTE["surface"]};
    border: 1px solid {PALETTE["ink"]};
    border-radius: 4px;
    padding: 7px;
    selection-background-color: {PALETTE["accent"]};
    selection-color: {PALETTE["surface"]};
}}
QCheckBox, QRadioButton {{
    color: {PALETTE["ink"]};
    spacing: 8px;
}}
QMenu {{
    color: {PALETTE["ink"]};
    background-color: {PALETTE["surface"]};
    border: 1px solid {PALETTE["ink"]};
}}
QMenu::item:selected {{
    color: {PALETTE["surface"]};
    background-color: {PALETTE["accent"]};
}}
QToolTip {{
    color: {PALETTE["surface"]};
    background-color: {PALETTE["ink"]};
    border: 1px solid {PALETTE["accent"]};
    padding: 5px;
}}
"""


def configure_application(app: QApplication) -> None:
    """Apply the shared color and widget style to the application."""
    app.setStyleSheet(APPLICATION_STYLESHEET)
