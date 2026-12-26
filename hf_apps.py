"""
Aplicațiile locale de pe Hugging Face („Use this model” → Apps), după definițiile oficiale din
huggingface.js (packages/tasks/src/local-apps.ts): compatibilitate, linkuri directe (deeplink),
comenzi și serverele lor locale compatibile OpenAI.
"""
import json
import os
import re
import shutil
import subprocess
from urllib.parse import quote, urlencode

import httpx

DEFAULT_QUANT = "Q4_K_M"


def _ollama_url():
    """Respectă OLLAMA_HOST (ex. 172.17.0.1:11434), ca și comanda `ollama`."""
    h = os.environ.get("OLLAMA_HOST")
    if not h:  # pornit fără variabilă (ex. din meniu): o citim din configurația serviciului
        import glob
        for f in sorted(glob.glob("/etc/systemd/system/ollama.service.d/*.conf")) + ["/etc/systemd/system/ollama.service"]:
            try:
                m = re.search(r"OLLAMA_HOST=([^\"\s]+)", open(f).read())
                if m:
                    h = m.group(1)
            except OSError:
                pass
    h = (h or "127.0.0.1:11434").strip().rstrip("/")
    if not h.startswith("http"):
        h = "http://" + h
    if h.count(":") < 2:
        h += ":11434"
    return h.replace("0.0.0.0", "127.0.0.1") + "/v1"


# ----------------------------------------------------------------------------- compatibilitate
def _tags(m):
    return set(getattr(m, "tags", None) or [])


def is_gguf(m):
    g = getattr(m, "gguf", None)
    return bool(g and g.get("context_length")) or "gguf" in _tags(m)


def is_mlx(m):
    return "mlx" in _tags(m)


def is_chat_llm(m):
    return getattr(m, "pipeline_tag", None) in ("text-generation", "image-text-to-text")


def is_vllm(m):
    cfg = getattr(m, "config", None) or {}
    q = (cfg.get("quantization_config") or {}).get("quant_method")
    return (q in ("awq", "gptq", "aqlm", "marlin") or is_gguf(m) or "transformers" in _tags(m)) and is_chat_llm(m)


def is_tool_agent_model(m):
    g = getattr(m, "gguf", None) or {}
    ct = g.get("chat_template") or ""
    if isinstance(ct, list):
        ct = (ct[0] or {}).get("template", "")
    return (is_gguf(m) or is_mlx(m)) and "conversational" in _tags(m) and "tools" in str(ct)


def is_diffusers_t2i(m):
    return getattr(m, "library_name", None) == "diffusers" and getattr(m, "pipeline_tag", None) == "text-to-image"


def quant_tag(filepath):
    """'qwen2.5-0.5b-instruct-q4_k_m.gguf' → 'Q4_K_M'."""
    if filepath:
        m = re.search(r"(?i)(?:^|[-_.])((?:UD-)?I?Q\d[A-Z0-9_]*|BF16|F16|F32|MXFP4)(?=[-_.]|\.gguf$)", filepath.rsplit("/", 1)[-1])
        if m:
            return m.group(1).upper()
    return DEFAULT_QUANT


