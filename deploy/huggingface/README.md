---
title: Smart Refund Support
emoji: 🧾
colorFrom: blue
colorTo: green
sdk: docker
app_port: 8000
pinned: false
license: mit
short_description: Grounded, guarded refund triage — RAG vs LLM-only
---

# Deploying to Hugging Face Spaces

1. Create a new Space and choose **Docker** as the SDK.
2. Push this repository to the Space, then replace the Space's `README.md` with this file
   (the YAML header above tells Spaces to run the Dockerfile on port 8000, which serves the web console).
3. Optional: add `GROQ_API_KEY` or `GEMINI_API_KEY` under **Settings → Variables and secrets**.

```bash
git remote add space https://huggingface.co/spaces/<your-username>/smart-refund-support
cp deploy/huggingface/README.md README.md && git commit -am "HF Space config"
git push space main
```
