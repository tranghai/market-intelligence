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


MIN_CONTEXT = 16384   # retrieved passages plus instructions need about this much


def ollama_context_note(ps: dict, models: set[str]) -> list[str]:
    """Warnings for loaded Ollama models whose context is too short, from GET /api/ps."""
    return [f"WARN  ollama  {m['name']} runs with a context of {m['context_length']} tokens; long prompts are cut. "
            f"Set OLLAMA_CONTEXT_LENGTH={MIN_CONTEXT} for the Ollama server and restart it."
            for m in ps.get("models", [])
            if m.get("name") in models and 0 < (m.get("context_length") or 0) < MIN_CONTEXT]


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
            hint = f" (run: ollama pull {s.model})" if s.provider == "ollama" and exc.code == 404 else ""
            print(f"FAIL  {s.role:7} HTTP {exc.code} for {s.model}: {detail}{hint}")
        except Exception as exc:  # report every role, then exit non-zero
            failed += 1
            hint = f" (is Ollama running at {s.base_url}?)" if s.provider == "ollama" else ""
            print(f"FAIL  {s.role:7} {type(exc).__name__}: {exc}{hint}")
    local = [s for s in roles if s.provider == "ollama"]
    if local:
        try:
            with urllib.request.urlopen(local[0].base_url.removesuffix("/v1") + "/api/ps", timeout=10) as resp:
                for line in ollama_context_note(json.load(resp), {s.model for s in local}):
                    print(line)
        except Exception as exc:  # only a check; the calls above already said whether it answers
            print(f"NOTE  could not read the context length from Ollama: {type(exc).__name__}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
