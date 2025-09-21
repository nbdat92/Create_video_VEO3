import os
import time
import threading
import uuid
from typing import Dict, Any, List

from flask import (
    Flask, render_template, request, redirect, url_for,
    session, jsonify, send_from_directory, flash, has_request_context
)
from werkzeug.utils import secure_filename

# Google Gen AI SDK (Gemini / Veo 3 via AI Studio)
from google import genai
from google.genai import types

# -----------------------------
# App setup
# -----------------------------
app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "dev-secret-key")  # change in prod!

# ✅ GIỮ API KEY TOÀN CỤC CHO THREAD NỀN (không phụ thuộc request/session)
app.config["GLOBAL_API_KEY"] = os.getenv("GOOGLE_API_KEY", None)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
OUTPUT_DIR = os.path.join(BASE_DIR, "outputs")
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)

# In-memory job queue & registry (simple demo)
JOBS: Dict[str, Dict[str, Any]] = {}
JOB_QUEUE: List[str] = []

# -----------------------------
# Helpers
# -----------------------------
def get_api_key() -> str:
    """
    Lấy API key an toàn cả trong request lẫn thread nền.
    - Nếu đang trong request: ưu tiên session["api_key"]
    - Nếu không: dùng app.config["GLOBAL_API_KEY"] hoặc biến môi trường
    """
    key = None
    if has_request_context():
        key = session.get("api_key")
    if not key:
        key = app.config.get("GLOBAL_API_KEY") or os.getenv("GOOGLE_API_KEY")
    return (key or "").strip()

def get_client() -> genai.Client:
    key = get_api_key()
    if not key:
        raise RuntimeError("Chưa cài đặt API Key. Vào mục 'Cài đặt API key' để nhập.")
    return genai.Client(api_key=key)

def sanitize_resolution(aspect_ratio: str, resolution: str) -> str:
    ar = (aspect_ratio or "16:9").strip()
    res = (resolution or "720p").strip()
    if ar == "9:16" and res == "1080p":
        return "720p"
    return res

def background_worker():
    """
    Worker siêu nhẹ chạy tuần tự. Production nên dùng Celery/RQ.
    """
    while True:
        if not JOB_QUEUE:
            time.sleep(1.0)
            continue

        job_id = JOB_QUEUE.pop(0)
        job = JOBS.get(job_id)
        if not job:
            continue

        job["status"] = "running"
        job["progress"] = "Đang gọi API Veo 3..."

        try:
            client = get_client()

            # Build generation config
            ar = job.get("aspect_ratio", "16:9")
            res = sanitize_resolution(ar, job.get("resolution", "720p"))

            # Dùng dict cho config (SDK sẽ map sang JSON)
            cfg = {
                "aspect_ratio": ar,   # snake_case
                "resolution": res
            }

            # fallback: nếu SDK yêu cầu camelCase (hiếm), mình thử lại bên dưới
            try:
                operation = client.models.generate_videos(
                    model=job.get("model", "veo-3.0-generate-001"),
                    prompt=job["prompt"],
                    config=cffg if (cffg:=cfg) else cfg  # giữ nguyên biến
                )
            except Exception:
                # Thử camelCase nếu snake_case không nhận
                cfg_cc = {"aspectRatio": ar, "resolution": res}
                operation = client.models.generate_videos(
                    model=job.get("model", "veo-3.0-generate-001"),
                    prompt=job["prompt"],
                    config=cfg_cc
                )


            # Poll until finished
            while not operation.done:
                job["progress"] = "Đang đợi video render..."
                time.sleep(10)
                operation = client.operations.get(operation)

            # Download the generated video
            generated = operation.response.generated_videos[0]
            client.files.download(file=generated.video)

            filename = secure_filename(f"{job_id}.mp4")
            out_path = os.path.join(OUTPUT_DIR, filename)
            generated.video.save(out_path)

            job["status"] = "done"
            job["file"] = filename
            job["progress"] = "Hoàn tất — sẵn sàng tải xuống."
        except Exception as e:
            # ❗ KHÔNG dùng session/flash ở đây; chỉ ghi thẳng vào job
            job["status"] = "error"
            job["error"] = str(e)
            job["progress"] = "Lỗi: " + str(e)

# Start background worker thread
threading.Thread(target=background_worker, daemon=True).start()

