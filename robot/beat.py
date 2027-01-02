"""Our own royalty-free beat: 100 BPM, so one bar (2.4 s) = one picture. Usage: python robot/beat.py out.wav BARS [seed]"""
import sys, numpy as np
from scipy.signal import butter, sosfilt, fftconvolve
from scipy.io import wavfile
SR = 44100; out, bars = sys.argv[1], int(sys.argv[2]); seed = int(sys.argv[3]) if len(sys.argv) > 3 else 1
rng = np.random.default_rng(seed); B = 60 / 100; BAR = 4 * B; N = int(SR * BAR * bars); L = np.zeros(N + SR * 4); R = L.copy()
lp = lambda x, f, o=2: sosfilt(butter(o, f, "low", fs=SR, output="sos"), x); hp = lambda x, f, o=2: sosfilt(butter(o, f, "high", fs=SR, output="sos"), x)
hz = lambda m: 440 * 2 ** ((m - 69) / 12); T = lambda s: np.arange(int(SR * s)) / SR
def add(x, t, g=1., pan=0.):
    i = int(t * SR); x = x[:max(0, len(L) - i)]; L[i:i + len(x)] += x * g * np.cos((pan + 1) * np.pi / 4) * 1.41; R[i:i + len(x)] += x * g * np.sin((pan + 1) * np.pi / 4) * 1.41
def keys(m, d, v):                       # soft electric piano
    t = T(d + 1.2); f = hz(m); e = np.exp(-t * 1.5) * np.minimum(1, t / .006); mod = np.sin(2 * np.pi * f * t) * 1.1 * np.exp(-t * 3.5)
    x = np.sin(2 * np.pi * f * t + mod) + .18 * np.sin(2 * np.pi * f * 2.003 * t) * np.exp(-t * 4); r = int(SR * .5); x = x * e; x[-r:] *= np.linspace(1, 0, r); return lp(x, 2600) * v
def pad(ms, d):
    t = T(d + .6); x = np.zeros(len(t))
    for m in ms:
        for c in (-.06, .05): f = hz(m + c); x += sum(np.sin(2 * np.pi * f * k * t + rng.random() * 6) / k ** 1.6 for k in range(1, 6))
    a = np.minimum(1, t / .5) * np.minimum(1, (t[-1] - t) / .6); return lp(x, 900) * a / len(ms)
def bass(m, d):
    t = T(d); f = hz(m) * (1 + .9 * np.exp(-t * 45)); x = np.tanh(np.sin(2 * np.pi * np.cumsum(f) / SR) * 1.7); return x * np.minimum(1, t / .004) * np.exp(-t * 1.1) * np.minimum(1, (d - t) / .05)
def kick(): t = T(.32); return np.sin(2 * np.pi * np.cumsum(48 + 130 * np.exp(-t * 38)) / SR) * np.exp(-t * 11) + .25 * hp(rng.standard_normal(len(t)), 2500) * np.exp(-t * 260)
def clap(): t = T(.28); n = hp(lp(rng.standard_normal(len(t)), 7500), 1100); e = sum(np.where(t >= d, np.exp(-(t - d) * 120), 0) for d in (0, .011, .022)) * .5 + np.exp(-t * 19) * .55; return n * e
def hat(o=False): t = T(.22 if o else .05); return hp(rng.standard_normal(len(t)), 7800, 4) * np.exp(-t * (16 if o else 85))
ch = [([53, 56, 60, 63, 67], 29), ([49, 56, 60, 63, 65], 25), ([56, 60, 63, 67, 70], 32), ([51, 58, 61, 65, 67], 27)]
mel = [[(0, 72), (1.5, 75), (2.5, 70)], [(0, 72), (1.5, 68), (3, 67)], [(.5, 75), (1.5, 79), (2.5, 77)], [(0, 74), (1.5, 70), (3, 72)]]
for b in range(bars):
    t0 = b * BAR; notes, root = ch[b % 4]; full = b > 0
    add(pad(notes, BAR), t0, .10)
    for k, m in enumerate(notes): add(keys(m, 1.9, 1), t0 + k * .012, .085, (k - 2) * .18)
    for p, m in mel[b % 4]: add(keys(m + 12 if seed % 2 == 0 else m, .7, 1), t0 + p * B, .11, .25)
    if full or bars < 4:
        add(kick(), t0, .62); add(kick(), t0 + 1.5 * B, .5) if b % 2 else add(kick(), t0 + 2.5 * B, .5)
        add(bass(root + 12, 1.4 * B), t0, .34); add(bass(root + 12, 1.1 * B), t0 + 2.5 * B, .30)
        add(clap(), t0 + 2 * B, .30)
        for h in range(8): add(hat(), t0 + h * B / 2 + (.012 if h % 2 else 0), .085 * (1 if h % 2 == 0 else .65), .15)
        if b % 2: [add(hat(), t0 + 3.5 * B + j * B / 6, .05 + .012 * j, -.2) for j in range(3)]
        add(hat(True), t0 + 3 * B, .04, -.3)
    else:
        for h in range(4): add(hat(), t0 + h * B, .05, .15)
ir = rng.standard_normal((2, int(SR * 1.3))) * np.exp(-np.arange(int(SR * 1.3)) / SR * 4.2); send = hp(L + R, 350) * .5
for c, x in zip(ir, (L, R)): x += lp(fftconvolve(send, c)[:len(x)], 5000) * .012
L[:SR * 2] += L[N:N + SR * 2] * .0; M = np.stack([L[:N], R[:N]], 1); M = np.tanh(M / np.abs(M).max() * 1.35); f = int(SR * .25); M[-f:] *= np.linspace(1, 0, f)[:, None]
wavfile.write(out, SR, (M / np.abs(M).max() * .9 * 32767).astype(np.int16))