# ----------------------------------------------------------------------------- definiții
# os: "all" sau "mac" (doar macOS – nu rulează pe T7910/Linux)
# server: URL-ul implicit al API-ului compatibil OpenAI, dacă aplicația are unul
APPS = {
    "llama.cpp": dict(label="llama.cpp", os="all", docs="https://github.com/ggml-org/llama.cpp",
                      ok=is_gguf, server="http://127.0.0.1:8080/v1",
                      cmd=lambda r, q: [f"# Server OpenAI + interfață web (port 8080):\nllama-server -hf {r}:{q} --port 8080",
                                        f"# Chat în terminal:\nllama-cli -hf {r}:{q}"]),
    "llama-app": dict(label="Llama", os="mac", docs="https://llama.app/", ok=is_gguf,
                      link=lambda r, f: f"llama://install?repo={r}&quant={quant_tag(f)}"),
    "lmstudio": dict(label="LM Studio", os="all", docs="https://lmstudio.ai",
                     ok=lambda m: is_gguf(m) or is_mlx(m), server="http://127.0.0.1:1234/v1",
                     link=lambda r, f: f"lmstudio://open_from_hf?model={r}" + (f"&file={quote(f)}" if f else "")),
    "jan": dict(label="Jan", os="all", docs="https://jan.ai", ok=is_gguf, server="http://127.0.0.1:1337/v1",
                link=lambda r, f: f"jan://models/huggingface/{r}"),
    "drawthings": dict(label="Draw Things", os="mac", docs="https://drawthings.ai", ok=is_diffusers_t2i,
                       link=lambda r, f: f"https://drawthings.ai/import/diffusers/pipeline.from_pretrained?repo_id={r}"),
    "diffusionbee": dict(label="DiffusionBee", os="mac", docs="https://diffusionbee.com", ok=is_diffusers_t2i,
                         link=lambda r, f: f"https://diffusionbee.com/huggingface_import?model_id={r}"),
    "joyfusion": dict(label="JoyFusion", os="mac", docs="https://joyfusion.app", ok=is_diffusers_t2i,
                      link=lambda r, f: f"https://joyfusion.app/import_from_hf?repo_id={r}"),
    "vllm": dict(label="vLLM", os="all", docs="https://docs.vllm.ai", ok=is_vllm, server="http://127.0.0.1:8000/v1",
                 cmd=lambda r, q: ["# Instalare (GPU NVIDIA recomandat):\npip install vllm",
                                   f'# Server OpenAI pe portul 8000:\nvllm serve "{r}"']),
    "ollama": dict(label="Ollama", os="all", docs="https://ollama.com", ok=is_gguf, server=_ollama_url(),
                   cmd=lambda r, q: [f"ollama run hf.co/{r}:{q}"], pull=lambda r, q: ["ollama", "pull", f"hf.co/{r}:{q}"]),
    "mlx-lm": dict(label="MLX LM", os="mac", docs="https://github.com/ml-explore/mlx-lm",
                   ok=lambda m: is_mlx(m) and is_chat_llm(m),
                   cmd=lambda r, q: ["uv tool install mlx-lm", f'mlx_lm.chat --model "{r}"']),
    "docker-model-runner": dict(label="Docker Model Runner", os="all", docs="https://docs.docker.com/ai/model-runner/",
                                ok=lambda m: is_gguf(m) or is_vllm(m), server="http://127.0.0.1:12434/engines/v1",
                                cmd=lambda r, q: [f"docker model run hf.co/{r}" + (f":{q}" if q else "")],
                                pull=lambda r, q: ["docker", "model", "pull", f"hf.co/{r}" + (f":{q}" if q else "")]),
    "lemonade": dict(label="Lemonade", os="all", docs="https://lemonade-server.ai", ok=is_gguf,
                     server="http://127.0.0.1:8000/api/v1",
                     cmd=lambda r, q: [f"lemonade pull {r}:{q}", f"lemonade run user.{r.split('/')[-1]}-{q}"]),
    "sglang": dict(label="SGLang", os="all", docs="https://docs.sglang.io",
                   ok=lambda m: is_chat_llm(m) and "transformers" in _tags(m), server="http://127.0.0.1:30000/v1",
                   cmd=lambda r, q: ["pip install sglang",
                                     f'python3 -m sglang.launch_server --model-path "{r}" --host 0.0.0.0 --port 30000']),
    "unsloth": dict(label="Unsloth Desktop", os="all", docs="https://unsloth.ai/docs",
                    ok=lambda m: "unsloth" in _tags(m) or is_gguf(m),
                    link=lambda r, f: "unsloth://open_from_hf?" + urlencode({"model": r, **({"file": f} if f else {})})),
    "strata": dict(label="Strata", os="all", docs="https://github.com/Niko1221/Strata",
                   ok=lambda m: (getattr(m, "id", "") or "").startswith("strata-engine/") or "strata" in _tags(m),
                   server="http://127.0.0.1:8180/v1",
                   cmd=lambda r, q: ["curl -fsSL https://github.com/Niko1221/Strata/releases/latest/download/install.sh"
                                     " -o install.sh && sh install.sh",
                                     "strata launch --port 8180   # alege modelul în ecranele ghidate"]),
    "pi": dict(label="Pi", os="all", docs="https://github.com/earendil-works/pi", ok=is_tool_agent_model, agent=True),
    "hermes-agent": dict(label="Hermes Agent", os="all", docs="https://hermes-agent.nousresearch.com/",
                         ok=is_tool_agent_model, agent=True),
    "atomic-chat": dict(label="Atomic Chat", os="all", docs="https://atomic.chat",
                        ok=lambda m: is_gguf(m) or is_mlx(m),
                        link=lambda r, f: f"atomic-chat://models/huggingface/{r}"),
    "openclaw": dict(label="OpenClaw", os="all", docs="https://github.com/openclaw/openclaw",
                     ok=is_tool_agent_model, agent=True),
}

APP_CHOICES = [("(oricare)", "")] + [(f"{a['label']}{' (doar macOS)' if a['os'] == 'mac' else ''}", k)
                                     for k, a in APPS.items()]


def agent_cmds(key, r, q):
    base = "http://127.0.0.1:8080/v1"
    model = f"{r}:{q}"
    if key == "hermes-agent":
        return ["curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash\nhermes setup",
                f"hermes config set model.provider custom\nhermes config set model.base_url {base}\n"
                f"hermes config set model.default {model}\nhermes"]
    if key == "openclaw":
        return ["npm install -g openclaw@latest",
                f"openclaw onboard --non-interactive --mode local --auth-choice custom-api-key \\\n"
                f"  --custom-base-url {base} --custom-model-id \"{model}\" --custom-provider-id llama-cpp \\\n"
                f"  --custom-compatibility openai --custom-text-input --accept-risk --skip-health\n"
                f"openclaw agent --local --agent main --message \"Salut\""]
    if key == "pi":
        cfg = {"providers": {"llama-cpp": {"baseUrl": base, "api": "openai-completions", "apiKey": "none",
                                           "models": [{"id": model}]}}}
        return [f"# ~/.pi/agent/models.json\n{json.dumps(cfg, indent=2)}", f"pi --model {model}"]
    return []


