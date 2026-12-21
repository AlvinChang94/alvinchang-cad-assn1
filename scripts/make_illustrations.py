"""Generate simple, original SVG illustrations for the sample catalogue.

Using generated artwork avoids any image licensing questions for the sample
data. Staff upload real photos through the Part 2 upload flow.

Usage: python scripts/make_illustrations.py
"""
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "frontend" / "img" / "equipment"
DATA = ROOT / "frontend" / "data" / "equipment.json"

BG = {
    "Cameras": ("#dbe7ff", "#1f4fa3"),
    "Laptops": ("#e3f4e8", "#1d6b3a"),
    "VR headsets": ("#f1e6ff", "#5b2a9e"),
    "Electronics kits": ("#fff1dc", "#8a4b00"),
    "Event gear": ("#ffe4e1", "#a1262b"),
}

ICONS = {
    "camera": '<rect x="110" y="105" width="180" height="120" rx="16" fill="{c}"/>'
              '<rect x="140" y="85" width="50" height="28" rx="6" fill="{c}"/>'
              '<circle cx="200" cy="165" r="42" fill="#fff"/><circle cx="200" cy="165" r="28" fill="{c}"/>'
              '<circle cx="200" cy="165" r="12" fill="#fff" opacity=".6"/><circle cx="262" cy="122" r="7" fill="#fff"/>',
    "camcorder": '<rect x="95" y="115" width="160" height="95" rx="14" fill="{c}"/>'
                 '<polygon points="255,135 315,110 315,215 255,190" fill="{c}"/>'
                 '<circle cx="140" cy="162" r="22" fill="#fff"/><circle cx="140" cy="162" r="11" fill="{c}"/>'
                 '<rect x="180" y="135" width="55" height="35" rx="5" fill="#fff" opacity=".8"/>',
    "action": '<rect x="140" y="105" width="120" height="100" rx="18" fill="{c}"/>'
              '<circle cx="200" cy="155" r="32" fill="#fff"/><circle cx="200" cy="155" r="18" fill="{c}"/>'
              '<rect x="185" y="205" width="30" height="40" fill="{c}"/><rect x="160" y="240" width="80" height="10" rx="4" fill="{c}"/>',
    "laptop": '<rect x="115" y="85" width="170" height="115" rx="10" fill="{c}"/>'
              '<rect x="127" y="97" width="146" height="91" rx="4" fill="#fff" opacity=".85"/>'
              '<path d="M90 205 h220 l-18 22 h-184z" fill="{c}"/>'
              '<rect x="140" y="115" width="80" height="8" rx="4" fill="{c}" opacity=".5"/>'
              '<rect x="140" y="132" width="110" height="8" rx="4" fill="{c}" opacity=".35"/>'
              '<rect x="140" y="149" width="60" height="8" rx="4" fill="{c}" opacity=".35"/>',
    "vr": '<path d="M100 130 q0-30 30-30 h140 q30 0 30 30 v45 q0 30-30 30 h-35 l-20-25 h-30 l-20 25 h-35 q-30 0-30-30z" fill="{c}"/>'
          '<ellipse cx="155" cy="150" rx="28" ry="22" fill="#fff" opacity=".85"/>'
          '<ellipse cx="245" cy="150" rx="28" ry="22" fill="#fff" opacity=".85"/>'
          '<path d="M100 140 h-25 M300 140 h25" stroke="{c}" stroke-width="10" stroke-linecap="round"/>',
    "glasses": '<rect x="105" y="125" width="80" height="55" rx="18" fill="{c}"/>'
               '<rect x="215" y="125" width="80" height="55" rx="18" fill="{c}"/>'
               '<path d="M185 145 q15 -14 30 0" stroke="{c}" stroke-width="9" fill="none"/>'
               '<path d="M105 140 l-35 -15 M295 140 l35 -15" stroke="{c}" stroke-width="9" stroke-linecap="round"/>'
               '<rect x="117" y="137" width="56" height="31" rx="12" fill="#fff" opacity=".7"/>'
               '<rect x="227" y="137" width="56" height="31" rx="12" fill="#fff" opacity=".7"/>',
    "board": '<rect x="95" y="80" width="210" height="150" rx="10" fill="{c}"/>'
             '<rect x="125" y="110" width="60" height="60" rx="4" fill="#1b2330"/>'
             + "".join(f'<rect x="{205 + 14 * i}" y="95" width="8" height="12" fill="#fff" opacity=".85"/>' for i in range(6))
             + "".join(f'<rect x="{115 + 14 * i}" y="205" width="8" height="12" fill="#fff" opacity=".85"/>' for i in range(12))
             + '<circle cx="250" cy="160" r="18" fill="#fff" opacity=".8"/><rect x="215" y="125" width="20" height="14" fill="#fff" opacity=".6"/>',
    "scope": '<rect x="95" y="90" width="210" height="135" rx="12" fill="{c}"/>'
             '<rect x="110" y="105" width="130" height="95" rx="5" fill="#0f2a1a"/>'
             '<path d="M115 160 q15 -40 30 0 t30 0 t30 0 t30 0" stroke="#7CFC9A" stroke-width="4" fill="none"/>'
             '<circle cx="272" cy="125" r="12" fill="#fff" opacity=".85"/><circle cx="272" cy="165" r="12" fill="#fff" opacity=".85"/>',
    "mic": '<rect x="175" y="70" width="50" height="95" rx="25" fill="{c}"/>'
           '<path d="M150 140 q0 55 50 55 q50 0 50 -55" stroke="{c}" stroke-width="10" fill="none"/>'
           '<rect x="195" y="195" width="10" height="35" fill="{c}"/><rect x="165" y="228" width="70" height="10" rx="5" fill="{c}"/>'
           + "".join(f'<rect x="183" y="{85 + 12 * i}" width="34" height="4" fill="#fff" opacity=".6"/>' for i in range(5)),
    "speaker": '<rect x="140" y="65" width="120" height="180" rx="14" fill="{c}"/>'
               '<circle cx="200" cy="190" r="38" fill="#fff" opacity=".85"/><circle cx="200" cy="190" r="16" fill="{c}"/>'
               '<circle cx="200" cy="110" r="18" fill="#fff" opacity=".85"/><circle cx="200" cy="110" r="7" fill="{c}"/>',
    "projector": '<rect x="90" y="120" width="220" height="90" rx="16" fill="{c}"/>'
                 '<circle cx="250" cy="165" r="30" fill="#fff"/><circle cx="250" cy="165" r="16" fill="{c}"/>'
                 '<rect x="115" y="145" width="80" height="8" rx="4" fill="#fff" opacity=".6"/>'
                 '<rect x="115" y="165" width="60" height="8" rx="4" fill="#fff" opacity=".6"/>'
                 '<rect x="110" y="210" width="20" height="14" fill="{c}"/><rect x="270" y="210" width="20" height="14" fill="{c}"/>',
    "light": '<rect x="120" y="70" width="160" height="110" rx="10" fill="{c}"/>'
             + "".join(f'<circle cx="{145 + 22 * (i % 6)}" cy="{92 + 22 * (i // 6)}" r="7" fill="#fff" opacity=".9"/>' for i in range(18))
             + '<rect x="193" y="180" width="14" height="50" fill="{c}"/><path d="M160 250 l40 -25 l40 25" stroke="{c}" stroke-width="8" fill="none"/>',
    "tripod": '<rect x="160" y="70" width="80" height="40" rx="8" fill="{c}"/>'
              '<rect x="194" y="110" width="12" height="40" fill="{c}"/>'
              '<path d="M200 150 L130 250 M200 150 L200 250 M200 150 L270 250" stroke="{c}" stroke-width="9" stroke-linecap="round"/>',
}

