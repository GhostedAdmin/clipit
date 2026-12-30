#!/usr/bin/env python3
"""ClipiT — free CapCut-rival editor. Stage 5A (local): timeline, trim/split,
text, transitions, filters, caption styles, adjustments, speed, multi-clip
export, silence/filler auto-cut, highlights, social generator, face-aware
reframe (OpenCV YuNet), stickers, royalty-free music + ducking, effects,
templates, background removal (rembg u2net_human_seg model via onnxruntime,
free), voiceover record/upload, text-to-speech (edge-tts free, Piper offline
fallback). Flask + faster-whisper + FFmpeg. $0, no keys."""
import os, uuid, json, subprocess, threading, re, math, hashlib, time
from collections import Counter
from flask import Flask, request, jsonify, send_from_directory
RENDER_LOCK=threading.Semaphore(1)  # one render at a time (1GB Micro)
_WHISPER=None; _WHISPER_LOCK=threading.Lock()

BASE = os.path.dirname(os.path.abspath(__file__))
UP = os.path.join(BASE, "uploads"); OUT = os.path.join(BASE, "outputs")
ASSETS = os.path.join(BASE, "assets")
STK_DIR = os.path.join(ASSETS, "stickers"); MUS_DIR = os.path.join(ASSETS, "music")
FACE_MODEL = os.path.join(ASSETS, "models", "face_detection_yunet_2023mar.onnx")
# Stage 5A: background removal = rembg's u2net_human_seg model run directly
# on onnxruntime (already a dependency) — same model rembg uses, without
# rembg's heavy pymatting/scikit-image dependency chain.
SEG_MODEL = os.path.join(ASSETS, "models", "u2net_human_seg.onnx")
SEG_URL = ("https://github.com/danielgatis/rembg/releases/download/v0.0.0/"
           "u2net_human_seg.onnx")
CACHE_DIR = os.path.join(BASE, "cache")
PIPER_DIR = os.path.join(ASSETS, "models", "piper")
PIPER_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
TTS_VOICES = {  # key: label, edge-tts voice, piper fallback (file, url path)
 "aria":  {"label": "Aria — US female", "edge": "en-US-AriaNeural",
           "piper": "en_US-amy-medium", "piper_path": "en/en_US/amy/medium/"},
 "guy":   {"label": "Guy — US male", "edge": "en-US-GuyNeural",
           "piper": "en_US-joe-medium", "piper_path": "en/en_US/joe/medium/"},
 "sonia": {"label": "Sonia — UK female", "edge": "en-GB-SoniaNeural",
           "piper": "en_GB-alan-medium", "piper_path": "en/en_GB/alan/medium/"},
 "ryan":  {"label": "Ryan — UK male", "edge": "en-GB-RyanNeural",
           "piper": "en_GB-alan-medium", "piper_path": "en/en_GB/alan/medium/"},
}
EFFECTS = {"none", "zoom", "shake", "flash", "glitch", "slowramp"}
TEMPLATES = {
 "hook_reveal": {"name": "🎣 Hook + Reveal", "filter": "pop", "transition": "zoom",
   "caption_style": "hormozi", "effect": "zoom", "music": "hype-neon.wav",
   "music_volume": 0.35, "duck": True, "face_reframe": False,
   "texts": [{"text": "WAIT FOR IT… 👀", "at": "start", "dur": 2.5, "y": 0.18}],
   "stickers": [{"name": "wow.png", "at": "end-2", "dur": 2, "x": 0.78, "y": 0.24, "size": 0.34}]},
 "before_after": {"name": "🔀 Before / After", "filter": "vivid", "transition": "wipe",
   "caption_style": "box", "effect": "none", "music": "pop-bounce.wav",
   "music_volume": 0.3, "duck": True, "face_reframe": False, "split_mid": True,
   "texts": [{"text": "BEFORE", "at": "start", "dur": 2, "y": 0.16},
             {"text": "AFTER 🔥", "at": "mid", "dur": 2, "y": 0.16}],
   "stickers": [{"name": "check.png", "at": "end-1.8", "dur": 1.8, "x": 0.8, "y": 0.22, "size": 0.26}]},
 "talking_head": {"name": "🗣️ Talking Head Captions", "filter": "cinematic",
   "transition": "fade", "caption_style": "hormozi", "effect": "none",
   "music": "lofi-chill.wav", "music_volume": 0.18, "duck": True,
   "face_reframe": True, "texts": [], "stickers": []},
 "rip_pull": {"name": "👑 Rip / Pull Showcase", "filter": "pop", "transition": "zoom",
   "caption_style": "neon", "effect": "flash", "music": "trap-gold.wav",
   "music_volume": 0.4, "duck": True, "face_reframe": False,
   "texts": [{"text": "BIG PULL 🔥", "at": "start", "dur": 2.5, "y": 0.16}],
   "stickers": [{"name": "fire.png", "at": "start", "dur": 3, "x": 0.16, "y": 0.24, "size": 0.28},
                {"name": "crown.png", "at": "end-2.5", "dur": 2.5, "x": 0.82, "y": 0.2, "size": 0.3}]},
}
os.makedirs(UP, exist_ok=True); os.makedirs(OUT, exist_ok=True)
os.makedirs(CACHE_DIR, exist_ok=True); os.makedirs(PIPER_DIR, exist_ok=True)
app = Flask(__name__); app.config["MAX_CONTENT_LENGTH"] = 500*1024*1024
jobs = {}; media = {}

PLATFORMS = {"tiktok":(1080,1920),"reels":(1080,1920),"shorts":(1080,1920),
             "youtube":(1920,1080),"square":(1080,1080)}
FILTERS = {  # ffmpeg vf fragments
 "none":"", "vivid":"eq=saturation=1.45:contrast=1.12",
 "warm":"colorbalance=rs=.18:gs=.05:bs=-.18,eq=saturation=1.15",
 "cool":"colorbalance=rs=-.15:bs=.2,eq=saturation=1.1",
 "mono":"hue=s=0,eq=contrast=1.15",
 "vintage":"curves=vintage,eq=saturation=.85",
 "cinematic":"curves=preset=increase_contrast,colorbalance=bs=.08:rs=-.05,eq=saturation=.92",
 "pop":"eq=saturation=1.7:contrast=1.2:brightness=.03"}
TRANSITIONS = {"cut":None,"fade":"fade","dissolve":"dissolve","slide":"slideleft",
               "wipe":"wipeleft","circle":"circleopen","zoom":"zoomin"}
CAP_STYLES = {  # name: (font, primary, highlight, outline, back, bold, chunk)
 "hormozi":("DejaVu Sans","&H00FFFFFF","&H0000FFFF","&H00000000","&H64000000",-1,3),
 "minimal":("DejaVu Sans","&H00FFFFFF","&H00FFFFFF","&H00000000","&H00000000",0,5),
 "neon":("DejaVu Sans","&H00FFFF00","&H00FF00FF","&H00000000","&H64000000",-1,3),
 "box":("DejaVu Sans","&H00000000","&H000000FF","&H00FFFFFF","&H00FFFFFF",-1,4)}

def probe(path):
    r = subprocess.run(["ffprobe","-v","error","-show_entries",
        "format=duration:stream=codec_type,width,height","-of","json",path],
        capture_output=True, text=True)
    d = json.loads(r.stdout or "{}"); dur = float(d.get("format",{}).get("duration",0))
    has_audio = any(s.get("codec_type")=="audio" for s in d.get("streams",[]))
    return dur, has_audio

