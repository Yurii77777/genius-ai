"""visemes — the mouth of a spoken line, read from its own sound, for the avatar window (avatar/GeniusAvatar).

timeline(audio, rate) -> {"fps": 60, "frames": n, "jaw": [...], "funnel": [...], ...}, each channel 0..100 per frame.
It needs no phonemes, so it is the same for every engine and language (StyleTTS2 uk, Kokoro en). Each frame's
first two formants come from linear prediction (LPC); measured on our voices, F2 parts the vowels cleanly:
у ~650 Hz, о ~800, а ~1700, е ~2150, і ~2700 (Kokoro: oo ~1600, ah ~2300, ee ~2700).
  jaw      how open: loud voiced sound, more for a high F1 (а) than for і, у
  funnel   rounded lips (о, у, oo): a low F2
  pucker   tight round lips (у, u): the lowest F2
  stretch  spread lips (і, е, ee): a high F2; also the teeth of a hiss (с, ш, s, sh)
  upper    the upper lip lifted on a hiss
Silence is a closed mouth, so м, п, б close it by themselves.
Every channel is smoothed (fast attack, slower release) so the face moves, not flickers.
numpy only; imported when a line is spoken, never at the server's start.
"""
import json
import os

FPS = 60
CHANNELS = ("jaw", "funnel", "pucker", "stretch", "upper")


def _formants(frame, rate, order=12):
    """F1, F2 of one frame by LPC (autocorrelation, Levinson), or None for a frame with no clear resonances."""
    import numpy as np
    x = np.append(frame[0], frame[1:] - 0.63 * frame[:-1]) * np.hamming(len(frame))
    r = np.correlate(x, x, "full")[len(x) - 1:len(x) + order]
    if r[0] <= 1e-9:
        return None
    a = np.zeros(order + 1)
    a[0] = 1.0
    e = r[0]
    for i in range(1, order + 1):
        k = -(r[i] + np.dot(a[1:i], r[i - 1:0:-1])) / e
        a[1:i + 1] = a[1:i + 1] + k * a[i - 1::-1][:i]
        e *= 1 - k * k
        if e <= 0:
            return None
    found = []
    for z in np.roots(a):
        if z.imag <= 0:
            continue
        f = np.angle(z) * rate / (2 * np.pi)
        bw = -rate / np.pi * np.log(abs(z))
        if f > 200 and bw < 500:
            found.append(f)
    found.sort()
    return (found[0], found[1]) if len(found) >= 2 else None


def _smooth(x, attack=0.55, release=0.22):
    out = []
    v = 0.0
    for s in x:
        v += (s - v) * (attack if s > v else release)
        out.append(v)
    return out


def timeline(audio, rate, fps=FPS):
    import numpy as np
    x = np.asarray(audio, dtype=np.float64)
    if x.ndim > 1:
        x = x.mean(axis=1)
    step = max(1, int(rate // 12000))          # formants below 6 kHz: 12 kHz is enough
    lx, lrate = x[::step], rate / step
    hop = rate / fps
    n = int(np.ceil(len(x) / hop))
    win = int(rate * 0.03)
    lwin = int(lrate * 0.03)
    spec_win = 1 << int(np.ceil(np.log2(win)))
    freq = np.fft.rfftfreq(spec_win, 1 / rate)
    hiss_band = (freq >= 3500) & (freq < min(9000, rate / 2))

    rms, energy, hiss, f1s, f2s = np.zeros(n), np.zeros(n), np.zeros(n), np.zeros(n), np.zeros(n)
    f1, f2 = 500.0, 1500.0                      # a neutral mouth until the first voiced frame
    for j in range(n):
        c = int(j * hop)
        seg = x[max(0, c - win // 2):c + win // 2]
        if len(seg) < 16:
            continue
        rms[j] = np.sqrt(np.mean(seg * seg))
        p = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), spec_win)) ** 2
        energy[j] = p.sum() + 1e-12
        hiss[j] = p[hiss_band].sum() / energy[j]
        lc = int(c / step)
        lseg = lx[max(0, lc - lwin // 2):lc + lwin // 2]
        if len(lseg) >= lwin // 2:
            f = _formants(lseg, lrate)
            if f:
                f1, f2 = f
        f1s[j], f2s[j] = f1, f2

    db = 20 * np.log10(rms + 1e-9)                              # dB of full scale
    ref = max(np.percentile(db, 95) if n else 0.0, -35.0)       # a whisper-quiet line is not made loud
    loud = np.clip((db - (ref - 30)) / 24, 0, 1)                # 0 at 30 dB under the line's loud parts
    fric = np.clip((hiss - 0.25) / 0.45, 0, 1)                 # с, ш, ф, s, sh
    voiced = loud * (1 - fric)
    openness = np.clip((f1s - 280) / 450, 0, 1)
    rounded = np.clip((1300 - f2s) / 500, 0, 1)
    spread = np.clip((f2s - 1800) / 800, 0, 1)

    ch = {
        "jaw": voiced * (0.4 + 0.6 * openness) * (1 - 0.35 * rounded) + loud * fric * 0.12,
        "funnel": voiced * rounded * 0.85,
        "pucker": voiced * rounded ** 2 * 0.7,
        "stretch": voiced * spread * 0.55 + loud * fric * 0.45,
        "upper": loud * fric * 0.55,
    }
    out = {"fps": fps, "frames": n}
    for k in CHANNELS:
        out[k] = [int(round(min(1.0, max(0.0, v)) * 100)) for v in _smooth(ch[k])]
    return out


def write(path, audio, rate, line):
    """The timeline next to speaking.json, atomically; `line` ties it to that line's record."""
    data = timeline(audio, rate)
    data["line"] = line
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, separators=(",", ":"))
    os.replace(tmp, path)
