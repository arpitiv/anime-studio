"""Option A Square Master (1024x1024) Image Engine with Multi-Key Waterfall & Character Seed Lock."""
import os
import io
import time
import base64
import urllib.parse
import requests
from PIL import Image, ImageDraw
from engine.key_pool import HF_POOL, PAID_IMG_POOL


def _try_paid_gemini_image(prompt: str) -> bytes | None:
    """Optional paid/billing-enabled Gemini Imagen / Flash Image key if user adds one later."""
    for pos, key in PAID_IMG_POOL.iter_keys():
        url = f"https://generativelanguage.googleapis.com/v1beta/models/imagen-3.0-generate-002:predict?key={key}"
        payload = {"instances": [{"prompt": prompt}], "parameters": {"sampleCount": 1, "aspectRatio": "1:1"}}
        try:
            r = requests.post(url, json=payload, timeout=75)
            if r.status_code == 200:
                b64 = r.json()["predictions"][0]["bytesBase64Encoded"]
                return base64.b64decode(b64)
            if r.status_code in (429, 503):
                PAID_IMG_POOL.advance(pos)
        except Exception as exc:
            print(f"[Art/PaidImg] err: {exc}")
    return None


def _try_hf_flux(prompt: str, seed: int) -> bytes | None:
    models = [
        "https://router.huggingface.co/hf-inference/models/black-forest-labs/FLUX.1-schnell",
        "https://api-inference.huggingface.co/models/black-forest-labs/FLUX.1-schnell",
    ]
    for pos, token in HF_POOL.iter_keys():
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        payload = {"inputs": prompt, "parameters": {"width": 1024, "height": 1024, "seed": seed}}
        for url in models:
            try:
                r = requests.post(url, headers=headers, json=payload, timeout=90)
                if r.status_code == 200 and r.headers.get("content-type", "").startswith("image"):
                    return r.content
                if r.status_code in (402, 429, 503):
                    HF_POOL.advance(pos)
                    time.sleep(1.5)
                    break
            except Exception as exc:
                print(f"[Art/HF[{pos}]] err: {exc}")
    return None


def _try_cloudflare_flux(prompt: str, seed: int) -> bytes | None:
    acc = os.environ.get("CF_ACCOUNT_ID", "").strip()
    tok = os.environ.get("CF_API_TOKEN", "").strip()
    if not acc or not tok:
        return None
    url = f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/@cf/black-forest-labs/flux-1-schnell"
    headers = {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}
    try:
        r = requests.post(url, headers=headers, json={"prompt": prompt, "steps": 6, "seed": seed}, timeout=90)
        if r.status_code == 200:
            data = r.json()
            if data.get("result", {}).get("image"):
                return base64.b64decode(data["result"]["image"])
    except Exception as exc:
        print(f"[Art/CF] err: {exc}")
    return None


def _try_pollinations_flux(prompt: str, seed: int) -> bytes | None:
    encoded = urllib.parse.quote(prompt[:900], safe="")
    url = f"https://image.pollinations.ai/prompt/{encoded}?width=1024&height=1024&model=flux&seed={seed}&nologo=true"
    try:
        r = requests.get(url, timeout=95)
        if r.status_code == 200 and len(r.content) > 12000:
            return r.content
    except Exception as exc:
        print(f"[Art/Pollinations] err: {exc}")
    return None


def _stylized_fallback(out_path: str, accent_rgb: list[int]):
    img = Image.new("RGB", (1024, 1024), (10, 12, 18))
    draw = ImageDraw.Draw(img)
    r, g, b = accent_rgb
    for y in range(0, 1024, 6):
        alpha = max(0.0, 1.0 - abs(y - 512) / 512.0) * 0.35
        col = (int(10 + r * alpha), int(12 + g * alpha), int(18 + b * alpha))
        draw.line([(0, y), (1024, y)], fill=col, width=4)
    img.save(out_path)


def generate_square_panel(prompt: str, out_path: str, seed: int = 424242, accent_rgb: list[int] | None = None) -> str:
    """Generates a 1024x1024 Option A Square Master panel using the ₹0 multi-key waterfall."""
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    accent = accent_rgb or [235, 45, 75]

    raw = (
        _try_paid_gemini_image(prompt)
        or _try_hf_flux(prompt, seed)
        or _try_cloudflare_flux(prompt, seed)
        or _try_pollinations_flux(prompt, seed)
    )
    if raw:
        try:
            img = Image.open(io.BytesIO(raw)).convert("RGB")
            if img.size != (1024, 1024):
                img = img.resize((1024, 1024), Image.Resampling.LANCZOS)
            img.save(out_path, format="PNG")
            return out_path
        except Exception as exc:
            print(f"[Art] Decode err: {exc}")

    print(f"[Art] Using stylized fallback for {os.path.basename(out_path)}")
    _stylized_fallback(out_path, accent)
    return out_path
