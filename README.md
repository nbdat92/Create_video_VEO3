markdown
# Veo 3 Video Maker (Flask + Google AI Studio)

A tiny Flask web app that:
- Lets you **set your Google AI Studio API key** in the UI.
- **Uploads a `.txt` file** (one prompt per line).
- **Generates videos sequentially** with **Veo 3** (`veo-3.0-generate-001` or `veo-3.0-fast-generate-001`).
- **Auto-downloads** each video once it's ready.
- Lets you choose **aspect ratio** (`16:9` or `9:16`) and **resolution** (`720p` / `1080p`).
  > ⚠️ `1080p` is only available for `16:9`; `9:16` forces `720p`.
- Adds a **Gemini-powered prompt helper** to transform a plain description into a refined Veo 3 prompt.

## 1) Install

```bash
python -m venv .venv
source .venv/bin/activate  # on Windows: .venv\Scripts\activate
pip install -r requirements.txt
export FLASK_SECRET_KEY="change-me"  # optional, for session security
```

> Alternatively set `GOOGLE_API_KEY` env var to skip typing it in the UI:
>
> ```bash
> export GOOGLE_API_KEY="YOUR_KEY"
> ```

## 2) Run

```bash
python app.py
# open http://localhost:5000
```

## 3) Use

1. Paste your **Google AI Studio API key** (or set env `GOOGLE_API_KEY`).
2. (Optional) Use **Gemini** to craft a better Veo prompt from your short description.
3. Prepare a `.txt` file of prompts (one per line). Upload it.
4. Pick **Aspect Ratio** and **Resolution**.
5. Click **Bắt đầu render** ➜ you'll see a progress page.
6. When a job is **done**, your browser auto-initiates the **download**.

The app stores outputs in `./outputs/` and serves them from `/download/<job_id>` with a forced download header.

## Notes & Limits

- **Model names & polling:** Veo 3 is accessed via Gemini API (Google AI Studio). Use `veo-3.0-generate-001` (or **Fast**: `veo-3.0-fast-generate-001`). Polling & file download follow the official examples.  
  Docs: https://ai.google.dev/gemini-api/docs/video

- **Aspect ratio & resolution:** Veo 3 supports `aspectRatio="16:9"` (720p/1080p) and `aspectRatio="9:16"` (720p only).  
  Docs: https://ai.google.dev/gemini-api/docs/video

- **Python SDK:** Uses the official **Google Gen AI SDK** (`google-genai`) with `from google import genai`.  
  SDK docs: https://googleapis.github.io/python-genai/

- **Retention:** Generated videos are kept on Google's side for **2 days**; this app immediately downloads them to your machine when ready.  
  Docs: https://ai.google.dev/gemini-api/docs/video

- **People generation & regions:** `personGeneration` has regional restrictions. This demo does not change that flag.  
  Docs: https://ai.google.dev/gemini-api/docs/video

## Troubleshooting

- If you see `allowlist` or permission errors, make sure your account has access to Veo 3 and your key is enabled for the **Gemini API** (AI Studio), not Vertex (unless you switch the client config).
- Some prompts may be **blocked** due to safety filtering; no charges when blocked.
- The background worker here is a simple Python thread. For production, consider Celery/RQ and persistent storage.
