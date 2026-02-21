import os, io, uuid, json, time, random, math, queue, threading
from datetime import datetime
from pathlib import Path

from flask import Flask, request, jsonify, send_from_directory, Response, stream_with_context
from flask_cors import CORS
import cv2
import numpy as np
from PIL import Image
from google import genai
from google.genai import types

# ── Config ────────────────────────────────────────────────────────────────────
BASE_DIR   = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, 'uploads')
OUTPUT_DIR = os.path.join(BASE_DIR, 'outputs')
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)

API_KEY = os.environ.get('GOOGLE_API_KEY', '')
client  = genai.Client(api_key=API_KEY)

PROMPT = (
    "Edit this image with all of the following artistic effects applied simultaneously:\n\n"
    "1. DOODLE SCRIBBLES: Add colourful hand-drawn doodles layered across the BACKGROUND "
    "only (walls, floor, surfaces — NOT on the main subject). Include stars, arrows, "
    "wavy lines, zigzags, spirals, circles, random cartoon symbols and squiggles. "
    "Use marker/pen style in red, blue, green, yellow, and black — "
    "like street graffiti on background surfaces.\n\n"
    "2. WHITE AURA / OUTLINE: Detect the main foreground subject (person/object) and draw "
    "a thick bold white glow/outline around their full silhouette — like a white paint "
    "stroke tracing their edges (8-12 px wide, solid white). This makes the subject pop.\n\n"
    "3. PAPER FRAME: Add a worn parchment / aged-paper texture border around the image "
    "edges — yellowed, crinkled, with subtle ink-stain details. Keep the centre fully visible.\n\n"
    "Rules: doodles go BEHIND the subject; white outline wraps AROUND the subject; "
    "the paper frame is at the very edge. Do NOT alter the subject's face, clothing, or details."
)

# ── Flask ─────────────────────────────────────────────────────────────────────
app = Flask(__name__)
CORS(app)

# ── Job store ─────────────────────────────────────────────────────────────────
jobs      = {}
jobs_lock = threading.Lock()

# ── SSE log subscribers ───────────────────────────────────────────────────────
log_subs  = []
log_lock  = threading.Lock()

def log(msg, level='INFO'):
    ts   = datetime.now().strftime('%H:%M:%S')
    print(f'{ts} [{level}] {msg}', flush=True)
    payload = json.dumps({'ts': ts, 'level': level, 'msg': msg})
    with log_lock:
        for q in log_subs[:]:
            try:
                q.put_nowait(payload)
            except Exception:
                log_subs.remove(q)

# ── Static files ──────────────────────────────────────────────────────────────
@app.route('/')
def index():
    return send_from_directory(BASE_DIR, 'index.html')

@app.route('/style.css')
def css():
    return send_from_directory(BASE_DIR, 'style.css')

@app.route('/app.js')
def js():
    return send_from_directory(BASE_DIR, 'app.js')

# ── SSE logs ──────────────────────────────────────────────────────────────────
@app.route('/logs')
def stream_logs():
    q = queue.Queue(maxsize=200)
    with log_lock:
        log_subs.append(q)
    def stream():
        try:
            while True:
                try:
                    yield f'data: {q.get(timeout=25)}\n\n'
                except queue.Empty:
                    yield 'data: {"ping":1}\n\n'
        finally:
            with log_lock:
                if q in log_subs:
                    log_subs.remove(q)
    return Response(stream_with_context(stream()), mimetype='text/event-stream',
                    headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})

# ── Process ───────────────────────────────────────────────────────────────────
@app.route('/process', methods=['POST'])
def process():
    if 'video' not in request.files:
        return jsonify(error='No video'), 400

    f        = request.files['video']
    uid      = str(uuid.uuid4())[:8]
    in_path  = os.path.join(UPLOAD_DIR, f'{uid}_in.mp4')
    out_path = os.path.join(OUTPUT_DIR, f'{uid}_out.mp4')
    f.save(in_path)
    log(f'Saved: {uid}_in.mp4  ({os.path.getsize(in_path)//1024} KB)', 'OK')

    with jobs_lock:
        jobs[uid] = {'status': 'processing', 'progress': 0, 'total': 0, 'error': None}

    def run():
        try:
            process_video(in_path, out_path, uid)
            with jobs_lock:
                jobs[uid]['status'] = 'done'
        except Exception as e:
            import traceback; traceback.print_exc()
            log(f'Job failed: {e}', 'ERROR')
            with jobs_lock:
                jobs[uid]['status'] = 'error'
                jobs[uid]['error']  = str(e)

    threading.Thread(target=run, daemon=True).start()
    return jsonify(job_id=uid)

# ── Status / Download ─────────────────────────────────────────────────────────
@app.route('/status/<jid>')
def status(jid):
    with jobs_lock:
        j = jobs.get(jid)
    if not j:
        return jsonify(error='Not found'), 404
    return jsonify(status=j['status'], progress=j['progress'],
                   total=j['total'], error=j['error'])

@app.route('/download/<jid>')
def download(jid):
    with jobs_lock:
        j = jobs.get(jid)
    if not j or j['status'] != 'done':
        return jsonify(error='Not ready'), 404
    return send_from_directory(OUTPUT_DIR, f'{jid}_out.mp4', mimetype='video/mp4')

