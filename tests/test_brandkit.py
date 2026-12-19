import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from reelstudio.brandkit import BrandKit, list_kits, load_kit, save_kit, mix
from reelstudio.config import Settings


def test_default_kit():
    k = load_kit("")
    assert k.accent == "#FA7416" and "FA7416" in k.stage_css()


def test_save_load_roundtrip():
    d = tempfile.mkdtemp()
    logo = os.path.join(d, "l.png")
    open(logo, "wb").write(b"x")
    save_kit(BrandKit(name="Acme Co", company="Acme", accent="#2563EB", logo=logo), d)
    assert list_kits(d) == ["acme-co"]
    k = load_kit("acme-co", d)
    assert k.company == "Acme" and k.accent == "#2563EB" and os.path.exists(k.logo)


def test_apply_and_colours():
    s = Settings()
    BrandKit(caption_size=90, caption_color="#00FF00", music_volume=.2).apply_settings(s)
    assert s.caption_size == 90 and s.caption_color == "#00FF00" and s.music_volume == .2
    assert mix("#000000", "#FFFFFF", .5) == "#808080"


def test_colour_picker_formats():
    from reelstudio.brandkit import norm_hex
    assert norm_hex("rgba(250, 116, 22, 1)") == "#FA7416" and norm_hex("#abc") == "#AABBCC"
    k = BrandKit(accent="rgba(37, 99, 235, 1)", caption_color="rgb(255,255,255)")
    assert k.accent == "#2563EB" and k.caption_color == "#FFFFFF" and "#2563EB" in k.stage_css()
