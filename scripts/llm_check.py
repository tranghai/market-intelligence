"""Check the model settings in .env: prints each role's provider and model, then sends one short
question to each. Run from the repo root:  python scripts/llm_check.py
With --probe (NIM only): lists the models your NVIDIA key can see, sends each chat model one short
question, and prints the ones that answer, fastest first, so you can pick NIM_*_MODEL values.
NIM retires models often (HTTP 410 Gone); run --probe again when a role fails."""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import replace

from mi.entrypoints.settings import REPO_ROOT, Settings
from mi.shared.infrastructure.llm.chat import complete
from mi.shared.infrastructure.llm.roles import LLMConfigError, all_settings, settings_for

# Model ids that are not chat models (embeddings, rerankers, safety, vision, speech, images).
NOT_CHAT = re.compile(
    r"embed|rerank|retriev|guard|safety|reward|content-safety|nemoguard|vision|[-_]vl|vila|neva|fuyu|"
    r"paligemma|kosmos|deplot|clip|ocr|parse|detector|whisper|asr|tts|speech|audio|image|diffusion|"
    r"flux|sdxl|cosmos|bge|e5-|nv-embed|colbert|calibration|pii", re.I)


def is_chat_model(model_id: str) -> bool:
    return not NOT_CHAT.search(model_id)


def probe_nim(env: Mapping[str, str]) -> int:
    s = settings_for("agent", {**env, "MI_AGENT_PROVIDER": "nim"})
    key = s.api_key
    if not key:
        print("CONFIG ERROR: NVIDIA_API_KEY is empty in .env")
        return 2
    req = urllib.request.Request(f"{s.base_url}/models", headers={"Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        ids = sorted({m["id"] for m in json.load(resp).get("data", [])})
    chat = [i for i in ids if is_chat_model(i)]
    print(f"{len(ids)} models listed for your key, {len(chat)} look like chat models; "
          "asking each one (about 2 s apart)...")
    ok: list[tuple[float, str]] = []
    for model_id in chat:
        t0 = time.monotonic()
        try:
            complete(replace(s, model=model_id), "Trả lời đúng một từ: Hà Nội là thủ đô nước nào?", max_tokens=16,
                     timeout_s=45)
            secs = time.monotonic() - t0
            ok.append((secs, model_id))
            print(f"  OK    {secs:5.1f}s  {model_id}")
        except urllib.error.HTTPError as exc:
            print(f"  --    HTTP {exc.code}  {model_id}")
        except Exception as exc:  # noqa: BLE001 - timeouts and resets: the model is not usable now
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


def main() -> int:
    env = Settings.load(REPO_ROOT / ".env").env
    if "--probe" in sys.argv[1:]:
        return probe_nim(env)
    try:
        roles = all_settings(env)
    except LLMConfigError as exc:
        print(f"CONFIG ERROR: {exc}")
        return 2
    failed = 0
    for s in roles:
        print(f"{s.role:7} {s.provider:10} {s.model}")
    print()
    for s in roles:
        try:
            answer = complete(s, "Thủ đô của Việt Nam là gì? Trả lời một câu.", max_tokens=256)
            print(f"OK    {s.role:7} {answer.strip()[:80]!r}")
        except urllib.error.HTTPError as exc:
            failed += 1
            detail = exc.read().decode(errors="replace")[:200]
            hint = f" (run: ollama pull {s.model})" if s.provider == "ollama" and exc.code == 404 else ""
            print(f"FAIL  {s.role:7} HTTP {exc.code} for {s.model}: {detail}{hint}")
        except Exception as exc:  # noqa: BLE001 - report every role, then exit non-zero
            failed += 1
            hint = f" (is Ollama running at {s.base_url}?)" if s.provider == "ollama" else ""
            print(f"FAIL  {s.role:7} {type(exc).__name__}: {exc}{hint}")
    local = [s for s in roles if s.provider == "ollama"]
    if local:
        try:
            with urllib.request.urlopen(local[0].base_url.removesuffix("/v1") + "/api/ps", timeout=10) as resp:
                for line in ollama_context_note(json.load(resp), {s.model for s in local}):
                    print(line)
        except Exception as exc:  # noqa: BLE001 - the calls above already said whether it answers
            print(f"NOTE  could not read the context length from Ollama: {type(exc).__name__}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