ITEMS = [
    ("cam-001", "Mirrorless camera kit (24MP)", "Cameras", "camera", 4,
     "Full-frame mirrorless body with a 28-70mm lens, two batteries, charger and a 128GB card. Good for photography assignments and portfolio shoots."),
    ("cam-002", "4K video camcorder", "Cameras", "camcorder", 3,
     "Handheld 4K camcorder with optical image stabilisation, external mic input and a 3-hour battery. Ideal for interviews and short films."),
    ("cam-003", "Action camera with mounts", "Cameras", "action", 5,
     "Waterproof 4K action camera with chest, helmet and handlebar mounts. Use it for sports, field trips and time-lapse projects."),
    ("cam-004", "Studio tripod (fluid head)", "Cameras", "tripod", 6,
     "Aluminium tripod with a fluid video head and quick-release plate. Holds cameras up to 6kg; height 60-165cm."),
    ("lap-001", "Performance laptop (RTX GPU)", "Laptops", "laptop", 6,
     "15-inch laptop with 32GB RAM and a dedicated RTX GPU. Pre-installed with Unity, Blender and VS Code for game and 3D projects."),
    ("lap-002", "13-inch ultrabook", "Laptops", "laptop", 8,
     "Lightweight 13-inch laptop with 16GB RAM and a full-day battery. Best for presentations, coding and documentation work."),
    ("lap-003", "Chromebook (loaner)", "Laptops", "laptop", 10,
     "Basic Chromebook for short-term use when your own laptop is under repair. Browser-based work only."),
    ("vr-001", "Standalone VR headset", "VR headsets", "vr", 5,
     "Untethered VR headset with two controllers, 128GB storage and a charging dock. Supports developer mode for sideloading your builds."),
    ("vr-002", "PC VR headset with base stations", "VR headsets", "vr", 2,
     "High-fidelity PC-tethered headset with two base stations and controllers. Requires a laptop with a dedicated GPU."),
    ("vr-003", "AR glasses developer kit", "VR headsets", "glasses", 2,
     "See-through AR glasses with a compute puck and SDK access. Suitable for final-year AR prototypes."),
    ("elk-001", "Arduino starter kit", "Electronics kits", "board", 15,
     "Microcontroller board with breadboard, jumper wires, LEDs, sensors, servo and a project booklet. Great for first IoT prototypes."),
    ("elk-002", "Raspberry Pi 5 kit", "Electronics kits", "board", 10,
     "Single-board computer with 8GB RAM, case, power supply, 64GB microSD card and camera module."),
    ("elk-003", "Portable oscilloscope", "Electronics kits", "scope", 3,
     "Two-channel 100MHz handheld oscilloscope with probes and carry case, for debugging circuits and signals."),
    ("evt-001", "Wireless microphone set", "Event gear", "mic", 4,
     "Two wireless lavalier mics with a receiver that plugs into cameras or speakers. Range about 100m."),
    ("evt-002", "Portable PA speaker", "Event gear", "speaker", 3,
     "Battery-powered PA speaker with Bluetooth, two mic inputs and a stand. Suits events of up to 150 people."),
    ("evt-003", "Full HD projector", "Event gear", "projector", 3,
     "1080p projector, 3,500 lumens, with HDMI and USB-C cables and a 100-inch pull-up screen."),
    ("evt-004", "LED light panel kit", "Event gear", "light", 4,
     "Two dimmable bi-colour LED panels with stands and diffusers, for interviews, product shots and livestreams."),
]


def svg(icon: str, bg: str, fg: str, label: str) -> str:
    body = ICONS[icon].replace("{c}", fg)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300" width="400" height="300" '
            f'role="img" aria-label="{label}"><rect width="400" height="300" fill="{bg}"/>{body}</svg>\n')


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    DATA.parent.mkdir(parents=True, exist_ok=True)
    catalogue = []
    for item_id, name, category, icon, units, desc in ITEMS:
        bg, fg = BG[category]
        (OUT / f"{item_id}.svg").write_text(svg(icon, bg, fg, f"Illustration of {name}"), encoding="utf-8")
        catalogue.append({
            "equipmentId": item_id, "name": name, "category": category, "description": desc,
            "imageUrl": f"img/equipment/{item_id}.svg", "totalUnits": units, "availableUnits": units,
        })
    DATA.write_text(json.dumps(catalogue, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(catalogue)} illustrations to {OUT} and catalogue to {DATA}")


if __name__ == "__main__":
    main()
