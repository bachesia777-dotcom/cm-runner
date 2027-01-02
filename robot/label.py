"""Text on a picture, to cover a bad logo. python robot/label.py in.jpg out.jpg "line 1|line 2" X Y SIZE box|outline [angle]; LABEL_FONT=/path/font.ttf for another font  (X,Y = centre, 0-1)"""
import os, sys, subprocess
from PIL import Image, ImageDraw, ImageFont
i, o, txt, x, y, size, kind = sys.argv[1:8]; ang = float(sys.argv[8]) if len(sys.argv) > 8 else 0
im = Image.open(i).convert("RGB"); W, H = im.size; px = round(W * float(size)); lines = txt.split("|")
path = os.environ.get("LABEL_FONT") or subprocess.run(["fc-match", "-f", "%{file}", "Inter Display:style=ExtraBold" if kind == "box" else "Inter Display:style=Black"], capture_output=True, text=True).stdout
S = 2; f = ImageFont.truetype(path, px * S); ws = [f.getlength(l) for l in lines]; lh = px * S * (1.42 if os.environ.get("LABEL_FONT") else 1.34); pad = px * S * .34
L = Image.new("RGBA", (int(max(ws) + pad * 6), int(lh * len(lines) + pad * 4)), (0, 0, 0, 0)); d = ImageDraw.Draw(L); cx = L.width / 2
if kind == "box":
    for n, w in enumerate(ws):
        t = pad * 2 + n * lh; d.rounded_rectangle((cx - w / 2 - pad, t - 1, cx + w / 2 + pad, t + lh + 1), px * S * .24, fill="white")
for n, l in enumerate(lines):
    d.text((cx, pad * 2 + n * lh + lh / 2 - (px * S * .1 if os.environ.get("LABEL_FONT") else 0)), l, font=f, fill="black", anchor="mm", **({"stroke_width": round(px * S * .13), "stroke_fill": "white"} if kind != "box" else {}))
L = L.resize((L.width // S, L.height // S), Image.LANCZOS).rotate(ang, expand=True, resample=Image.BICUBIC)
im.paste(L, (round(W * float(x) - L.width / 2), round(H * float(y) - L.height / 2)), L); im.save(o, quality=95, subsampling=0)