def probe_dims(path):
    r = subprocess.run(["ffprobe","-v","error","-select_streams","v:0",
        "-show_entries","stream=width,height","-of","json",path],
        capture_output=True, text=True)
    try:
        s = json.loads(r.stdout)["streams"][0]; return int(s["width"]), int(s["height"])
    except Exception:
        return 1080, 1920

# ---------------- Stage 4: face-aware reframe (YuNet, free) ----------------
def face_track(path, start=0.0, end=None):
    """Sample frames, detect largest face, smooth center track.
    Returns (points, found, sampled): points=[(src_t, cx_frac, cy_frac)]."""
    try:
        import cv2
    except Exception:
        return [], 0, 0
    if not os.path.exists(FACE_MODEL): return [], 0, 0
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    total = cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps
    end = total if end is None else min(end, total)
    det = cv2.FaceDetectorYN_create(FACE_MODEL, "", (320, 320), 0.55, 0.3, 5000)
    raw, sampled, t = [], 0, float(start)
    while t < end and sampled < 90:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000); ok, fr = cap.read()
        if ok:
            sampled += 1
            if fr.shape[1] > 640:
                fr = cv2.resize(fr, (640, int(fr.shape[0]*640/fr.shape[1])))
            det.setInputSize((fr.shape[1], fr.shape[0]))
            _, faces = det.detect(fr)
            if faces is not None and len(faces):
                f = max(faces, key=lambda x: x[2] * x[3])  # largest face
                raw.append((t, (f[0] + f[2] / 2) / fr.shape[1],
                            (f[1] + f[3] / 2) / fr.shape[0]))
        t += 0.5
    cap.release()
    if not raw: return [], 0, sampled
    # fill full span + EMA smoothing (smooth pan, no jitter)
    pts, cx, cy = [], raw[0][1], raw[0][2]
    ri = 0; t = float(start)
    while t < end:
        while ri + 1 < len(raw) and raw[ri + 1][0] <= t: ri += 1
        tx, ty = raw[ri][1], raw[ri][2]
        cx += 0.35 * (tx - cx); cy += 0.35 * (ty - cy)  # ease toward face
        pts.append((round(t, 2), round(float(cx), 4), round(float(cy), 4))); t += 0.5
    return pts, len(raw), sampled

def _piecewise(points):
    """[(t,val)] -> ffmpeg expression, linear between points."""
    if len(points) == 1: return f"{points[0][1]:.1f}"
    expr = f"{points[-1][1]:.1f}"
    for i in range(len(points) - 2, -1, -1):
        t0, v0 = points[i]; t1, v1 = points[i + 1]
        seg = f"({v0:.1f}+({v1-v0:.1f})*(t-{t0:.2f})/{max(t1-t0,0.01):.2f})"
        expr = f"if(lt(t,{t1:.2f}),{seg},{expr})"
    return expr