# -----------------------------
# Routes
# -----------------------------
@app.route("/")
def index():
    # hiển thị trạng thái đã có key chưa (an toàn trong request)
    has_key = bool(get_api_key())
    return render_template("index.html", has_key=has_key)

@app.route("/set_key", methods=["POST"])
def set_key():
    key = (request.form.get("api_key") or "").strip()
    if not key:
        flash("API key không hợp lệ.", "danger")
        return redirect(url_for("index"))
    # lưu cả session (cho route) và GLOBAL_API_KEY (cho thread)
    session["api_key"] = key
    app.config["GLOBAL_API_KEY"] = key
    # Thử gọi nhẹ để xác thực key
    try:
        client = get_client()
        _ = client.models.list()
        flash("Đã cập nhật API key.", "success")
    except Exception as e:
        session.pop("api_key", None)
        app.config["GLOBAL_API_KEY"] = None
        flash(f"API key không hợp lệ hoặc chưa bật Generative Language API. Chi tiết: {e}", "danger")
    return redirect(url_for("index"))

@app.route("/make_prompt", methods=["POST"])
def make_prompt():
    """
    Dùng Gemini để biến mô tả thành prompt tối ưu cho Veo 3.
    """
    try:
        description = (request.form.get("description") or "").strip()
        model_name = request.form.get("gemini_model") or "gemini-2.0-flash-001"
        if not description:
            return jsonify({"ok": False, "error": "Vui lòng nhập mô tả."}), 400

        client = get_client()
        instruction = (
            "You are a Veo 3 prompt engineer. Rewrite the user's description into a single "
            "cinematic prompt optimized for Veo 3 video generation. Include: camera movement, "
            "composition, lighting, style keywords, and subtle audio cues (dialogue/SFX/ambience). "
            "Stay under 120 words. End with a short negative prompt in parentheses like: "
            "(negative: cartoon, low quality, blurry). Output only the prompt."
        )
        resp = client.models.generate_content(
            model=model_name,
            contents=[instruction, description]
        )
        return jsonify({"ok": True, "prompt": (getattr(resp, "text", "") or "").strip()})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500

@app.route("/upload_prompts", methods=["POST"])
def upload_prompts():
    """
    Nhận .txt (mỗi dòng 1 prompt). Đưa vào hàng đợi.
    """
    try:
        f = request.files.get("txtfile")
        if not f:
            flash("Chưa chọn file .txt", "danger")
            return redirect(url_for("index"))
        raw = f.read().decode("utf-8", errors="ignore")
        prompts = [ln.strip() for ln in raw.splitlines() if ln.strip() and not ln.strip().startswith("#")]

        aspect_ratio = request.form.get("aspect_ratio", "16:9")
        resolution = request.form.get("resolution", "720p")
        model = request.form.get("model", "veo-3.0-generate-001")

        created_ids = []
        for p in prompts:
            jid = str(uuid.uuid4())[:8]
            JOBS[jid] = {
                "id": jid,
                "prompt": p,
                "status": "queued",
                "progress": "Chờ xử lý...",
                "aspect_ratio": aspect_ratio,
                "resolution": resolution,
                "model": model,
            }
            JOB_QUEUE.append(jid)
            created_ids.append(jid)

        return redirect(url_for("progress", ids=",".join(created_ids)))
    except Exception as e:
        flash("Lỗi: " + str(e), "danger")
        return redirect(url_for("index"))

@app.route("/progress")
def progress():
    ids = [i for i in (request.args.get("ids") or "").split(",") if i]
    return render_template("progress.html", ids=ids)

@app.route("/status")
def status():
    ids = [i for i in (request.args.get("ids") or "").split(",") if i]
    data = [JOBS.get(i) for i in ids if i in JOBS]
    return jsonify({"ok": True, "jobs": data})

@app.route("/download/<job_id>")
def download(job_id: str):
    job = JOBS.get(job_id)
    if not job or job.get("status") != "done":
        return "Chưa sẵn sàng.", 404
    return send_from_directory(OUTPUT_DIR, job["file"], as_attachment=True)

# -----------------------------
# Main
# -----------------------------
if __name__ == "__main__":
    # có thể set GLOBAL_API_KEY từ env ngay khi khởi động
    if not app.config.get("GLOBAL_API_KEY") and os.getenv("GOOGLE_API_KEY"):
        app.config["GLOBAL_API_KEY"] = os.getenv("GOOGLE_API_KEY").strip()
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 5000)), debug=True)
