"""Seed the Ubuntu desktop on DISPLAY :99: Persona-style wallpaper, desktop
launcher icons, pcmanfm desktop config, and a custom fluxbox menu.

Runs as the `agent` user at container boot (idempotent).
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HOME = Path.home()
DESKTOP = HOME / "Desktop"
PHANTOM = HOME / ".phantom"


def _font(size: int, bold: bool = True):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
    return ImageFont.load_default()


def make_wallpaper() -> Path:
    PHANTOM.mkdir(parents=True, exist_ok=True)
    out = PHANTOM / "wallpaper.png"
    w, h = 1280, 800
    img = Image.new("RGB", (w, h), (13, 13, 13))
    draw = ImageDraw.Draw(img)

    # Crimson diagonal speed-bands.
    for i, offset in enumerate(range(-400, w + 400, 120)):
        x = offset
        color = (217, 35, 35) if i % 3 == 0 else (60, 18, 18)
        draw.polygon(
            [(x, 0), (x + 46, 0), (x - 180 + 46, h), (x - 180, h)],
            fill=color,
        )

    # Dark vignette panel so text stays legible.
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.rectangle([0, 250, w, 560], fill=(10, 10, 10, 205))
    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(img)

    # Logo tile + wordmark.
    draw.rectangle([120, 300, 200, 380], fill=(217, 35, 35))
    draw.text((132, 302), "P", fill=(255, 255, 255), font=_font(60, True))
    draw.text((222, 300), "HANTOM AGENT", fill=(255, 255, 255), font=_font(58, True))
    draw.text((126, 405), "COMPUTER USE  ·  SANDBOXED UBUNTU 24.04", fill=(255, 150, 150), font=_font(20, False))
    draw.text((126, 440), "deepseek-flash  ·  noVNC  ·  self-correcting loop", fill=(180, 180, 180), font=_font(18, False))

    img.save(out)
    return out


def _desktop_entry(name: str, exec_line: str, icon: str = "application-x-executable") -> str:
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Terminal=false\n"
        f"Name={name}\n"
        f"Exec={exec_line}\n"
        f"Icon={icon}\n"
        "Categories=Utility;\n"
    )


APPS = [
    ("Phantom Agent", "python3 /app/desktop_app/phantom_app.py", "applications-internet"),
    ("Calculator", "galculator", "accessories-calculator"),
    ("LibreOffice Writer", "libreoffice --writer", "libreoffice-writer"),
    ("LibreOffice Calc", "libreoffice --calc", "libreoffice-calc"),
    ("Browser", "chromium-agent", "web-browser"),
    ("Music Player", "audacious", "audio-x-generic"),
    ("Calendar", "osmo", "office-calendar"),
    ("Pong Game", "chromium-agent http://localhost:8000/games/pong.html", "applications-games"),
    ("Terminal", "xterm", "utilities-terminal"),
    ("File Manager", "pcmanfm", "system-file-manager"),
]


def seed_desktop_icons() -> None:
    DESKTOP.mkdir(parents=True, exist_ok=True)
    for name, exec_line, icon in APPS:
        slug = name.lower().replace(" ", "-")
        path = DESKTOP / f"{slug}.desktop"
        path.write_text(_desktop_entry(name, exec_line, icon), encoding="utf-8")
        try:
            path.chmod(0o755)
        except Exception:
            pass


def seed_pcmanfm_config() -> None:
    cfg_dir = HOME / ".config" / "pcmanfm" / "default"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "pcmanfm.conf").write_text(
        "[config]\nbm_open_method=0\n\n"
        "[volume]\nmount_on_startup=0\nmount_removable=0\n\n"
        "[desktop]\n"
        "wallpaper_mode=3\n"
        "wallpaper_common=1\n"
        "wallpaper=/home/agent/.phantom/wallpaper.png\n"
        "desktop_bg=#0d0d0d\n"
        "desktop_fg=#ffffff\n"
        "desktop_shadow=#000000\n"
        "show_wm_menu=0\n"
        "sort=name\n",
        encoding="utf-8",
    )


def seed_fluxbox_menu() -> None:
    fb = HOME / ".fluxbox"
    fb.mkdir(parents=True, exist_ok=True)
    lines = ["[begin] (Phantom Menu)"]
    for name, exec_line, _icon in APPS:
        lines.append(f"  [exec] ({name}) {{{exec_line}}}")
    lines += [
        "  [separator]",
        "  [submenu] (Styles)",
        "    [submenu] (Themes)",
        "      [stylesdir] (~/.fluxbox/styles)",
        "    [end]",
        "  [end]",
        "  [submenu] (Phantom Agent)",
        "    [exec] (Reset Fixtures) {python3 /app/scripts/reset_fixtures.py}",
        "    [exec] (Restart Fluxbox) {fluxbox -rc ~/.fluxbox/init -restart}",
        "  [end]",
        "  [commanddialog] (Phantom Agent Command)",
        "  [reconfig] (Reconfigure)",
        "  [restart] (Restart)",
        "  [separator]",
        "  [exit] (Exit)",
        "[end]",
    ]
    (fb / "menu").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    make_wallpaper()
    seed_desktop_icons()
    seed_pcmanfm_config()
    seed_fluxbox_menu()
    print("desktop seeded")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
