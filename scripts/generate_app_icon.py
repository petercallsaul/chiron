"""Generate multi-resolution Chiron clinical desktop app icons (.ico and .png)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter


def _render_master_icon(size: int = 1024) -> Image.Image:
    """Render a 1024x1024 squircle clinical shield + AD8232 ECG waveform icon."""
    s = size
    canvas = Image.new("RGBA", (s, s), (0, 0, 0, 0))

    # Deep titanium slate to surgical teal gradient background (Anti-AI Craft palette)
    grad = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    px = grad.load()
    c_tl = (15, 23, 42)     # Titanium slate #0F172A
    c_mid = (30, 41, 59)    # Slate surface #1E293B
    c_br = (15, 118, 110)   # Clinical surgical teal #0F766E
    for y in range(s):
        ty = y / (s - 1)
        for x in range(s):
            tx = x / (s - 1)
            t = 0.65 * tx + 0.35 * ty
            if t < 0.68:
                u = t / 0.68
                r = int(c_tl[0] + (c_mid[0] - c_tl[0]) * u)
                g = int(c_tl[1] + (c_mid[1] - c_tl[1]) * u)
                b = int(c_tl[2] + (c_mid[2] - c_tl[2]) * u)
            else:
                u = (t - 0.68) / 0.32
                r = int(c_mid[0] + (c_br[0] - c_mid[0]) * (u * 0.72))
                g = int(c_mid[1] + (c_br[1] - c_mid[1]) * (u * 0.72))
                b = int(c_mid[2] + (c_br[2] - c_mid[2]) * (u * 0.72))
            px[x, y] = (r, g, b, 255)

    # Squircle tile mask with generous margin for Windows taskbar & Start Menu
    margin = int(s * 0.055)
    radius = int(s * 0.22)
    mask = Image.new("L", (s, s), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.rounded_rectangle(
        [margin, margin, s - margin - 1, s - margin - 1],
        radius=radius,
        fill=255,
    )
    grad.putalpha(mask)
    canvas.alpha_composite(grad)

    # Subtle ambient top highlight sheen inside tile
    sheen = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    sheen_draw = ImageDraw.Draw(sheen)
    sheen_draw.ellipse(
        [int(s * 0.10), int(-s * 0.22), int(s * 0.90), int(s * 0.45)],
        fill=(255, 255, 255, 38),
    )
    sheen = sheen.filter(ImageFilter.GaussianBlur(radius=int(s * 0.06)))
    sheen_alpha = sheen.getchannel("A")
    # Clip sheen to tile mask
    clipped_sheen = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    clipped_sheen.paste(sheen, (0, 0), mask)
    clipped_sheen.putalpha(Image.composite(sheen_alpha, Image.new("L", (s, s), 0), mask))
    canvas.alpha_composite(clipped_sheen)

    # Crisp glass inner border ring
    border_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    border_draw = ImageDraw.Draw(border_layer)
    border_draw.rounded_rectangle(
        [margin + 4, margin + 4, s - margin - 5, s - margin - 5],
        radius=radius - 4,
        outline=(255, 255, 255, 62),
        width=max(2, int(s * 0.008)),
    )
    canvas.alpha_composite(border_layer)

    # Central clinical shield silhouette (clean white outer stroke + translucent tint)
    shield_pts = [
        (s * 0.50, s * 0.175),
        (s * 0.77, s * 0.265),
        (s * 0.77, s * 0.505),
        (s * 0.72, s * 0.675),
        (s * 0.50, s * 0.845),
        (s * 0.28, s * 0.675),
        (s * 0.23, s * 0.505),
        (s * 0.23, s * 0.265),
    ]
    shield_fill = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    sf_draw = ImageDraw.Draw(shield_fill)
    sf_draw.polygon(shield_pts, fill=(255, 255, 255, 30))
    canvas.alpha_composite(shield_fill)

    shield_outline = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    so_draw = ImageDraw.Draw(shield_outline)
    shield_width = max(4, int(s * 0.044))
    loop = [*shield_pts, shield_pts[0]]
    so_draw.line(loop, fill=(238, 242, 255, 245), width=shield_width, joint="curve")
    for pt in shield_pts:
        r_joint = shield_width * 0.45
        so_draw.ellipse(
            [pt[0] - r_joint, pt[1] - r_joint, pt[0] + r_joint, pt[1] + r_joint],
            fill=(238, 242, 255, 245),
        )
    canvas.alpha_composite(shield_outline)

    # AD8232 Cardiac ECG P-QRS-T Pulse across center with teal glow
    ecg_pts = [
        (s * 0.20, s * 0.525),
        (s * 0.34, s * 0.525),
        (s * 0.385, s * 0.465),  # P wave
        (s * 0.425, s * 0.525),
        (s * 0.455, s * 0.595),  # Q dip
        (s * 0.510, s * 0.310),  # Tall R peak
        (s * 0.575, s * 0.670),  # S dip
        (s * 0.620, s * 0.525),
        (s * 0.670, s * 0.445),  # T wave
        (s * 0.720, s * 0.525),
        (s * 0.815, s * 0.525),
    ]

    glow_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow_layer)
    glow_draw.line(ecg_pts, fill=(45, 212, 191, 185), width=int(s * 0.085), joint="curve")
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=int(s * 0.028)))
    canvas.alpha_composite(glow_layer)

    ecg_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ecg_draw = ImageDraw.Draw(ecg_layer)
    ecg_w = max(4, int(s * 0.052))
    core_w = max(2, int(s * 0.022))
    ecg_draw.line(ecg_pts, fill=(94, 234, 212, 255), width=ecg_w, joint="curve")
    rj = ecg_w * 0.48
    for pt in ecg_pts:
        ecg_draw.ellipse([pt[0] - rj, pt[1] - rj, pt[0] + rj, pt[1] + rj], fill=(94, 234, 212, 255))
    # Crisp bright white inner core along ECG trace so it stays sharp at 16px
    ecg_draw.line(ecg_pts, fill=(240, 253, 250, 255), width=core_w, joint="curve")
    rc = core_w * 0.48
    for pt in ecg_pts:
        ecg_draw.ellipse(
            [pt[0] - rc, pt[1] - rc, pt[0] + rc, pt[1] + rc],
            fill=(240, 253, 250, 255),
        )

    # Endpoint sensor node dots
    for end_pt in (ecg_pts[0], ecg_pts[-1]):
        re = s * 0.038
        ecg_draw.ellipse(
            [end_pt[0] - re, end_pt[1] - re, end_pt[0] + re, end_pt[1] + re],
            fill=(255, 255, 255, 255),
        )
    canvas.alpha_composite(ecg_layer)
    return canvas


def main() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    build_dir = repo_root / "desktop" / "build"
    public_dir = repo_root / "desktop" / "public"
    build_dir.mkdir(parents=True, exist_ok=True)
    public_dir.mkdir(parents=True, exist_ok=True)

    master = _render_master_icon(1024)
    icon_512 = master.resize((512, 512), Image.Resampling.LANCZOS)
    icon_256 = master.resize((256, 256), Image.Resampling.LANCZOS)

    png_path = build_dir / "icon.png"
    public_png = public_dir / "chiron-icon.png"
    ico_path = build_dir / "icon.ico"

    icon_512.save(png_path, format="PNG")
    icon_256.save(public_png, format="PNG")
    master.save(
        ico_path,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f"Generated {png_path}, {public_png}, and {ico_path}")


if __name__ == "__main__":
    main()
