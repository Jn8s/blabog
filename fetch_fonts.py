# Downloads the two web fonts at build time so the live site loads nothing from Google (DSGVO).
import urllib.request, pathlib
base = "https://cdn.jsdelivr.net/npm/@fontsource/"
files = ["dm-serif-display@5.1.0/files/dm-serif-display-latin-400-normal.woff2",
         "figtree@5.1.1/files/figtree-latin-400-normal.woff2",
         "figtree@5.1.1/files/figtree-latin-600-normal.woff2",
         "figtree@5.1.1/files/figtree-latin-700-normal.woff2"]
out = pathlib.Path("static/fonts"); out.mkdir(parents=True, exist_ok=True)
for f in files:
    try:
        (out / f.rsplit("/", 1)[1]).write_bytes(urllib.request.urlopen(base + f, timeout=20).read()); print("font ok", f)
    except Exception as e:
        print("font skipped (system font fallback):", f, e)