def apps_markdown(info, gguf_file=None):
    """Secțiunea „Folosește în aplicații” pentru un model."""
    r = info.id
    q = quant_tag(gguf_file) if is_gguf(info) else ""
    rows, blocks = [], []
    for key, a in APPS.items():
        try:
            if not a["ok"](info):
                continue
        except Exception:
            continue
        where = "doar macOS" if a["os"] == "mac" else "Linux ✓"
        action = ""
        if a.get("link"):
            url = a["link"](r, gguf_file)
            action = f'<a href="{url}">Deschide în {a["label"]}</a>'
        if a.get("server"):
            action += (" · " if action else "") + f"server `{a['server']}`"
        rows.append(f"| [{a['label']}]({a['docs']}) | {where} | {action or 'comenzi mai jos'} |")
        cmds = a["cmd"](r, q) if a.get("cmd") else agent_cmds(key, r, q) if a.get("agent") else []
        if cmds:
            if a.get("agent"):
                cmds = [f"# 1. Pornește modelul ca server:\nllama-server -hf {r}:{q} --port 8080"] + cmds
            blocks.append(f"**{a['label']}**\n```bash\n" + "\n\n".join(cmds) + "\n```")
    if not rows:
        return "_Nicio aplicație locală de pe Hugging Face nu suportă acest model._"
    head = (f"### 🔌 Folosește în aplicații ({len(rows)})\n"
            + (f"Cuantizare folosită în comenzi: **{q}**"
             + (" (alege un fișier GGUF ca s-o schimbi)" if not gguf_file else "") if q else "") + "\n\n"
            "| aplicație | rulează pe | acțiune |\n|---|---|---|\n")
    return head + "\n".join(rows) + "\n\n" + "\n\n".join(blocks)


# ----------------------------------------------------------------------------- instalate / servere
def installed_status():
    bins = {"ollama": ["ollama"], "llama.cpp": ["llama-server", "llama"], "docker-model-runner": ["docker"],
            "vllm": ["vllm"], "lemonade": ["lemonade", "lemonade-server"], "lmstudio": ["lms"],
            "hermes-agent": ["hermes"], "openclaw": ["openclaw"], "pi": ["pi"]}
    out = {}
    for k, names in bins.items():
        out[k] = next((shutil.which(n) for n in names if shutil.which(n)), None)
    if out.get("docker-model-runner"):
        try:
            ok = subprocess.run(["docker", "model", "version"], capture_output=True, timeout=5).returncode == 0
        except Exception:
            ok = False
        out["docker-model-runner"] = out["docker-model-runner"] if ok else None
    return out


def server_models(base_url, timeout=1.5):
    """Lista modelelor de pe un server compatibil OpenAI, sau None dacă nu răspunde."""
    try:
        r = httpx.get(base_url.rstrip("/") + "/models", timeout=timeout)
        if r.status_code != 200:
            return None
        data = r.json().get("data") or r.json().get("models") or []
        return [d.get("id") or d.get("name") for d in data]
    except Exception:
        return None


SERVER_PRESETS = {a["label"]: a["server"] for a in APPS.values() if a.get("server")}


def scan_servers():
    rows = []
    for label, url in SERVER_PRESETS.items():
        models = server_models(url)
        rows.append([label, url, "🟢 pornit" if models is not None else "⚪ oprit",
                     ", ".join(models[:6]) + (" …" if models and len(models) > 6 else "") if models else ""])
    return rows


def stream_chat(base_url, model, messages, max_tokens, temperature, top_p, api_key=None, extra=None, end=None):
    """Streaming /chat/completions. Yield (delta_text, usage_or_None, delta_reasoning).

    extra = câmpuri în plus în cerere (ex. {"chat_template_kwargs": {"enable_thinking": False}} pentru llama.cpp).
    end["finish"] primește motivul opririi („length” = limita de tokeni)."""
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    body = {"model": model, "messages": messages, "max_tokens": int(max_tokens), "temperature": float(temperature),
            "top_p": float(top_p), "stream": True, "stream_options": {"include_usage": True}, **(extra or {})}
    with httpx.stream("POST", base_url.rstrip("/") + "/chat/completions", json=body, headers=headers,
                      timeout=httpx.Timeout(600, connect=5)) as r:
        if r.status_code != 200:
            r.read()
            raise RuntimeError(f"Server {r.status_code}: {r.text[:300]}")
        for line in r.iter_lines():
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload == "[DONE]":
                break
            chunk = json.loads(payload)
            usage = chunk.get("usage")
            choices = chunk.get("choices") or []
            d = (choices[0].get("delta") or {}) if choices else {}
            if end is not None and choices and choices[0].get("finish_reason"):
                end["finish"] = choices[0]["finish_reason"]
            delta, think = d.get("content"), d.get("reasoning_content") or d.get("reasoning")
            if delta or usage or think:
                yield delta or "", usage, think or ""
