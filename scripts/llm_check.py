"""Check the model settings in .env: prints each role's provider and model, then sends one short
question to each. Run from the repo root:  python scripts/llm_check.py
With --probe (NIM only): lists the models your NVIDIA key can see, sends each chat model one short
question, and prints the ones that answer, fastest first, so you can pick NIM_*_MODEL values.
NIM retires models often (HTTP 410 Gone); run --probe again when a role fails.
Draft by Claude, 2026-12-20. Reads .env itself, so nothing else needs to be set first."""
from __future__ import annotations

import sys
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import time  # noqa: E402
import urllib.request  # noqa: E402

from mi.llm import LLMConfigError, all_settings, complete, settings_for  # noqa: E402

# Model ids that are not chat models (embeddings, rerankers, safety, vision, speech, images).
NOT_CHAT = re.compile(
    r"embed|rerank|retriev|guard|safety|reward|content-safety|nemoguard|vision|[-_]vl|vila|neva|fuyu|"
    r"paligemma|kosmos|deplot|clip|ocr|parse|detector|whisper|asr|tts|speech|audio|image|diffusion|"
    r"flux|sdxl|cosmos|bge|e5-|nv-embed|colbert|calibration|pii", re.I)


def is_chat_model(model_id: str) -> bool:
    return not NOT_CHAT.search(model_id)


def probe_nim() -> int:
    s = settings_for("agent", {**os.environ, "MI_AGENT_PROVIDER": "nim"})
    key = s.api_key
    if not key:
        print("CONFIG ERROR: NVIDIA_API_KEY is empty in .env")
        return 2
    req = urllib.request.Request(f"{s.base_url}/models", headers={"Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        ids = sorted({m["id"] for m in json.load(resp).get("data", [])})
    chat = [i for i in ids if is_chat_model(i)]
    print(f"{len(ids)} models listed for your key, {len(chat)} look like chat models; asking each one (about 2 s apart)...")
    ok: list[tuple[float, str]] = []
    for model_id in chat:
        body = json.dumps({"model": model_id, "max_tokens": 16,
                           "messages": [{"role": "user", "content": "Trả lời đúng một từ: Hà Nội là thủ đô nước nào?"}]}).encode()
        r = urllib.request.Request(f"{s.base_url}/chat/completions", data=body, method="POST",
                                   headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        t0 = time.monotonic()
        try:
            with urllib.request.urlopen(r, timeout=45) as resp:
                json.load(resp)
            secs = time.monotonic() - t0
            ok.append((secs, model_id))
            print(f"  OK    {secs:5.1f}s  {model_id}")
        except urllib.error.HTTPError as exc:
            print(f"  --    HTTP {exc.code}  {model_id}")
        except Exception as exc:  # timeouts and resets: the model is not usable now
            print(f"  --    {type(exc).__name__}  {model_id}")
        time.sleep(2)
    print(f"\n{len(ok)} models answered. Fastest first:")
    for secs, model_id in sorted(ok):
        print(f"  {secs:5.1f}s  {model_id}")
    return 0 if ok else 1


def load_dotenv(path: Path) -> None:
    """Plain KEY=VALUE lines; lines starting with # are skipped. Values already set win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def main() -> int:
    load_dotenv(ROOT / ".env")
    if "--probe" in sys.argv[1:]:
        return probe_nim()
    try:
        roles = all_settings()
    except LLMConfigError as exc:
        print(f"CONFIG ERROR: {exc}")
        return 2
    failed = 0
    for s in roles:
        print(f"{s.role:7} {s.provider:10} {s.model}")
    print()
    for s in roles:
        try:
            answer = complete(s.role, "Thủ đô của Việt Nam là gì? Trả lời một câu.", max_tokens=256)
            print(f"OK    {s.role:7} {answer.strip()[:80]!r}")
        except urllib.error.HTTPError as exc:
            failed += 1
            detail = exc.read().decode(errors="replace")[:200]
            print(f"FAIL  {s.role:7} HTTP {exc.code} for {s.model}: {detail}")
        except Exception as exc:  # report every role, then exit non-zero
            failed += 1
            print(f"FAIL  {s.role:7} {type(exc).__name__}: {exc}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
