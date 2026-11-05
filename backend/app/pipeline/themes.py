from __future__ import annotations

FONTS = {
    "sans": "'Inter', 'Segoe UI', system-ui, -apple-system, Roboto, Arial, sans-serif",
    "serif": "Georgia, 'Times New Roman', 'Noto Serif', serif",
    "mono": "'JetBrains Mono', 'Cascadia Code', Consolas, 'Courier New', monospace",
    "rounded": "'Nunito', 'Varela Round', 'Segoe UI', system-ui, sans-serif",
    "display": "'Trebuchet MS', 'Gill Sans', 'Segoe UI', system-ui, sans-serif",
}

THEMES: dict[str, dict[str, str]] = {
    "clean": {
        "label": "Clean",
        "bg": "#ffffff",
        "surface": "#f5f7fb",
        "text": "#16181d",
        "muted": "#5b6270",
        "accent": "#2f6fed",
        "accent_text": "#ffffff",
        "border": "#e3e7ef",
        "radius": "10px",
        "font_body": "sans",
        "font_heading": "sans",
        "space": "24px",
        "nav_bg": "#ffffff",
    },
    "warm": {
        "label": "Warm",
        "bg": "#fdf8f1",
        "surface": "#f6ead9",
        "text": "#3a2a1e",
        "muted": "#7a6250",
        "accent": "#c4572e",
        "accent_text": "#fffaf3",
        "border": "#ead8c0",
        "radius": "14px",
        "font_body": "sans",
        "font_heading": "serif",
        "space": "28px",
        "nav_bg": "#f6ead9",
    },
    "bold": {
        "label": "Bold",
        "bg": "#0f1117",
        "surface": "#1a1d27",
        "text": "#f1f2f6",
        "muted": "#a3a8b8",
        "accent": "#b6f24a",
        "accent_text": "#0f1117",
        "border": "#2a2f3d",
        "radius": "4px",
        "font_body": "display",
        "font_heading": "display",
        "space": "28px",
        "nav_bg": "#0f1117",
    },
}

DEFAULT_THEME = "clean"


def get_theme(theme_id: str | None) -> dict[str, str]:
    return THEMES.get(theme_id or DEFAULT_THEME, THEMES[DEFAULT_THEME])


def list_themes() -> list[dict[str, str]]:
    return [{"id": tid, "label": t["label"], "accent": t["accent"], "bg": t["bg"]} for tid, t in THEMES.items()]
