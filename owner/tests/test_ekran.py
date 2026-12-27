import json, pathlib, struct
D = pathlib.Path(__file__).resolve().parent.parent / "docs"
m = json.loads((D / "manifest.webmanifest").read_text(encoding="utf-8"))
assert m["display"] == "standalone" and m["start_url"] == "./"
for i in m["icons"]:
    w, h = struct.unpack(">II", (D / i["src"]).read_bytes()[16:24])
    assert f"{w}x{h}" == i["sizes"], i["src"]
h = (D / "index.html").read_text(encoding="utf-8")
assert 'rel="manifest"' in h and "ikona-apple-180.png" in h and (D / "icons/ikona-apple-180.png").exists()
print("ok ekran")
