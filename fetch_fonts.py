# Downloads the web fonts (two per design) at build time so the live site loads nothing from Google (DSGVO).
# Every file is checked against a fixed SHA-256 (the files of the npm packages @fontsource/dm-serif-display 5.1.0 and
# @fontsource/figtree 5.1.1, @fontsource/besley 6.0.0 and @fontsource/source-sans-3 6.0.0), so a changed or tampered download is never served; the site then uses a system font.
import hashlib, pathlib, urllib.request
base = "https://cdn.jsdelivr.net/npm/@fontsource/"
files = {
    "dm-serif-display@5.1.0/files/dm-serif-display-latin-400-normal.woff2": "8b0ceabdff07806ce949c228d047d0824bca1bec4c3c3f83ac2cd077a24e55e5",
    "figtree@5.1.1/files/figtree-latin-400-normal.woff2": "cb2880eb4d03a4e6b3e5c3b2812772b6922694d333c4ed8aa529d774ff346e25",
    "figtree@5.1.1/files/figtree-latin-600-normal.woff2": "7f51b3b3e5d27301d34903e74cc550d8cbff6842e1933ea676014da9b1c4aa90",
    "figtree@5.1.1/files/figtree-latin-700-normal.woff2": "5b4140c829a3808a35c730c7070215f3357d845f2b8c443a6446069c56978fdc",
    "besley@6.0.0/files/besley-latin-500-normal.woff2": "4b0048e2cc11ac36c0840ac3f1fdf082adb9708d1c4afb9e6dd166031a7889bf",
    "besley@6.0.0/files/besley-latin-700-normal.woff2": "5240bba69def2667c6be9aa701bd5638c6398cd398b4dbef50c7f2d182c4da77",
    "source-sans-3@6.0.0/files/source-sans-3-latin-400-normal.woff2": "d1bb505326215a2c5771dc1a853229d5513155fccd0700a0436b6840b1528bbd",
    "source-sans-3@6.0.0/files/source-sans-3-latin-600-normal.woff2": "62eba72cf543879451898ecfae29b102356c99a89e3091d97ebb36fbbe07f347",
}
out = pathlib.Path("static/fonts"); out.mkdir(parents=True, exist_ok=True)
for f, sha in files.items():
    try:
        data = urllib.request.urlopen(base + f, timeout=20).read()
        if hashlib.sha256(data).hexdigest() != sha:
            raise ValueError("checksum does not match")
        (out / f.rsplit("/", 1)[1]).write_bytes(data); print("font ok", f)
    except Exception as e:
        print("font skipped (system font fallback):", f, e)