# ── Core pipeline ─────────────────────────────────────────────────────────────
def process_video(in_path, out_path, job_id):
    cap = cv2.VideoCapture(in_path)
    if not cap.isOpened():
        raise RuntimeError('Cannot open video')

    fps    = cap.get(cv2.CAP_PROP_FPS) or 24
    width  = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total  = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    max_f  = min(int(fps), total)

    log(f'Video: {total} frames | {fps:.1f} fps | {width}x{height}', 'INFO')
    log(f'Processing first {max_f} frames (1 second)', 'INFO')

    frames = []
    while len(frames) < max_f:
        ret, bgr = cap.read()
        if not ret:
            break
        frames.append(Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)))
    cap.release()
    log(f'Extracted {len(frames)} frames', 'OK')

    with jobs_lock:
        jobs[job_id]['total'] = len(frames)

    edited = []
    for idx, pil in enumerate(frames):
        log(f'Frame {idx+1}/{len(frames)} - calling API...', 'INFO')
        out, used_api = edit_frame(pil, idx, len(frames))
        out = out.resize((width, height), Image.LANCZOS)
        edited.append(out)
        with jobs_lock:
            jobs[job_id]['progress'] = idx + 1
        if idx < len(frames) - 1:
            time.sleep(2)

    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    writer = cv2.VideoWriter(out_path, fourcc, fps, (width, height))
    for pil in edited:
        writer.write(cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR))
    writer.release()
    log(f'Done: {os.path.basename(out_path)}', 'DONE')

# ── Gemini call (same as test_process.py) ────────────────────────────────────
def edit_frame(pil_img, frame_idx, total_frames):
    rng    = random.Random(frame_idx)
    motifs = rng.sample(['stars','arrows','zigzags','spirals','hearts','lightning',
                         'circles','waves','dots','crosses','diamonds','swirls'], k=4)
    frame_prompt = (
        f"{PROMPT}\n\n"
        f"This is frame {frame_idx+1} of {total_frames}. "
        f"Emphasise these doodle motifs: {', '.join(motifs)}. "
        f"Vary the positions and colours so this frame looks different from the others."
    )

    for attempt in range(1, 3):
        try:
            log(f'  Frame {frame_idx+1}: attempt {attempt} - calling API...', 'INFO')
            response = client.models.generate_content(
                model='gemini-2.5-flash-image',
                contents=[frame_prompt, pil_img],
                config=types.GenerateContentConfig(response_modalities=['IMAGE']),
            )
            if response.parts:
                for part in response.parts:
                    if part.inline_data is not None:
                        img = Image.open(io.BytesIO(part.inline_data.data)).convert('RGB')
                        log(f'  Frame {frame_idx+1}: [OK] got image {img.size}', 'OK')
                        return img, True
                    elif part.text:
                        log(f'  Frame {frame_idx+1}: got text: {part.text[:120]}', 'WARN')
            else:
                log(f'  Frame {frame_idx+1}: empty response', 'WARN')
        except Exception as e:
            err = str(e)
            log(f'  Frame {frame_idx+1}: attempt {attempt} error - {err[:200]}', 'WARN')
            if 'RESOURCE_EXHAUSTED' in err or '429' in err:
                wait = 15 * attempt
                log(f'  Rate-limited - waiting {wait}s...', 'WARN')
                time.sleep(wait)
            elif attempt < 2:
                time.sleep(4)

    log(f'  Frame {frame_idx+1}: all attempts failed - using fallback', 'WARN')
    return opencv_fallback(pil_img, frame_idx), False

# ── OpenCV fallback ───────────────────────────────────────────────────────────
def opencv_fallback(pil_img, frame_idx):
    frame = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
    h, w  = frame.shape[:2]
    rng   = random.Random(frame_idx)

    overlay = frame.copy()
    palette = [(255,80,80),(255,180,50),(80,200,255),(200,80,255),(80,255,160)]
    for _ in range(16):
        color  = rng.choice(palette)
        cx, cy = rng.randint(0, w), rng.randint(0, h)
        r      = rng.randint(int(min(w,h)*0.04), int(min(w,h)*0.18))
        pts = []
        for deg in range(0, 360, 8):
            angle  = math.radians(deg)
            wobble = 1 + 0.15 * math.sin(angle*3 + frame_idx*0.3)
            pts.append((int(cx + r*wobble*math.cos(angle)),
                        int(cy + r*wobble*math.sin(angle))))
        cv2.polylines(overlay, [np.array(pts, np.int32)], True, color, rng.randint(2,5), cv2.LINE_AA)
    cv2.addWeighted(overlay, 0.5, frame, 0.5, 0, frame)

    border  = int(w * 0.055)
    noise   = np.random.randint(190, 235, (h, w, 3), dtype=np.uint8)
    texture = cv2.GaussianBlur(noise, (21, 21), 0)
    mask    = np.zeros((h, w), np.float32)
    for i in range(border):
        a = (i / border) ** 1.5
        mask[i,:] = mask[h-1-i,:] = 1 - a
        mask[:,i] = np.maximum(mask[:,i], 1-a)
        mask[:,w-1-i] = np.maximum(mask[:,w-1-i], 1-a)
    m3      = np.stack([mask]*3, axis=-1)
    blended = (frame.astype(np.float32)*m3 + texture.astype(np.float32)*(1-m3)).astype(np.uint8)
    cv2.addWeighted(blended, 0.6, frame, 0.4, 0, frame)

    sep = max(3, int(h * 0.025))
    frame[:sep, :] = 255
    frame[h-sep:, :] = 255

    return Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))

# ── Entry ─────────────────────────────────────────────────────────────────────
if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    print(f'\n  SketchFrame AI — http://localhost:{port}\n', flush=True)
    app.run(host='0.0.0.0', port=port, debug=False, threaded=True)
