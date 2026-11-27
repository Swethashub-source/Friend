"""Application styles, shared by every screen."""


def stylesheet(dark: bool) -> str:
    bg, panel, text, muted, border, field = (
        ("#101821", "#19242f", "#f0f5f6", "#a4b5c2", "#314151", "#121d28")
        if dark
        else ("#f3f6f7", "#ffffff", "#182e3b", "#58717e", "#d9e3e6", "#f7fafb")
    )
    return f"""
    QWidget {{ font-family: 'Segoe UI'; font-size: 10.5pt; color: {text}; }}
    QMainWindow, QStackedWidget, QWidget#page {{ background: {bg}; }}
    QFrame#sidebar {{ background: #132b34; border: none; }}
    QFrame#sidebar QLabel {{ color: #e8f4f2; background: transparent; }}
    QFrame#sidebar QLabel#muted {{ color: #a4bcbf; }}
    QFrame#card {{ background: {panel}; border: 1px solid {border}; border-radius: 16px; }}
    QFrame#card QLabel {{ background: transparent; border: none; }}
    QLabel#title {{ font-size: 22.5pt; font-weight: 700; }}
    QLabel#subtitle {{ font-size: 13.5pt; font-weight: 600; }}
    QLabel#muted {{ color: {muted}; }}
    QLabel#metric {{ font-size: 25.5pt; font-weight: 700; }}
    QFrame#card QLabel#badge {{ background: #c9f3e6; color: #15523e;
        padding: 7px 12px; border-radius: 12px; }}
    QPushButton {{ background: {field}; border: 1px solid {border}; border-radius: 9px;
        padding: 10px 16px; font-weight: 600; }}
    QPushButton:hover {{ border-color: #3eaa8b; }}
    QPushButton:disabled {{ color: {muted}; background: {bg}; }}
    QPushButton#primary {{ color: #102e26; background: #75d7b4; border: none; }}
    QPushButton#primary:disabled {{ color: {muted}; background: {bg}; border: 1px solid {border}; }}
    QPushButton#nav {{ color: #b4c9cc; background: transparent; border: none;
        text-align: left; padding: 13px 15px; }}
    QPushButton#nav:checked {{ background: #28454c; color: #ffffff; }}
    QLineEdit, QComboBox {{ background: {field}; border: 1px solid {border};
        border-radius: 8px; padding: 11px; selection-background-color: #3eaa8b; }}
    QLineEdit:focus {{ border: 1px solid #3eaa8b; }}
    QScrollArea {{ border: none; background: {bg}; }}
    QStatusBar {{ background: {panel}; color: {muted}; }}
    QToolTip {{ background: {panel}; color: {text}; border: 1px solid {border}; }}
    """
