"""
test_process.py — Standalone debug script
Directly processes uploads/ff47b13d_in.mp4 frame by frame,
saves result to test_output.mp4 in the project root.
Run: python test_process.py
"""

import io, time, random, os
from pathlib import Path
from datetime import datetime

import cv2
import numpy as np
from PIL import Image
from google import genai
from google.genai import types

# ── Config ────────────────────────────────────────────────────────────────────
INPUT_VIDEO  = r"C:\Users\Dell\Desktop\video gen\uploads\ff47b13d_in.mp4"
OUTPUT_VIDEO = r"C:\Users\Dell\Desktop\video gen\test_output.mp4"
API_KEY      = "AIzaSyBADZJ2LUoLHe_RsYFbVDBh6F-W6glEy2g"

client = genai.Client(api_key=API_KEY)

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

# ── Helpers ───────────────────────────────────────────────────────────────────
def log(msg, level="INFO"):
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"{ts} [{level:5s}] {msg}", flush=True)


def edit_frame(pil_img, frame_idx, total_frames):
    """Call Gemini to edit one frame. Returns (PIL.Image, used_api: bool)."""
    rng = random.Random(frame_idx)
    motifs = rng.sample(
        ["stars","arrows","zigzags","spirals","hearts","lightning",
         "circles","waves","dots","crosses","diamonds","swirls"], k=4
    )
    frame_prompt = (
        f"{PROMPT}\n\n"
        f"This is frame {frame_idx+1} of {total_frames}. "
        f"Emphasise these doodle motifs: {', '.join(motifs)}. "
        f"Vary the positions and colours so this frame looks different from the others."
    )

    for attempt in range(1, 3):
        try:
            log(f"  Frame {frame_idx+1}: attempt {attempt} - calling API...", "INFO")
            response = client.models.generate_content(
                model="gemini-2.5-flash-image",
                contents=[frame_prompt, pil_img],
                config=types.GenerateContentConfig(
                    response_modalities=["IMAGE"],
                ),
            )
            if response.parts:
                for part in response.parts:
                    if part.inline_data is not None:
                        img = Image.open(io.BytesIO(part.inline_data.data)).convert("RGB")
                        log(f"  Frame {frame_idx+1}: [OK] API returned image ({img.size})", "OK")
                        return img, True
                    elif part.text:
                        log(f"  Frame {frame_idx+1}: API returned TEXT instead of image: {part.text[:120]}", "WARN")
            else:
                log(f"  Frame {frame_idx+1}: API returned empty response", "WARN")

        except Exception as e:
            err = str(e)
            log(f"  Frame {frame_idx+1}: attempt {attempt} error - {err[:200]}", "WARN")
            if "RESOURCE_EXHAUSTED" in err or "429" in err:
                wait = 15 * attempt
                log(f"  Rate-limited - waiting {wait}s...", "WARN")
                time.sleep(wait)
            elif attempt < 2:
                time.sleep(4)

    log(f"  Frame {frame_idx+1}: all attempts failed - using OpenCV fallback", "WARN")
    return opencv_fallback(pil_img, frame_idx), False


def opencv_fallback(pil_img, frame_idx):
    """Draw scribbles + paper border + white separator using OpenCV."""
    import math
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

    border = int(w * 0.055)
    noise  = np.random.randint(190, 235, (h, w, 3), dtype=np.uint8)
    texture = cv2.GaussianBlur(noise, (21, 21), 0)
    mask = np.zeros((h, w), np.float32)
    for i in range(border):
        a = (i / border) ** 1.5
        mask[i,:] = mask[h-1-i,:] = 1 - a
        mask[:,i] = np.maximum(mask[:,i], 1-a)
        mask[:,w-1-i] = np.maximum(mask[:,w-1-i], 1-a)
    m3 = np.stack([mask]*3, axis=-1)
    blended = (frame.astype(np.float32)*m3 + texture.astype(np.float32)*(1-m3)).astype(np.uint8)
    cv2.addWeighted(blended, 0.6, frame, 0.4, 0, frame)

    sep = max(3, int(h * 0.025))
    frame[:sep, :] = 255
    frame[h-sep:, :] = 255

    return Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))


# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    log(f"Input:  {INPUT_VIDEO}", "INFO")
    log(f"Output: {OUTPUT_VIDEO}", "INFO")

    cap = cv2.VideoCapture(INPUT_VIDEO)
    if not cap.isOpened():
        log("Cannot open video file!", "ERROR")
        return

    fps    = cap.get(cv2.CAP_PROP_FPS) or 24
    width  = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total  = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    max_frames = min(int(fps), total)   # cap to 1 second

    log(f"Video: {total} total frames | {fps:.1f} fps | {width}x{height}", "INFO")
    log(f"Processing first {max_frames} frames (1 second)", "INFO")

    # Read frames
    frames = []
    while len(frames) < max_frames:
        ret, bgr = cap.read()
        if not ret:
            break
        frames.append(Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)))
    cap.release()
    log(f"Extracted {len(frames)} frames", "OK")

    # Process each frame
    edited, api_ok, api_fail = [], 0, 0
    for idx, pil in enumerate(frames):
        log(f"--- Frame {idx+1}/{len(frames)} ---", "INFO")
        out, used_api = edit_frame(pil, idx, len(frames))
        out = out.resize((width, height), Image.LANCZOS)
        edited.append(out)
        if used_api: api_ok += 1
        else:        api_fail += 1

        # Rate-limit buffer (skip delay after last frame)
        if idx < len(frames) - 1:
            log("  Sleeping 2s before next API call...", "INFO")
            time.sleep(2)

    log(f"Done: {api_ok} API, {api_fail} fallback out of {len(frames)} frames", "STEP")

    # Write output
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(OUTPUT_VIDEO, fourcc, fps, (width, height))
    for pil in edited:
        bgr = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)
        writer.write(bgr)
    writer.release()
    log(f"Saved: {OUTPUT_VIDEO}", "DONE")


if __name__ == "__main__":
    main()
