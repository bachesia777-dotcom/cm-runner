"""Make every channel's files from one slideshow folder (1.jpg, 2.jpg ...; 9:16).
Usage: python robot/social_prep.py SRC_DIR OUT_DIR --id best-1 --title "..." --caption-file c.txt [--ig pad|crop]
"""
import argparse, glob, json, os, subprocess
from PIL import Image, ImageFilter

ap = argparse.ArgumentParser()
ap.add_argument("src"); ap.add_argument("out"); ap.add_argument("--id", required=True); ap.add_argument("--title", required=True)
ap.add_argument("--caption-file", required=True); ap.add_argument("--ig", choices=["pad", "crop"], default="crop"); ap.add_argument("--up", default="", help="per image, how far down the crop starts, 0 to 1, e.g. 2:0.9,5:0.1"); ap.add_argument("--ai-label", action="store_true", help="the robot adds the AI label on every channel"); ap.add_argument("--times", default="", help="seconds per picture, e.g. 3.1,1.55,1.55 (to match a song)"); ap.add_argument("--music", help="wav/mp3 for the video, for example from robot/beat.py"); ap.add_argument("--sec", type=float, default=2.4)
a = ap.parse_args()
files = sorted(glob.glob(os.path.join(a.src, "[0-9]*.jpg")), key=lambda f: int(os.path.basename(f).split(".")[0]))
UP = {int(x.split(":")[0]): float(x.split(":")[1]) for x in a.up.split(",") if x}
assert 2 <= len(files) <= 10, "need 2 to 10 images"
os.makedirs(a.out, exist_ok=True)


def save(im, name, limit):
    for q in (95, 92, 88, 84, 80, 74):
        im.save(os.path.join(a.out, name), quality=q, subsampling=0 if q > 90 else 2)
        if os.path.getsize(os.path.join(a.out, name)) <= limit:
            return
    raise SystemExit(name + " too big")


ims = [Image.open(f).convert("RGB") for f in files]
for i, im in enumerate(ims, 1):
    save(im, f"{i}.jpg", 7_500_000)
    W, H = im.size; w, h = 1440, 1920                       # Instagram shows 3:4, same as his own posts
    if a.ig == "crop":
        r = im.resize((w, round(H * w / W)), Image.LANCZOS); y = round((r.height - h) * UP.get(i, .5)); ig = r.crop((0, y, w, y + h))
    else:
        bg = im.resize((w, round(H * w / W)), Image.LANCZOS); y = (bg.height - h) // 2
        bg = bg.crop((0, y, w, y + h)).filter(ImageFilter.GaussianBlur(60)); fg = im.resize((round(W * h / H), h), Image.LANCZOS)
        bg.paste(fg, ((w - fg.width) // 2, 0)); ig = bg
    save(ig, f"ig{i}.jpg", 7_500_000)
    s = im.copy(); s.thumbnail((1080, 1920), Image.LANCZOS); save(s, f"s{i}.jpg", 950_000)    # Bluesky, X, Telegram
ims[0].save(os.path.join(a.out, "slides.pdf"), save_all=True, append_images=ims[1:], resolution=150, quality=90)   # LinkedIn, swipeable

T = .35; cmd = ["ffmpeg", "-y", "-v", "error"]
D = [float(x) for x in a.times.split(",")] if a.times else [a.sec] * len(files)
assert len(D) == len(files)
for f, d in zip(files, D):
    cmd += ["-loop", "1", "-t", str(d + T), "-r", "30", "-i", f]
cmd += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
flt = "".join(f"[{i}:v]scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920,setsar=1,format=yuv420p,settb=1/30[v{i}];" for i in range(len(files)))
last = "v0"
for i in range(1, len(files)):
    flt += f"[{last}][v{i}]xfade=transition=slideleft:duration={T}:offset={sum(D[:i]):.3f}[x{i}];"; last = f"x{i}"
cmd += ["-filter_complex", flt.rstrip(";"), "-map", f"[{last}]", "-map", f"{len(files)}:a", "-shortest", "-t", f"{sum(D):.3f}", "-c:v", "libx264", "-crf", "17",
        "-preset", "medium", "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", os.path.join(a.out, "video.mp4")]
subprocess.run(cmd, check=True)
if a.music:
    v = os.path.join(a.out, "video.mp4"); os.rename(v, v + ".mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", v + ".mp4", "-i", a.music, "-map", "0:v", "-map", "1:a", "-af", "loudnorm=I=-14:TP=-1.5", "-ar", "44100", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", v], check=True); os.remove(v + ".mp4")
cap = open(a.caption_file, encoding="utf-8").read().strip()
json.dump({"id": a.id, "title": a.title, "caption": cap, "count": len(files), "approved": False, "ai_label": a.ai_label, "instagram_accounts": ["jaffarystudios"]},
          open(os.path.join(a.out, "post.json"), "w"), indent=1, ensure_ascii=False)
print("ready", a.id, len(files))
