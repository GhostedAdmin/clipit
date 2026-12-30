# ClipiT — public free web version (Stage 5B)

Static site, no build step. Deploy this `site/` folder as-is to Vercel's free
tier (or any static host). Brand: dark `#05050d`, neon cyan `#00e5ff` →
magenta `#ff2ea6`. Tagline: "Free AI video editor · no watermark · your
video, your rules".

## Files

- `index.html` — landing page (hero, features with honest web/full/coming
  badges, how it works, CTA to the editor).
- `editor.html` — on-device editor. All processing runs in the visitor's
  browser via FFmpeg.wasm; nothing is uploaded anywhere.
- `assets/` — logo + favicons (copied from `../assets/`).
- `vercel.json` — clean URLs + cache/security headers. **No COOP/COEP
  headers**: the editor uses the single-thread FFmpeg core, which does not
  need `SharedArrayBuffer`/cross-origin isolation. That's deliberate — it's
  the reliable choice on a free static host.

## Deploy (Vercel free tier)

Option A — dashboard: New Project → import the repo → set **Root Directory**
to `ai-video-editor/site` → Framework Preset "Other" → no build command →
Deploy.

Option B — CLI, from this folder: `npx vercel --prod` (first run asks to log
in / link a project; accept defaults, no build settings).

Any other static host (Netlify, GitHub Pages, Cloudflare Pages) also works —
just serve the folder. HTTPS is required in practice (WASM + file APIs are
fine, but browsers restrict some features on plain HTTP origins other than
localhost).

## How the editor works

- Engine: `@ffmpeg/ffmpeg@0.12.10` + `@ffmpeg/util@0.12.1` +
  `@ffmpeg/core@0.12.6` (single-thread), loaded lazily on first export from
  unpkg, with jsDelivr as automatic fallback. Core JS/WASM are wrapped in
  blob URLs (`toBlobURL`) because browsers refuse cross-origin Workers.
  First export downloads ~30 MB; the browser caches it after that.
- Features on web: upload (tap or drag-drop), trim (sliders + set-from-
  playhead), speed 0.5×–2×, reframe 9:16 (720×1280) / 1:1 (720×720) /
  16:9 (1280×720) / original (≤1280px), 8 filters (ffmpeg `eq`/`hue`/
  `colorbalance`), volume, title text, timed manual caption lines,
  MP4 export (H.264 `veryfast` CRF 23 + AAC 128k, `+faststart`, 30 fps),
  progress bar + engine log + plain-English errors.
- Text/captions are rendered to transparent PNGs on a `<canvas>` and
  composited with ffmpeg `overlay` — the wasm core ships no fonts, so
  `drawtext` would be unreliable. Canvas text also matches the device font.
- Silent clips are probed first so they export with `-an` instead of failing.

## Honest limits

- **Auto captions are NOT in the web version.** Whisper via transformers.js
  was evaluated and deliberately not shipped: another ~40 MB+ model download,
  slow/unreliable transcription on phones, and a real risk of garbage
  captions. The editor ships manual timed caption lines and labels auto
  captions "Full version / coming to web". The full local ClipiT
  (`../app.py`) has Whisper word-by-word captions, silence auto-cut,
  templates, face-aware reframe, stickers/music/effects.
- Background removal: "coming soon" on the landing page — not built yet
  anywhere. Don't advertise it as live.
- File size / length: best under ~2 minutes / ~100 MB. Hard block at
  300 MB. Input + output live in browser memory (wasm MEMFS), so big files
  can crash the tab on phones — the UI warns and errors are caught.
- Speed: single-thread wasm encodes much slower than native ffmpeg
  (roughly realtime to several× slower depending on device/resolution).
  Output is capped at 720p-class resolutions for this reason.
- Browser support: modern Chrome/Edge, Safari 16+, Firefox. Very old
  browsers / in-app webviews (Instagram/TikTok browsers) may fail to load
  the engine — the error message tells users to try Chrome/Edge.
- MOV/HEVC (iPhone default) usually decodes in ffmpeg.wasm, but preview in
  the `<video>` element may not play in Chrome; export can still work.
  MP4 (H.264) is the smoothest path.
- One clip at a time on web (no multi-clip timeline — that's the full
  local version).

## Cost

$0: static hosting on Vercel free tier, engine from public CDNs, zero
server compute, zero storage, no accounts, no analytics.
