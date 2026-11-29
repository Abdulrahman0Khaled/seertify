"""Versioned, data-only design registry. No third-party template code/assets."""


def preset(key, name, category, composition="linear", font="Arial", size=14,
           padding=48, columns=(1,), heading=19, name_size=32, align="start",
           treatment="plain", gap=7, section_gap=15, color="#183048"):
    return {"id": key, "name": name, "description": f"{category} · {composition} · {treatment}",
            "schema_version": "1.0", "category": category, "languages": ["ar", "en"],
            "ats": composition == "linear" and len(columns) == 1,
            "layout": {"mode": "ats", "columns": list(columns), "gap": 28, "padding": padding},
            "style": {"font_family": font, "font_size": size, "color": "#243342"},
            "tokens": {"composition": composition, "heading_font": font,
                       "heading_size": heading, "name_size": name_size, "header_align": align,
                       "heading_treatment": treatment, "accent": color,
                       "block_gap": gap, "section_gap": section_gap}}


BUILTIN_TEMPLATES = [
    preset("ats-classic", "Minimal Professional", "ATS", heading=18, name_size=28),
    preset("executive", "Executive", "Executive", font="Georgia", padding=64, heading=19, name_size=36, align="center", treatment="rule", section_gap=20, color="#172554"),
    preset("modern-columns", "Modern Corporate", "Corporate", "sidebar", columns=(.67, .33), treatment="tint", name_size=34, color="#115e59"),
    preset("consulting", "Consulting Brief", "Corporate", size=13, padding=42, heading=16, name_size=28, treatment="rule", gap=3, section_gap=10),
    preset("technology", "Technology", "Technology", "sidebar", columns=(.72, .28), font="Arial", heading=16, name_size=38, treatment="bar", gap=5, color="#1d4ed8"),
    preset("engineering", "Engineering Ledger", "Technology", "labelled", columns=(.24, .76), heading=15, name_size=30, treatment="rule", gap=5, color="#334155"),
    preset("academic", "Academic Record", "Academic", font="Times New Roman", padding=56, size=15, heading=21, name_size=30, align="center", treatment="rule", gap=5),
    preset("research", "Research Index", "Academic", "labelled", columns=(.2, .8), font="Georgia", heading=14, size=13, name_size=32, section_gap=22),
    preset("creative", "Creative Portfolio", "Creative", "sidebar", columns=(.6, .4), heading=23, name_size=46, treatment="tint", section_gap=24, color="#7c3aed"),
    preset("editorial", "Elegant Editorial", "Editorial", font="Georgia", padding=72, heading=24, name_size=44, treatment="rule", section_gap=26),
    preset("luxury", "Luxury Minimal", "Editorial", font="Georgia", padding=80, size=13, heading=16, name_size=38, align="center", gap=10, section_gap=28, color="#80623a"),
    preset("traditional", "Traditional", "Traditional", font="Times New Roman", padding=48, heading=18, name_size=26, align="center", treatment="rule", gap=4, section_gap=10, color="#111827"),
    preset("contemporary", "Contemporary", "Corporate", "sidebar", columns=(.62, .38), padding=36, heading=17, name_size=40, treatment="bar", gap=8, section_gap=20),
    preset("compact", "Single Page Focus", "ATS", size=12, padding=32, heading=15, name_size=25, treatment="rule", gap=2, section_gap=7),
    preset("balanced", "Balanced Columns", "Corporate", "balanced", columns=(.5, .5), padding=44, heading=18, name_size=34, treatment="rule", gap=6),
    preset("arabic-professional", "عربي احترافي", "Arabic", font="IBM Plex Sans Arabic", size=15, padding=56, heading=20, name_size=36, treatment="tint", gap=8, section_gap=20, color="#14532d"),
    preset("bilingual", "Bilingual / ثنائي اللغة", "Arabic", "sidebar", columns=(.58, .42), font="IBM Plex Sans Arabic", size=14, heading=18, name_size=32, treatment="rule", gap=8),
    preset("portfolio", "Project Showcase", "Creative", "balanced", columns=(.57, .43), padding=38, heading=22, name_size=42, treatment="tint", section_gap=22, color="#9f1239"),
    preset("graduate", "Graduate Story", "ATS", heading=20, name_size=34, treatment="bar", padding=52, gap=8, section_gap=18, color="#0369a1"),
    preset("leadership", "Leadership Dossier", "Executive", "labelled", columns=(.27, .73), font="Georgia", padding=60, heading=17, name_size=40, treatment="tint", section_gap=24, color="#713f12"),
]