def face_crop(clip, path, w, h):
    """Returns (vf_fragment, info). Fragment replaces scale+crop, keeps face
    centered with smooth pan; falls back to center crop if no face found."""
    sw, sh = probe_dims(path)
    sf = max(w / sw, h / sh)
    scaled_w = max(w, int(round(sw * sf / 2)) * 2)
    scaled_h = max(h, int(round(sh * sf / 2)) * 2)
    pts, found, sampled = face_track(path, clip["start"], clip["end"])
    info = {"found": found, "sampled": sampled, "fallback": not pts}
    if not pts:
        return (f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}", info)
    sp = clip.get("speed", 1)
    step = max(1, len(pts) // 24)
    sel = pts[::step] + ([pts[-1]] if pts[-1] not in pts[::step] else [])
    xs, ys = [], []
    for t, cx, cy in sel:
        ot = max(0.0, (t - clip["start"]) / sp)
        xs.append((ot, min(max(cx * scaled_w - w / 2, 0), scaled_w - w)))
        ys.append((ot, min(max(cy * scaled_h - h / 2, 0), scaled_h - h)))
    frag = (f"scale={scaled_w}:{scaled_h},"
            f"crop={w}:{h}:x='{_piecewise(xs)}':y='{_piecewise(ys)}'")
    return frag, info

def ass_time(t):
    return f"{int(t//3600)}:{int(t%3600//60):02d}:{t%60:05.2f}"

def esc(s): return s.replace("{","").replace("}","").replace("\n","\\N")

def build_ass(words, texts, path, w, h, style_name):
    font, prim, hi, outl, back, bold, chunk_n = CAP_STYLES.get(style_name, CAP_STYLES["hormozi"])
    fs = 66 if h > w else 50
    border = 3 if style_name=="box" else 1
    lines = [f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Alignment, MarginV, Outline, Shadow, BorderStyle
Style: Cap,{font},{fs},{prim},{hi},{outl},{back},{bold},2,{int(h*0.16)},4,2,{border}
Style: Txt,{font},{int(fs*1.1)},&H00FFFFFF,&H0000FFFF,&H00000000,&H64000000,-1,5,0,5,2,1
[Events]
Format: Layer, Start, End, Style, Text"""]
    for i in range(0, len(words), chunk_n):
        chunk = words[i:i+chunk_n]
        for j, wd in enumerate(chunk):
            start = wd["start"]
            end = chunk[j+1]["start"] if j+1 < len(chunk) else wd["end"]
            parts = []
            for k, c in enumerate(chunk):
                t = esc(c["word"].strip().upper())
                parts.append("{\\c"+hi[2:]+"\\fscx118\\fscy118}"+t+"{\\r}" if k==j else t)
            lines.append(f"Dialogue: 0,{ass_time(start)},{ass_time(max(end,start+.05))},Cap,{' '.join(parts)}")
    for t in texts:
        x, y = int(t.get("x",.5)*w), int(t.get("y",.25)*h)
        size = int(t.get("size",1)*fs*1.1)
        color = t.get("color","FFFFFF")
        lines.append(f"Dialogue: 1,{ass_time(t.get('start',0))},{ass_time(t.get('end',3))},Txt,"
                     f"{{\\pos({x},{y})\\fs{size}\\c&H{color[4:6]}{color[2:4]}{color[0:2]}&"
                     f"\\fad(150,150)}}{esc(t.get('text',''))}")
    open(path,"w").write("\n".join(lines))

def transcribe_words(src):
    global _WHISPER
    with _WHISPER_LOCK:
        if _WHISPER is None:
            from faster_whisper import WhisperModel
            _WHISPER = WhisperModel("tiny", device="cpu", compute_type="int8", cpu_threads=2)
    model = _WHISPER
    segments, _ = model.transcribe(src, word_timestamps=True)
    words = []
    for seg in segments:
        for wd in (seg.words or []):
            words.append({"word":wd.word,"start":wd.start,"end":wd.end})
    return words

# ---------------- Stage 3: auto-cut, highlights, social copy ----------------
FILLERS = {"um","uh","uhh","umm","erm","er","ah","hmm","like","actually",
           "basically","literally","honestly","right","okay","ok","so","well"}
FILLER_PHRASES = [("you","know"),("sort","of"),("kind","of"),("i","mean")]
HOOK_WORDS = {"how","why","secret","free","money","never","always","best","worst",
  "stop","watch","crazy","insane","huge","biggest","first","only","nobody",
  "everyone","mistake","truth","hack","win","won","pull","grail","rare",
  "expensive","cheap","fast","easy","new","viral","shocking","amazing"}
STOP = set("the a an and or but if then so to of in on for with is are was were be "
           "it its this that i you he she we they my your our me him her us them "
           "at by from as do does did have has had will would can could just".split())

def clean_word(w): return re.sub(r"[^a-z0-9$%]", "", w.lower())

def get_words(mid):
    m = media[mid]
    if "words" not in m:
        m["words"] = transcribe_words(m["path"])
    return m["words"]

def detect_silences(path, dur):
    """FFmpeg silencedetect -> [{start,end}] (keeps 0.12s padding each side)."""
    r = subprocess.run(["ffmpeg","-i",path,"-af","silencedetect=noise=-35dB:d=0.35",
                        "-f","null","-"], capture_output=True, text=True)
    starts = [float(x) for x in re.findall(r"silence_start: ([0-9.]+)", r.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([0-9.]+)", r.stderr)]
    out = []
    for i, st in enumerate(starts):
        en = ends[i] if i < len(ends) else dur
        st, en = st + 0.12, en - 0.12
        if en - st >= 0.25:
            out.append({"type":"silence","start":round(st,2),"end":round(en,2),
                        "label":f"Silence {en-st:.1f}s","enabled":True})
    return out

def detect_fillers(words):
    out, i = [], 0
    toks = [clean_word(w["word"]) for w in words]
    while i < len(words):
        pair = tuple(toks[i:i+2])
        if pair in FILLER_PHRASES:
            out.append({"type":"filler","start":round(words[i]["start"],2),
                        "end":round(words[i+1]["end"],2),
                        "label":f'Filler "{" ".join(pair)}"',"enabled":True}); i += 2; continue
        if toks[i] in FILLERS:
            out.append({"type":"filler","start":round(words[i]["start"],2),
                        "end":round(words[i]["end"],2),
                        "label":f'Filler "{toks[i]}"',"enabled":True})
        i += 1
    return out

def merge_cuts(cuts):
    cuts = sorted(cuts, key=lambda c: c["start"]); merged = []
    for c in cuts:
        if merged and c["start"] <= merged[-1]["end"] + 0.05:
            m = merged[-1]
            if c["end"] > m["end"]: m["end"] = c["end"]
            if c["type"] not in m["label"]: m["label"] += " + " + c["label"]
        else:
            merged.append(dict(c))
    for i, c in enumerate(merged): c["id"] = i
    return merged

def find_highlights(words, dur, top=3):
    """Rule-based: sliding windows scored on hook words, numbers, speech pace."""
    if not words: return []
    win = min(45.0, max(12.0, dur * 0.5)) if dur > 20 else dur
    cands = []
    t = 0.0
    while t < dur:
        seg = [w for w in words if t <= w["start"] < t + win]
        if seg:
            toks = [clean_word(w["word"]) for w in seg]
            hooks = [x for x in toks if x in HOOK_WORDS]
            nums = [x for x in toks if any(ch.isdigit() for ch in x) or "$" in x]
            pace = len(seg) / win
            score = len(hooks)*3 + len(nums)*4 + min(pace,3)*2 + len(seg)*0.05
            cands.append({"start":round(seg[0]["start"],2),
                          "end":round(min(dur, seg[-1]["end"]+0.3),2),
                          "score":round(score,1),
                          "hook":" ".join(w["word"].strip() for w in seg[:8]),
                          "reason":(f"{len(hooks)} hook words, {len(nums)} numbers, "
                                    f"{pace:.1f} words/sec")})
        t += max(3.0, win/3)
    cands.sort(key=lambda c: -c["score"]); picked = []
    for c in cands:
        if all(c["end"] <= p["start"] or c["start"] >= p["end"] for p in picked):
            picked.append(c)
        if len(picked) >= top: break
    return sorted(picked, key=lambda c: c["start"])

def social_copy(words, platform="tiktok", topic=""):
    text = " ".join(w["word"].strip() for w in words)
    toks = [clean_word(w["word"]) for w in words]
    keys = [k for k,_ in Counter(t for t in toks
            if len(t) > 3 and t not in STOP and t not in FILLERS).most_common(6)]
    subject = topic.strip() or (" ".join(keys[:3]).title() if keys else "This")
    hook = next((w["word"].strip() for w in words
                 if clean_word(w["word"]) in HOOK_WORDS), "")
    titles = [f"{subject} — watch till the end 👀",
              f"Nobody talks about this: {subject}",
              f"I tried {subject} so you don't have to",
              f"{subject} in 30 seconds ⏱️"]
    if hook: titles.insert(0, f"{hook.title()} — {subject} 🔥")
    base_tags = ["#fyp","#viral","#creator","#clipit"]
    plat_tags = {"tiktok":["#tiktokmademebuyit","#foryou"],
                 "reels":["#reels","#instagramreels"],
                 "shorts":["#shorts","#youtubeshorts"],
                 "youtube":["#youtube","#subscribe"],
                 "square":["#reels","#fyp"]}.get(platform, [])
    tags = base_tags + plat_tags + ["#"+k for k in keys[:5]]
    caption = (f"{titles[0]}\n\n{text[:180].strip()}"
               f"{'…' if len(text)>180 else ''}\n\nFollow for more 👇")
    return {"titles":titles, "caption":caption, "hashtags":tags,
            "keywords":keys, "transcript":text}


# ---------------- Stage 5A: background removal (free, local) ----------------
_seg_sess = None
_seg_lock = threading.Lock()

def _download(url, dest):
    import urllib.request, ssl
    ctx = ssl.create_default_context(
        cafile=os.environ.get("SSL_CERT_FILE") or None)
    req = urllib.request.Request(url, headers={"User-Agent": "ClipiT/5"})
    tmp = dest + ".part"
    with urllib.request.urlopen(req, timeout=600, context=ctx) as r, \
            open(tmp, "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk: break
            f.write(chunk)
    os.replace(tmp, dest)

def seg_session():
    """Lazy onnxruntime session for u2net_human_seg; auto-downloads the
    168MB model on first use (free, from rembg's GitHub release)."""
    global _seg_sess
    with _seg_lock:
        if _seg_sess is None:
            if not os.path.exists(SEG_MODEL):
                _download(SEG_URL, SEG_MODEL)
            import onnxruntime as ort
            so = ort.SessionOptions()
            so.intra_op_num_threads = max(1, (os.cpu_count() or 2))
            _seg_sess = ort.InferenceSession(
                SEG_MODEL, sess_options=so,
                providers=["CPUExecutionProvider"])
        return _seg_sess

def segment_alpha(frame_bgr):
    """Person alpha matte (float32 HxW, 0..1) for a BGR frame.
    Measured ~1.4s/frame on this 1.5-CPU box at the model's fixed 320x320."""
    import cv2, numpy as np
    sess = seg_session()
    im = cv2.resize(cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB), (320, 320))
    im = im.astype(np.float32) / 255.0
    im = (im - np.array([.485, .456, .406])) / np.array([.229, .224, .225])
    y = sess.run(None, {sess.get_inputs()[0].name:
                        im.transpose(2, 0, 1)[None].astype(np.float32)})[0][0, 0]
    y = (y - y.min()) / (y.max() - y.min() + 1e-8)
    a = cv2.resize(y.astype(np.float32),
                   (frame_bgr.shape[1], frame_bgr.shape[0]))
    a = np.clip((a - 0.06) / 0.88, 0, 1)          # clean background haze
    return cv2.GaussianBlur(a, (0, 0), 1.2)        # feather edges

def cover_crop(frame, w, h, cx=0.5, cy=0.5):
    """Scale-to-fill + crop centered on (cx, cy) fractions -> exactly w x h."""
    import cv2
    sh, sw = frame.shape[:2]
    sf = max(w / sw, h / sh)
    nw, nh = max(w, int(round(sw * sf))), max(h, int(round(sh * sf)))
    fr = cv2.resize(frame, (nw, nh))
    x = int(min(max(cx * nw - w / 2, 0), nw - w))
    y = int(min(max(cy * nh - h / 2, 0), nh - h))
    return fr[y:y + h, x:x + w]

def _interp_pts(pts, t):
    if not pts: return 0.5, 0.5
    if t <= pts[0][0]: return pts[0][1], pts[0][2]
    for i in range(len(pts) - 1):
        t0, x0, y0 = pts[i]; t1, x1, y1 = pts[i + 1]
        if t <= t1:
            f = 0 if t1 == t0 else (t - t0) / (t1 - t0)
            return x0 + f * (x1 - x0), y0 + f * (y1 - y0)
    return pts[-1][1], pts[-1][2]

def _hex_bgr(hexcolor):
    c = str(hexcolor or "#00e5ff").lstrip("#")
    if len(c) != 6: c = "00e5ff"
    return (int(c[4:6], 16), int(c[2:4], 16), int(c[0:2], 16))  # B,G,R

class _SeqReader:
    """Sequential frame reader for monotonic timestamps (no costly seeks)."""
    def __init__(self, path, start=0.0, loop=False):
        import cv2
        self.cv2 = cv2; self.path = path; self.loop = loop
        self.cap = cv2.VideoCapture(path)
        self.fps = self.cap.get(cv2.CAP_PROP_FPS) or 30
        if start: self.cap.set(cv2.CAP_PROP_POS_MSEC, start * 1000)
        ok, fr = self.cap.read()
        self.frame = fr if ok else None
        self.t = float(start)
    def at(self, t):
        while self.frame is not None and self.t + 1.0 / self.fps <= t:
            ok, fr = self.cap.read()
            if not ok:
                if self.loop:
                    self.cap.set(self.cv2.CAP_PROP_POS_MSEC, 0)
                    ok, fr = self.cap.read()
                    if not ok: break
                    self.t = t  # looped: this frame is 'now'
                    self.frame = fr
                    break
                break
            self.frame = fr; self.t += 1.0 / self.fps
        return self.frame
    def release(self): self.cap.release()

def bg_cache_key(clip, path, w, h, face_reframe):
    bg = clip.get("bg") or {}
    sig = {"v": 2, "media": os.path.basename(path),
           "mtime": int(os.path.getmtime(path)) if os.path.exists(path) else 0,
           "start": clip["start"], "end": clip["end"],
           "speed": clip.get("speed", 1), "effect": clip.get("effect", "none"),
           "cuts": [[x["start"], x["end"]] for x in clip.get("_cuts", [])],
           "w": w, "h": h, "face": bool(face_reframe),
           "bg": {k: bg.get(k) for k in
                  ("mode", "color", "file", "quality")}}
    return hashlib.sha1(json.dumps(sig, sort_keys=True).encode()).hexdigest()[:16]

def bg_composite_clip(clip, path, w, h, dur_out, face_reframe, progress=None):
    """Render one clip with its background replaced -> cached silent MP4 at
    exactly w x h / 30fps / dur_out, honoring trim, auto-cuts, speed and
    slow-mo warp. Segmentation runs on keyframes (quality: draft 6fps,
    standard 10fps, best every frame) with alpha interpolated between them,
    because u2net_human_seg costs ~1.4s/frame on this CPU. Returns
    (path, info). Cached per media+trim+bg spec, so re-exports are instant."""
    import cv2, numpy as np
    bg = clip.get("bg") or {}
    mode = bg.get("mode", "color")
    seg_fps = {"draft": 6, "standard": 10, "best": 30}.get(
        bg.get("quality", "standard"), 10)
    key = bg_cache_key(clip, path, w, h, face_reframe)
    out = os.path.join(CACHE_DIR, f"bg_{key}.mp4")
    if os.path.exists(out) and probe(out)[0] > 0.1:
        return out, {"cached": True, "mode": mode, "seg_fps": seg_fps}
    t_begin = time.time()
    # composite at <=1280px long edge (segmentation is 320px anyway; the
    # final render lanczos-upscales) — ~2.3x cheaper composite+encode
    _sf = min(1.0, 1280 / max(w, h))
    cw, ch = int(w * _sf) // 2 * 2, int(h * _sf) // 2 * 2
    # source-time mapping: inverse of render()'s map_t (cuts + warp + speed)
    segs, cur = [], clip["start"]
    for x in sorted(clip.get("_cuts", []), key=lambda c: c["start"]):
        s, e = max(x["start"], clip["start"]), min(x["end"], clip["end"])
        if s > cur: segs.append((cur, s))
        cur = max(cur, e)
    if cur < clip["end"]: segs.append((cur, clip["end"]))
    if not segs: segs = [(clip["start"], clip["end"])]
    a_w, mid, sig = clip.get("_warp", (0, 0, 1)); sp = clip.get("speed", 1)
    def src_t(t_out):
        warped = t_out * sp
        if a_w:
            lo, hi = 0.0, warped + 2 * a_w + 1
            for _ in range(28):
                u = (lo + hi) / 2
                if u + a_w * (math.tanh((u - mid) / sig) + 1) < warped: lo = u
                else: hi = u
            u = (lo + hi) / 2
        else:
            u = warped
        for s, e in segs:
            if u <= e - s: return s + u
            u -= e - s
        return segs[-1][1] - 0.01
    face_pts = []
    if face_reframe:
        face_pts, _, _ = face_track(path, clip["start"], clip["end"])
    # background source
    bg_img = bg_reader = None
    if mode == "image" and bg.get("file"):
        img = cv2.imread(os.path.join(UP, os.path.basename(bg["file"])))
        if img is not None: bg_img = cover_crop(img, cw, ch)
        else: mode = "color"
    elif mode == "video" and bg.get("file"):
        bg_reader = _SeqReader(os.path.join(UP, os.path.basename(bg["file"])),
                               loop=True)
        if bg_reader.frame is None: mode, bg_reader = "color", None
    solid = np.zeros((ch, cw, 3), np.uint8)
    solid[:] = _hex_bgr(bg.get("color"))
    src = _SeqReader(path, clip["start"])
    if src.frame is None:
        raise RuntimeError("could not read clip frames for background removal")
    n_frames = max(1, int(round(dur_out * 30)))
    step = max(1, int(round(30 / seg_fps)))
    tmp = out + ".tmp.mp4"
    enc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
         "-s", f"{cw}x{ch}", "-r", "30", "-i", "-", "-an", "-c:v", "libx264",
         "-crf", "19", "-preset", "ultrafast", "-pix_fmt", "yuv420p", tmp],
        stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    seg_count = 0
    try:
        idx = 0; alpha_start = None; crop_cache = {}
        def cropped(i):
            if i not in crop_cache:
                t_out = i / 30.0; st = src_t(t_out)
                fr = src.at(st)
                cx, cy = _interp_pts(face_pts, st)
                crop_cache.clear()
                crop_cache[i] = cover_crop(fr, cw, ch, cx, cy)
            return crop_cache[i]
        while idx < n_frames:
            chunk_end = min(n_frames, idx + step)
            fg0 = cropped(idx)
            if alpha_start is None:
                alpha_start = segment_alpha(fg0); seg_count += 1
            if chunk_end < n_frames:
                alpha_end = segment_alpha(cropped(chunk_end)); seg_count += 1
            else:
                alpha_end = alpha_start
            for i in range(idx, chunk_end):
                fg = cropped(i)
                f = (i - idx) / step
                alpha = alpha_start if f == 0 else \
                    alpha_start * (1 - f) + alpha_end * f
                if mode == "blur":
                    small = cv2.resize(fg, (max(2, cw // 8), max(2, ch // 8)))
                    bgfr = cv2.resize(cv2.GaussianBlur(small, (0, 0), 6),
                                      (cw, ch))
                elif mode == "image":
                    bgfr = bg_img
                elif mode == "video":
                    bfr = bg_reader.at(i / 30.0)
                    bgfr = cover_crop(bfr, cw, ch) if bfr is not None else solid
                else:
                    bgfr = solid
                a3 = alpha[:, :, None].astype(np.float32)
                comp = (fg.astype(np.float32) * a3 +
                        bgfr.astype(np.float32) * (1 - a3)).astype(np.uint8)
                enc.stdin.write(comp.tobytes())
            alpha_start = alpha_end; idx = chunk_end
            if progress:
                progress(min(1.0, idx / n_frames))
    finally:
        src.release()
        if bg_reader: bg_reader.release()
        try: enc.stdin.close()
        except Exception: pass
        enc.wait(timeout=300)
    if enc.returncode != 0 or not os.path.exists(tmp):
        raise RuntimeError("background-removal encode failed")
    os.replace(tmp, out)
    return out, {"cached": False, "mode": mode, "seg_fps": seg_fps,
                 "seg_frames": seg_count, "frames": n_frames, "comp": [cw, ch],
                 "seconds": round(time.time() - t_begin, 1)}

def bg_preview_frame(path, t, bg, w, h, face_reframe=False):
    """One composited frame (for the UI preview button). Returns jpg path."""
    import cv2, numpy as np
    _sf = min(1.0, 960 / max(w, h))
    w, h = int(w * _sf) // 2 * 2, int(h * _sf) // 2 * 2
    cap = cv2.VideoCapture(path)
    cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, t) * 1000)
    ok, fr = cap.read(); cap.release()
    if not ok: raise RuntimeError("could not read frame")
    cx, cy = 0.5, 0.5
    if face_reframe:
        pts, _, _ = face_track(path, max(0.0, t - 0.5), t + 0.5)
        cx, cy = _interp_pts(pts, t)
    fg = cover_crop(fr, w, h, cx, cy)
    alpha = segment_alpha(fg)
    mode = (bg or {}).get("mode", "color")
    if mode == "blur":
        small = cv2.resize(fg, (max(2, w // 8), max(2, h // 8)))
        bgfr = cv2.resize(cv2.GaussianBlur(small, (0, 0), 6), (w, h))
    elif mode in ("image", "video") and (bg or {}).get("file"):
        p = os.path.join(UP, os.path.basename(bg["file"]))
        img = cv2.imread(p)
        if img is None:  # video bg: grab its first frame
            c2 = cv2.VideoCapture(p); ok2, img = c2.read(); c2.release()
            if not ok2: img = None
        bgfr = cover_crop(img, w, h) if img is not None else None
        if bgfr is None: mode = "color"
    if mode == "color" or 'bgfr' not in dir():
        bgfr = np.zeros((h, w, 3), np.uint8); bgfr[:] = _hex_bgr((bg or {}).get("color"))
    a3 = alpha[:, :, None].astype(np.float32)
    comp = (fg.astype(np.float32) * a3 +
            bgfr.astype(np.float32) * (1 - a3)).astype(np.uint8)
    name = "bgprev_" + uuid.uuid4().hex[:10] + ".jpg"
    cv2.imwrite(os.path.join(OUT, name),
                comp)
    return name

# ---------------- Stage 5A: text-to-speech (free) ----------------
def _tts_edge(text, voice, rate_pct, dest):
    """edge-tts (Microsoft Edge voices, free, no key). Needs network; raises
    on failure so the caller can fall back to offline Piper."""
    import asyncio, ssl
    import edge_tts, edge_tts.communicate as ec
    if os.environ.get("SSL_CERT_FILE"):
        ec.SSL_CTX = ssl.create_default_context(
            cafile=os.environ["SSL_CERT_FILE"])
    proxy = (os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY")
             or None)
    async def go():
        await edge_tts.Communicate(
            text, voice, rate=f"{int(rate_pct):+d}%", proxy=proxy).save(dest)
    asyncio.run(asyncio.wait_for(go(), timeout=25))
    if not os.path.exists(dest) or os.path.getsize(dest) < 1000:
        raise RuntimeError("edge-tts returned no audio")

def _tts_piper(text, voice_key, rate_pct, dest):
    """Piper neural TTS, fully offline/free. Voice (~61MB) auto-downloads
    from rhasspy/piper-voices on first use."""
    import wave
    spec = TTS_VOICES[voice_key]
    model = os.path.join(PIPER_DIR, spec["piper"] + ".onnx")
    if not os.path.exists(model):
        _download(PIPER_URL + spec["piper_path"] + spec["piper"] + ".onnx",
                  model)
        _download(PIPER_URL + spec["piper_path"] + spec["piper"] +
                  ".onnx.json", model + ".json")
    from piper import PiperVoice
    from piper.config import SynthesisConfig
    v = PiperVoice.load(model)
    length = 1.0 / max(0.5, 1 + rate_pct / 100.0)
    with wave.open(dest, "wb") as wf:
        v.synthesize_wav(text, wf,
                         syn_config=SynthesisConfig(length_scale=length))

def resolve_audio_track(track):
    """'upload:<name>' or bare filename in uploads/ -> path or None."""
    if not track: return None
    name = os.path.basename(str(track)[7:] if str(track).startswith("upload:")
                            else str(track))
    p = os.path.join(UP, name)
    return p if os.path.exists(p) else None

def _render_inner(job_id, proj):
    try:
        clips = proj["clips"]; w,h = PLATFORMS.get(proj.get("platform","tiktok"),(1080,1920))
        quality = proj.get("quality","fast")  # fast=720p ultrafast (default, Micro-friendly)
        if quality == "fast": w,h = (w*2//3//2*2, h*2//3//2*2)
        trans = TRANSITIONS.get(proj.get("transition","cut")); tdur = float(proj.get("transition_dur",0.5))
        adj = proj.get("adjust",{})
        eq = f"eq=brightness={adj.get('brightness',0)}:contrast={adj.get('contrast',1)}:saturation={adj.get('saturation',1)}"
        filt = FILTERS.get(proj.get("filter","none"),"")
        # timeline mapping + captions
        words = []; offset = 0.0; durations = []; clip_offsets = []; face_info = []
        for c in clips:
            cuts = [x for x in c.get("cuts",[]) if x.get("enabled",True)
                    and x["end"] > c["start"] and x["start"] < c["end"]]
            c["_cuts"] = cuts
            cut_total = sum(min(x["end"],c["end"])-max(x["start"],c["start"]) for x in cuts)
            pre = c["end"]-c["start"]-cut_total
            warp_a = 0.35*pre if c.get("effect") == "slowramp" else 0.0
            c["_warp"] = (warp_a, pre/2, max(pre/6, 0.1))
            dur = (pre + 2*warp_a)/c.get("speed",1); durations.append(dur)
            clip_offsets.append(offset)
            def map_t(t, c=c, cuts=cuts):
                removed = sum(min(x["end"],t)-max(x["start"],c["start"])
                              for x in cuts if x["start"] < t)
                local = t-c["start"]-removed
                a, mid, sig = c.get("_warp", (0, 0, 1))
                if a: local += a*(math.tanh((local-mid)/sig)+1)
                return local/c.get("speed",1)
            if proj.get("captions"):
                jobs[job_id] = {"status":"Transcribing (Whisper, free/local)…"}
                for wd in get_words(c["media"]):
                    if c["start"] <= wd["start"] < c["end"] and not any(
                            x["start"] <= wd["start"] < x["end"] for x in cuts):
                        words.append({"word":wd["word"],
                            "start":offset+map_t(wd["start"]),
                            "end":offset+max(map_t(wd["end"]),map_t(wd["start"])+0.05)})
            offset += dur - (tdur if trans and c is not clips[-1] else 0)
        ass = os.path.join(OUT, job_id+".ass")
        build_ass(words, proj.get("texts",[]), ass, w, h, proj.get("caption_style","hormozi"))
        # ---- Stage 5A background removal pre-pass (cached composites) ----
        warnings, bg_info = [], []
        for i, c in enumerate(clips):
            c["_bg_path"] = None
            if (c.get("bg") or {}).get("enabled"):
                jobs[job_id] = {"status":
                    f"Removing background clip {i+1} (AI, free)…"}
                try:
                    p, info = bg_composite_clip(
                        c, media[c["media"]]["path"], w, h, durations[i],
                        proj.get("face_reframe"),
                        progress=lambda f, i=i: jobs.__setitem__(job_id,
                            {"status": f"Removing background clip {i+1} "
                                       f"(AI, free)… {int(f*100)}%"}))
                    c["_bg_path"] = p; bg_info.append(info)
                except Exception as e:
                    warnings.append(f"Background removal failed on clip "
                                    f"{i+1} ({e}); exported without it.")
                    bg_info.append({"error": str(e)})
        jobs[job_id] = {"status":"Rendering (FFmpeg)…"}
        inputs, fc = [], []
        for i,c in enumerate(clips):
            aud_idx = sum(1 for x in inputs if x == "-i")
            inputs += ["-i", media[c["media"]]["path"]]
            vid_idx = aud_idx
            if c.get("_bg_path"):
                vid_idx = sum(1 for x in inputs if x == "-i")
                inputs += ["-i", c["_bg_path"]]
            sp = c.get("speed",1)
            sel = ""
            if c.get("_cuts"):
                expr = "+".join(f"between(t,{max(x['start'],c['start'])-c['start']:.3f},"
                                f"{min(x['end'],c['end'])-c['start']:.3f})" for x in c["_cuts"])
                sel = f"select='not({expr})',setpts=N/FRAME_RATE/TB,"
            warp = ""
            a, mid, sig = c.get("_warp", (0, 0, 1))
            if a: warp = f"setpts='(T+{a:.3f}*(tanh((T-{mid:.3f})/{sig:.3f})+1))/TB',"
            if c.get("_bg_path"):
                # composite already trimmed/cut/warped/cropped to w x h
                chain = (f"[{vid_idx}:v]trim=0:{durations[i]:.3f},"
                         f"setpts=(PTS-STARTPTS),"
                         f"scale={w}:{h}:flags=fast_bilinear,fps=30")
            else:
                if proj.get("face_reframe"):
                    jobs[job_id] = {"status": "Tracking face (YuNet, free)…"}
                    crop_frag, finfo = face_crop(c, media[c["media"]]["path"], w, h)
                    face_info.append(finfo)
                else:
                    crop_frag = f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=fast_bilinear,crop={w}:{h}"
                chain = (f"[{vid_idx}:v]trim={c['start']}:{c['end']},setpts=(PTS-STARTPTS),{sel}"
                         f"{warp}setpts=PTS/{sp},{crop_frag},fps=30")
            if filt: chain += ","+filt
            chain += f",{eq},format=yuv420p[v{i}]"; fc.append(chain)
            if media[c["media"]]["audio"]:
                asel = ""
                if c.get("_cuts"):
                    expr = "+".join(f"between(t,{max(x['start'],c['start'])-c['start']:.3f},"
                                    f"{min(x['end'],c['end'])-c['start']:.3f})" for x in c["_cuts"])
                    asel = f"aselect='not({expr})',asetpts=N/SR/TB,"
                awarp = ""
                if a: awarp = (f"asetpts='(T+{a/sp:.3f}*(tanh((T-{mid/sp:.3f})/"
                               f"{sig/sp:.3f})+1))/TB',aresample=48000:async=1,")
                fc.append(f"[{aud_idx}:a]atrim={c['start']}:{c['end']},asetpts=PTS-STARTPTS,"
                          f"{asel}atempo={sp},{awarp}aresample=48000[a{i}]")
            else:
                fc.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{durations[i]}[a{i}]")
        if len(clips) == 1:
            fc.append("[v0]null[vout]"); fc.append("[a0]anull[aout]")
        elif trans:
            vprev, aprev, off = "v0","a0",durations[0]-tdur
            for i in range(1,len(clips)):
                fc.append(f"[{vprev}][v{i}]xfade=transition={trans}:duration={tdur}:offset={off:.3f}[vx{i}]")
                fc.append(f"[{aprev}][a{i}]acrossfade=d={tdur}[ax{i}]")
                vprev, aprev = f"vx{i}", f"ax{i}"; off += durations[i]-tdur
            fc.append(f"[{vprev}]null[vout]"); fc.append(f"[{aprev}]anull[aout]")
        else:
            fc.append("".join(f"[v{i}][a{i}]" for i in range(len(clips))) +
                      f"concat=n={len(clips)}:v=1:a=1[vout][aout]")
        total = sum(durations) - (tdur*(len(clips)-1) if trans and len(clips) > 1 else 0)
        # ---- Stage 4 effects pack (zoom punch / shake / flash / glitch) ----
        vcur = "vout"
        zoom_terms, shake_terms = [], []
        for i, c in enumerate(clips):
            eff, t0 = c.get("effect", "none"), clip_offsets[i]
            t1 = t0 + durations[i]
            if eff == "zoom":
                zoom_terms.append(f"0.38*exp(-pow((t-{t0:.2f})/0.16,2))")
                zoom_terms.append(f"0.38*exp(-pow((t-{t0+durations[i]/2:.2f})/0.16,2))")
            elif eff == "shake":
                shake_terms.append((t0, t1))
            elif eff == "flash":
                fc.append(f"[{vcur}]drawbox=x=0:y=0:w=iw:h=ih:color=white@0.85:t=fill:"
                          f"enable='between(t,{t0:.2f},{t0+0.12:.2f})+"
                          f"between(t,{t0+0.28:.2f},{t0+0.36:.2f})'[vfx{i}]")
                vcur = f"vfx{i}"
            elif eff == "glitch":
                en = f"between(t,{t0:.2f},{t1:.2f})*lt(mod(t,0.7),0.14)"
                fc.append(f"[{vcur}]rgbashift=rh=10:bh=-10:enable='{en}',"
                          f"noise=alls=16:allf=t+u:enable='{en}'[vfx{i}]")
                vcur = f"vfx{i}"
        if zoom_terms or shake_terms:
            z = "1+" + "+".join(zoom_terms) if zoom_terms else "1.06"
            sx = "+".join(f"16*sin(71*t)*between(t,{a:.2f},{b:.2f})" for a, b in shake_terms) or "0"
            sy = "+".join(f"12*cos(83*t)*between(t,{a:.2f},{b:.2f})" for a, b in shake_terms) or "0"
            fc.append(f"[{vcur}]scale=w='iw*({z})':h='ih*({z})':eval=frame,"
                      f"crop={w}:{h}:x='(in_w-{w})/2+({sx})':y='(in_h-{h})/2+({sy})'[vzs]")
            vcur = "vzs"
        # ---- Stage 4 stickers ----
        for si, st in enumerate(proj.get("stickers", [])):
            name = os.path.basename(st.get("name", ""))
            path = os.path.join(STK_DIR, name)
            if not os.path.exists(path): continue
            idx = len(inputs) // 2 if False else None
            in_idx = sum(1 for x in inputs if x == "-i")
            if name.endswith(".gif"): inputs += ["-ignore_loop", "0", "-t", f"{total+1:.2f}"]
            else: inputs += ["-loop", "1", "-framerate", "30", "-t", f"{total+1:.2f}"]
            inputs += ["-i", path]
            s0 = float(st.get("start", 0)); s1 = float(st.get("end", s0 + 3))
            px = max(40, int(float(st.get("size", 0.3)) * w))
            fc.append(f"[{in_idx}:v]scale={px}:-1,format=rgba,fps=30,"
                      f"setpts=PTS+{s0:.2f}/TB,"
                      f"fade=t=in:st={s0:.2f}:d=0.2:alpha=1,"
                      f"fade=t=out:st={max(s0, s1-0.2):.2f}:d=0.2:alpha=1[stk{si}]")
            fc.append(f"[{vcur}][stk{si}]overlay=x='W*{float(st.get('x',0.5)):.3f}-w/2':"
                      f"y='H*{float(st.get('y',0.3)):.3f}-h/2':"
                      f"enable='between(t,{s0:.2f},{s1:.2f})':shortest=1[vstk{si}]")
            vcur = f"vstk{si}"
        fc.append(f"[{vcur}]ass={ass}[vfinal]")
        # ---- Stage 5A voiceover + original-audio control ----
        orig_vol = 0.0 if proj.get("mute_original") else \
            float(proj.get("original_volume", 1.0))
        fc.append(f"[aout]volume={orig_vol:.3f},aresample=48000[abase]")
        voice_label = "abase"
        vo_list = proj.get("voiceovers") or \
            ([proj["voiceover"]] if proj.get("voiceover") else [])
        vo_labels = []
        for vi, vo in enumerate(vo_list):
            vpath = resolve_audio_track(vo.get("track"))
            start = max(0.0, float(vo.get("start", 0)))
            if not vpath or start >= total:
                warnings.append(f"Voiceover {vi+1} skipped "
                                f"({'missing file' if not vpath else 'starts after video ends'}).")
                continue
            in_idx = sum(1 for x in inputs if x == "-i")
            inputs += ["-i", vpath]
            fc.append(f"[{in_idx}:a]atrim=0:{total-start:.3f},"
                      f"asetpts=PTS-STARTPTS,aresample=48000,"
                      f"volume={float(vo.get('volume', 1.0)):.3f},"
                      f"adelay={int(start*1000)}|{int(start*1000)},"
                      f"apad=whole_dur={total:.3f},atrim=0:{total:.3f}[vo{vi}]")
            vo_labels.append(f"vo{vi}")
        if vo_labels:
            fc.append("[abase]" + "".join(f"[{x}]" for x in vo_labels) +
                      f"amix=inputs={1+len(vo_labels)}:duration=first:"
                      f"normalize=0[voicemix]")
            voice_label = "voicemix"
        # ---- Stage 4 music + ducking (sidechain = original + voiceover) ----
        acur = voice_label; mus = proj.get("music") or {}
        mpath = None
        if mus.get("track"):
            if str(mus["track"]).startswith("upload:"):
                cand = os.path.join(UP, os.path.basename(str(mus["track"])[7:]))
            else:
                cand = os.path.join(MUS_DIR, os.path.basename(str(mus["track"])))
            if os.path.exists(cand): mpath = cand
        if mpath:
            in_idx = sum(1 for x in inputs if x == "-i")
            inputs += ["-stream_loop", "-1", "-i", mpath]
            vol = float(mus.get("volume", 0.3))
            fin = float(mus.get("fade_in", 0.5)); fout = float(mus.get("fade_out", 1.0))
            fc.append(f"[{in_idx}:a]atrim=0:{total:.2f},asetpts=PTS-STARTPTS,"
                      f"volume={vol},afade=t=in:st=0:d={fin},"
                      f"afade=t=out:st={max(0,total-fout):.2f}:d={fout},"
                      f"aresample=48000[music]")
            duck = mus.get("duck", True) and \
                (not vo_labels or proj.get("duck_music_under_vo", True))
            if duck:
                fc.append(f"[{voice_label}]asplit=2[voice][sc]")
                fc.append("[music][sc]sidechaincompress=threshold=0.03:ratio=8:"
                          "attack=20:release=300[ducked]")
                fc.append("[voice][ducked]amix=inputs=2:duration=first:"
                          "normalize=0[afinal]")
            else:
                fc.append(f"[{voice_label}][music]amix=inputs=2:duration=first:"
                          "normalize=0[afinal]")
            acur = "afinal"
        if vo_labels or mpath:  # keep summed mixes from clipping
            fc.append(f"[{acur}]alimiter=limit=0.95[alimited]")
            acur = "alimited"
        out_name = job_id+".mp4"; out = os.path.join(OUT,out_name)
        crf = "26" if quality=="fast" else "23"
        maxrate = "6M" if quality=="fast" else "10M"
        cmd = ["ffmpeg","-y","-threads","2","-filter_threads","1",*inputs,
               "-filter_complex",";".join(fc),
               "-map","[vfinal]","-map",f"[{acur}]","-c:v","libx264","-crf",crf,
               "-preset","ultrafast","-x264-params","threads=2:lookahead-threads=1","-maxrate",maxrate,"-bufsize",maxrate,
               "-c:a","aac","-b:a","128k","-color_range","tv",
               "-colorspace","bt709","-t",f"{total+0.1:.2f}",
               "-progress","pipe:1","-nostats",
               "-movflags","+faststart",out]
        t0=time.time(); err=[]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        def _drain():
            for line in proc.stderr: err.append(line)
        threading.Thread(target=_drain,daemon=True).start()
        for line in proc.stdout:
            if line.startswith("out_time_ms=") and total>0:
                try:
                    pct=min(99,int(int(line.split("=")[1])/1e6/total*100))
                    jobs[job_id]={"status":f"Rendering (FFmpeg)… {pct}% · {int(time.time()-t0)}s","progress":pct}
                except Exception: pass
        proc.wait(timeout=1800)
        if proc.returncode != 0:
            jobs[job_id] = {"status":"Render failed","error":"".join(err)[-800:]}; return
        dur,_ = probe(out)
        jobs[job_id] = {"status":"Done ✅","done":True,"file":out_name,
                        "duration":round(dur,2),"words":len(words),
                        "face":face_info,"bg":bg_info,
                        "voiceovers":len(vo_labels),"warnings":warnings}
    except Exception as e:
        jobs[job_id] = {"status":f"Error: {e}","error":str(e)}

def render(job_id, proj):
    if not RENDER_LOCK.acquire(blocking=False):
        jobs[job_id]={"status":"Queued — another render is running…"}
        RENDER_LOCK.acquire()
    try: _render_inner(job_id, proj)
    finally: RENDER_LOCK.release()

@app.route("/health")
def health(): return jsonify({"ok":True,"app":"ClipiT full"})

@app.route("/")
def index():
    path = os.path.join(BASE,"editor.html")
    return open(path).read() if os.path.exists(path) else HTML

@app.route("/upload", methods=["POST"])
def upload():
    f = request.files["video"]; mid = uuid.uuid4().hex[:12]
    path = os.path.join(UP, mid+os.path.splitext(f.filename)[1]); f.save(path)
    dur, audio = probe(path); vw, vh = probe_dims(path)
    media[mid] = {"path":path,"duration":dur,"audio":audio,"name":f.filename,
                  "width":vw,"height":vh}
    return jsonify({"media":mid,"duration":dur,"name":f.filename,
                    "width":vw,"height":vh})

@app.route("/media/<mid>")
def serve_media(mid):
    m = media.get(mid)
    return send_from_directory(UP, os.path.basename(m["path"])) if m else ("not found",404)

@app.route("/render", methods=["POST"])
def do_render():
    proj = request.get_json(force=True); job_id = uuid.uuid4().hex[:12]
    jobs[job_id] = {"status":"Queued…"}
    threading.Thread(target=render,args=(job_id,proj),daemon=True).start()
    return jsonify({"job":job_id})

@app.route("/status/<job_id>")
def status(job_id): return jsonify(jobs.get(job_id,{"status":"unknown","error":"no job"}))


@app.route("/analyze", methods=["POST"])
def analyze():
    mid = (request.get_json(force=True) or {}).get("media")
    if mid not in media: return jsonify({"error":"unknown media"}), 404
    m = media[mid]; words = get_words(mid)
    cuts = merge_cuts(detect_silences(m["path"], m["duration"]) + detect_fillers(words))
    saved = round(sum(c["end"]-c["start"] for c in cuts), 1)
    return jsonify({"cuts":cuts, "saved_seconds":saved, "words":len(words),
                    "highlights":find_highlights(words, m["duration"]),
                    "transcript":" ".join(w["word"].strip() for w in words)})

@app.route("/social", methods=["POST"])
def social():
    body = request.get_json(force=True) or {}
    mid = body.get("media")
    words = get_words(mid) if mid in media else []
    return jsonify(social_copy(words, body.get("platform","tiktok"),
                               body.get("topic","")))

@app.route("/stickers")
def sticker_list():
    names = sorted(os.listdir(STK_DIR)) if os.path.isdir(STK_DIR) else []
    return jsonify({"stickers":[{"name":n,"url":f"/stickers/{n}"} for n in names]})

@app.route("/stickers/<name>")
def sticker_file(name): return send_from_directory(STK_DIR, os.path.basename(name))

@app.route("/music")
def music_list():
    names = sorted(os.listdir(MUS_DIR)) if os.path.isdir(MUS_DIR) else []
    return jsonify({"music":[{"name":n,"url":f"/music/{n}",
        "label":n.rsplit(".",1)[0].replace("-"," ").title()} for n in names]})

@app.route("/music/<name>")
def music_file(name): return send_from_directory(MUS_DIR, os.path.basename(name))

@app.route("/upload_audio", methods=["POST"])
def upload_audio():
    """Music upload, voiceover upload, or browser-recorded voiceover."""
    f = request.files["audio"]
    ext = os.path.splitext(f.filename or "")[1] or ".webm"
    name = uuid.uuid4().hex[:12] + ext
    path = os.path.join(UP, name); f.save(path)
    dur, _ = probe(path)
    return jsonify({"track":f"upload:{name}","name":f.filename,
                    "duration":round(dur,2),"url":f"/uploads/{name}"})

@app.route("/uploads/<name>")
def uploads_file(name):
    return send_from_directory(UP, os.path.basename(name))

@app.route("/upload_bg", methods=["POST"])
def upload_bg():
    """Background image/video for background removal."""
    f = request.files["bg"]
    ext = os.path.splitext(f.filename or "")[1].lower() or ".png"
    name = "bg_" + uuid.uuid4().hex[:12] + ext
    f.save(os.path.join(UP, name))
    kind = "video" if ext in (".mp4", ".mov", ".webm", ".mkv") else "image"
    return jsonify({"file":name,"kind":kind,"name":f.filename,
                    "url":f"/uploads/{name}"})

@app.route("/bg_preview", methods=["POST"])
def bg_preview():
    body = request.get_json(force=True) or {}
    mid = body.get("media")
    if mid not in media: return jsonify({"error":"unknown media"}), 404
    w, h = PLATFORMS.get(body.get("platform", "tiktok"), (1080, 1920))
    t0 = time.time()
    try:
        name = bg_preview_frame(media[mid]["path"],
                                float(body.get("time", 0)),
                                body.get("bg") or {}, w, h,
                                bool(body.get("face_reframe")))
    except Exception as e:
        return jsonify({"error":str(e)}), 500
    return jsonify({"url":f"/outputs/{name}",
                    "seconds":round(time.time()-t0, 1)})

@app.route("/tts_voices")
def tts_voices():
    return jsonify({"voices":[{"key":k,"label":v["label"]}
                               for k, v in TTS_VOICES.items()]})

@app.route("/tts", methods=["POST"])
def tts():
    """Free TTS: edge-tts first (network), Piper offline fallback.
    Returns a voiceover track usable exactly like a recorded one."""
    body = request.get_json(force=True) or {}
    text = (body.get("text") or "").strip()[:1000]
    if not text: return jsonify({"error":"type some text first"}), 400
    vkey = body.get("voice") if body.get("voice") in TTS_VOICES else "aria"
    rate = max(-50, min(50, float(body.get("rate", 0))))
    uid = uuid.uuid4().hex[:12]; edge_err = None
    mp3 = os.path.join(UP, f"tts_{uid}.mp3")
    try:
        _tts_edge(text, TTS_VOICES[vkey]["edge"], rate, mp3)
        dur, _ = probe(mp3)
        if dur <= 0: raise RuntimeError("edge-tts audio unreadable")
        return jsonify({"track":f"upload:tts_{uid}.mp3",
                        "name":f"TTS ({TTS_VOICES[vkey]['label']})",
                        "duration":round(dur,2),"engine":"edge-tts (free)",
                        "url":f"/uploads/tts_{uid}.mp3"})
    except Exception as e:
        edge_err = str(e)[:200]
    wav = os.path.join(UP, f"tts_{uid}.wav")
    try:
        _tts_piper(text, vkey, rate, wav)
    except Exception as e:
        return jsonify({"error":f"TTS failed. edge-tts: {edge_err}; "
                                f"Piper fallback: {e}"}), 500
    dur, _ = probe(wav)
    return jsonify({"track":f"upload:tts_{uid}.wav",
                    "name":f"TTS ({TTS_VOICES[vkey]['label']})",
                    "duration":round(dur,2),
                    "engine":"Piper (offline, free)",
                    "edge_error":edge_err,
                    "url":f"/uploads/tts_{uid}.wav"})

@app.route("/face_check", methods=["POST"])
def face_check():
    body = request.get_json(force=True) or {}; mid = body.get("media")
    if mid not in media: return jsonify({"error":"unknown media"}), 404
    pts, found, sampled = face_track(media[mid]["path"],
        float(body.get("start",0)), body.get("end"))
    return jsonify({"found":found,"sampled":sampled,"fallback":not pts,
                    "track":[{"t":t,"cx":cx,"cy":cy} for t,cx,cy in pts]})

@app.route("/templates")
def templates(): return jsonify({"templates":TEMPLATES})

@app.route("/assets/<name>")
def assets(name): return send_from_directory(ASSETS, name)

@app.route("/favicon.ico")
def favicon(): return send_from_directory(ASSETS, "favicon.ico")

@app.route("/outputs/<name>")
def outputs(name): return send_from_directory(OUT,name)

HTML = open(os.path.join(BASE,"editor.html")).read() if os.path.exists(os.path.join(BASE,"editor.html")) else "<h1>ClipiT</h1>"

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT",5000)))
