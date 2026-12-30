#!/usr/bin/env python3
"""Generate bloodpie catalog.json the way Pi does (packages/ai/catalog):
provider api/baseUrl from Pi's catalog/providers/*.ts, models from models.dev v2.
Usage: python3 scripts/gen_catalog.py [/path/to/pi-checkout] [/tmp/modelsdev.json]
Writes ./catalog.json: [{id,name,provider,api,base_url,context_window,max_tokens,reasoning,input_micro,output_micro,cache_read_micro,cache_write_micro,prompt_cache_short,prompt_cache_long}]
"""
import json, re, sys, glob, os

pi = sys.argv[1] if len(sys.argv) > 1 else "/tmp/pi"
md_path = sys.argv[2] if len(sys.argv) > 2 else "/tmp/modelsdev.json"

# Scrape hazards: openai.ts's first api literal is the classifier registration,
# not the chat default (openai-responses). gpt-6-luna is the only Decisions model.
CHAT_API_OVERRIDES = {"openai": "openai-responses"}
CLASSIFIER_MODELS = {}

# provider id -> (api, base_url) from Pi provider definitions (first literals win).
# Many definitions pass the base URL as a constant or a helper argument, which
# this scrape cannot see: catalog_endpoints.py holds those, and its check()
# refuses to write a catalog in which a provider has no base URL.
providers = {}
for f in sorted(glob.glob(os.path.join(pi, "packages/ai/catalog/providers/*.ts"))):
    pid = os.path.basename(f)[:-3]
    if pid == "index":
        continue
    src = open(f).read()
    _call = re.search(r'modelsDevModels\(ctx,\s*"[^"]+",\s*\{(.*?)\}\s*\)', src, re.S)
    _call_api = re.search(r'api:\s*"([^"]+)"', _call.group(1)) if _call else None
    api = (_call_api or re.search(r'api:\s*"([^"]+)"', src) or [None, "openai-completions"])[1]
    base = (re.search(r'baseUrl:\s*"([^"]+)"', src) or [None, ""])[1]
    mdm = re.search(r'(?:modelsDevModels|qwenTokenPlanModels|zaiCodingPlanModels)\(ctx,\s*"([^"]+)"', src)
    md_id = mdm.group(1) if mdm else {"vercel-ai-gateway": "vercel"}.get(pid, pid)
    providers[pid] = (CHAT_API_OVERRIDES.get(pid, api), base, md_id)

md = json.load(open(md_path))

# Pi qwen individual plans expose a subset of the team catalog.
_qi = open(os.path.join(pi, "packages/ai/catalog/providers/qwen-token-plan-individual.ts")).read()
_qm = re.search(r"INDIVIDUAL_MODEL_IDS = new Set<string>\(\[(.*?)\]\)", _qi, re.S)
QWEN_INDIVIDUAL_IDS = set(re.findall(r'"([^"]+)"', _qm.group(1))) if _qm else set()

# Pi kimi-coding implied costs (models.dev reports subscription models at 0).
_kc = open(os.path.join(pi, "packages/ai/catalog/providers/kimi-coding.ts")).read()
_kf = open(os.path.join(pi, "packages/ai/catalog/families/kimi.ts")).read()
_k3 = re.search(r"KIMI_K3_COST[^=]*= \{([^}]*)\}", _kf)
def _cost_obj(txt):
    d = {}
    for k in ("input", "output", "cacheRead", "cacheWrite"):
        m2 = re.search(k + r":\s*([0-9.]+)", txt or "")
        d[k] = float(m2.group(1)) if m2 else 0.0
    return d
KIMI_IMPLIED = {}
if _k3:
    for _id in ("k3", "k3-256k"):
        KIMI_IMPLIED[_id] = _cost_obj(_k3.group(1))
for _id, _body in re.findall(r'"([\w.-]+)": \{ input: ([^}]+)\}', _kc):
    KIMI_IMPLIED[_id] = _cost_obj("input: " + _body)
# --- Live provider listings (Pi catalog/sources/{openrouter,vercel-ai-gateway}.ts) ---
import urllib.request
def _fetch_json(url, cache):
    if os.path.exists(cache):
        return json.load(open(cache))
    with urllib.request.urlopen(url, timeout=30) as r:
        data = json.load(r)
    json.dump(data, open(cache, "w"))
    return data

LEVELS = ["minimal", "low", "medium", "high", "xhigh", "max"]
def effort_map(values):
    """Pi getEffortThinkingLevelMap -> (keys, vals, hidden) or None."""
    vals = [v for v in (values or []) if isinstance(v, str)]
    if not vals:
        return None
    sup = set(vals)
    if not any(l in sup for l in LEVELS) and "none" not in sup:
        return None
    keys, out_vals, hidden = [], [], []
    if "none" in sup:
        keys.append("off"); out_vals.append("none")
    else:
        hidden.append("off")
    for l in LEVELS:
        if l in sup:
            keys.append(l); out_vals.append(l)
        else:
            hidden.append(l)
    return keys, out_vals, hidden

def _per_million(x, default=0.0):
    try:
        return float(x) * 1_000_000
    except Exception:
        return float(default) * 1_000_000 if isinstance(default, (int, float)) and default else 0.0

def _micro(x):
    try:
        return max(0, int(round(float(x))))
    except Exception:
        return 0

def _or_cost(pricing):
    p = pricing or {}
    base = (_micro(_per_million(p.get("prompt"))), _micro(_per_million(p.get("completion"))),
            _micro(_per_million(p.get("input_cache_read"))), _micro(_per_million(p.get("input_cache_write"))))
    tiers = []
    for ov in p.get("overrides") or []:
        if ov.get("min_prompt_tokens") is None: continue
        if ov.get("utc_start") is not None or ov.get("utc_end") is not None or ov.get("utc_days") is not None: continue
        tiers.append((int(ov["min_prompt_tokens"]),
                      _micro(_per_million(ov.get("prompt"), base[0] / 1e6)), _micro(_per_million(ov.get("completion"), base[1] / 1e6)),
                      _micro(_per_million(ov.get("input_cache_read"), base[2] / 1e6)), _micro(_per_million(ov.get("input_cache_write"), base[3] / 1e6))))
    return base, tiers

def _tier_fields(tiers):
    if not tiers:
        return {}
    return {"tier_above": [t[0] for t in tiers], "tier_in": [t[1] for t in tiers],
            "tier_out": [t[2] for t in tiers], "tier_cr": [t[3] for t in tiers], "tier_cw": [t[4] for t in tiers]}

def _or_thinking_map(reasoning):
    if not reasoning:
        return None
    efforts = reasoning.get("supported_efforts")
    if not efforts:
        return ([], [], ["off"]) if reasoning.get("mandatory") is True else None
    m = effort_map(efforts)
    if m is None:
        return ([], [], ["off"]) if reasoning.get("mandatory") is True else None
    keys, vals, hidden = m
    if reasoning.get("mandatory") is True:
        if "off" in keys:
            i = keys.index("off"); keys.pop(i); vals.pop(i)
        if "off" not in hidden: hidden.append("off")
    else:
        if "off" not in keys and "off" in hidden:
            hidden.remove("off"); keys.insert(0, "off"); vals.insert(0, "none")
    return keys, vals, hidden

def build_openrouter():
    listed = _fetch_json("https://openrouter.ai/api/v1/models", "/tmp/or-models.json").get("data") or []
    image_listed = _fetch_json("https://openrouter.ai/api/v1/models?output_modalities=image", "/tmp/or-images.json").get("data") or []
    decision_listed = _fetch_json("https://openrouter.ai/api/v1/models?output_modalities=decisions", "/tmp/or-decisions.json").get("data") or []
    chat, imgs, clfs = [], [], []
    for m in listed:
        params = m.get("supported_parameters") or []
        if "tools" not in params:
            continue
        arch = m.get("architecture") or {}
        anth = bool(re.match(r"^~?anthropic/", m["id"])) and not m["id"].endswith(":batch")
        base, tiers = _or_cost(m.get("pricing"))
        e = {"id": m["id"], "name": m.get("name") or m["id"], "provider": "openrouter",
             "api": "anthropic-messages" if anth else "openai-completions",
             "base_url": "https://openrouter.ai/api" if anth else "https://openrouter.ai/api/v1",
             "reasoning": "reasoning" in params,
             "input_images": "image" in str(arch.get("modality") or ""),
             "context_window": int((m.get("top_provider") or {}).get("context_length") or m.get("context_length") or 4096),
             "max_tokens": int((m.get("top_provider") or {}).get("max_completion_tokens") or 4096),
             "input_micro": base[0], "output_micro": base[1], "cache_read_micro": base[2], "cache_write_micro": base[3],
             "prompt_cache_short": 0, "prompt_cache_long": 0}
        e.update(_tier_fields(tiers))
        tm = _or_thinking_map(m.get("reasoning"))
        if tm:
            e["thinking_map_keys"], e["thinking_map_vals"], e["thinking_hidden"] = tm
        chat.append(e)
    # Router aliases (catalog/providers/openrouter.ts ROUTER_MODELS)
    if not any(e["id"] == "openrouter/fusion" for e in chat):
        chat.append({"id": "openrouter/fusion", "name": "OpenRouter: Fusion", "provider": "openrouter",
                     "api": "openai-completions", "base_url": "https://openrouter.ai/api/v1",
                     "reasoning": True, "input_images": False, "context_window": 1000000, "max_tokens": 30000,
                     "input_micro": 0, "output_micro": 0, "cache_read_micro": 0, "cache_write_micro": 0,
                     "prompt_cache_short": 0, "prompt_cache_long": 0})
    seen = set()
    for m in image_listed:
        if m["id"] in seen: continue
        arch = m.get("architecture") or {}
        out_mods = [x for x in (arch.get("output_modalities") or []) if x in ("text", "image")]
        if "image" not in out_mods: continue
        seen.add(m["id"])
        eps = m.get("endpoints") or []
        uses_images = "/api/v1/images" in eps and "/api/v1/chat/completions" not in eps
        base, tiers = _or_cost(m.get("pricing"))
        out_micro = _micro(_per_million((m.get("pricing") or {}).get("image_output"), base[1] / 1e6)) if (m.get("pricing") or {}).get("image_output") is not None else base[1]
        e = {"id": m["id"], "name": m.get("name") or m["id"], "provider": "openrouter",
             "api": "openrouter-images" if uses_images else "openrouter-chat-images",
             "base_url": "https://openrouter.ai/api/v1", "context_window": 0, "max_tokens": 1, "reasoning": False,
             "input_images": "image" in (arch.get("input_modalities") or []),
             "output_text": "text" in out_mods,
             "input_micro": base[0], "output_micro": out_micro, "cache_read_micro": base[2], "cache_write_micro": base[3],
             "prompt_cache_short": 0, "prompt_cache_long": 0}
        e.update(_tier_fields(tiers))
        imgs.append(e)
    seen = set()
    for m in decision_listed:
        if m["id"] in seen: continue
        arch = m.get("architecture") or {}
        if "decisions" not in (arch.get("output_modalities") or []): continue
        seen.add(m["id"])
        base, tiers = _or_cost(m.get("pricing"))
        e = {"id": m["id"], "name": m.get("name") or m["id"], "provider": "openrouter",
             "api": "typesafe-system-one", "base_url": "https://openrouter.ai/api/v1",
             "context_window": int((m.get("top_provider") or {}).get("context_length") or m.get("context_length") or 4096),
             "max_tokens": 1, "reasoning": False,
             "input_images": "image" in (arch.get("input_modalities") or []),
             "compat_image_input": "state-image-urls", "image_optin": "false",
             "input_micro": base[0], "output_micro": base[1], "cache_read_micro": base[2], "cache_write_micro": base[3],
             "prompt_cache_short": 0, "prompt_cache_long": 0}
        e.update(_tier_fields(tiers))
        clfs.append(e)
    return chat, imgs, clfs

def _vg_cost(pricing):
    p = pricing or {}
    base = (_micro(_per_million(p.get("input"))), _micro(_per_million(p.get("output"))),
            _micro(_per_million(p.get("input_cache_read"))), _micro(_per_million(p.get("input_cache_write"))))
    fields = [("input", "input_tiers", 0), ("output", "output_tiers", 1),
              ("cacheRead", "input_cache_read_tiers", 2), ("cacheWrite", "input_cache_write_tiers", 3)]
    starts = sorted({int(b["min"]) for _, tk, _i in fields for b in (p.get(tk) or []) if b.get("min") is not None and b["min"] > 0})
    tiers = []
    for start in starts:
        rates = list(base)
        for _rate, tk, idx in fields:
            for b in p.get(tk) or []:
                if (b.get("min") or 0) <= start and (b.get("max") is None or start < b["max"]):
                    if b.get("cost") is not None:
                        rates[idx] = _micro(_per_million(b["cost"]))
                    break
        tiers.append((start - 1, rates[0], rates[1], rates[2], rates[3]))
    return base, tiers

def build_vercel():
    items = _fetch_json("https://ai-gateway.vercel.sh/v1/models", "/tmp/vg-models.json").get("data") or []
    chat, clfs = [], []
    for m in items:
        if m.get("type") == "evaluation":
            p = m.get("pricing") or {}
            clfs.append({"id": m["id"], "name": m.get("name") or m["id"], "provider": "vercel-ai-gateway",
                         "api": "typesafe-system-one", "base_url": "https://ai-gateway.vercel.sh/typesafe/v1",
                         "context_window": int(m.get("context_window") or 4096), "max_tokens": 1, "reasoning": False,
                         "input_micro": _micro(_per_million(p.get("input"))), "output_micro": _micro(_per_million(p.get("output"))),
                         "cache_read_micro": 0, "cache_write_micro": 0, "prompt_cache_short": 0, "prompt_cache_long": 0})
            continue
        tags = m.get("tags") or []
        if "tool-use" not in tags:
            continue
        base, tiers = _vg_cost(m.get("pricing"))
        e = {"id": m["id"], "name": m.get("name") or m["id"], "provider": "vercel-ai-gateway",
             "api": "anthropic-messages", "base_url": "https://ai-gateway.vercel.sh",
             "reasoning": "reasoning" in tags, "input_images": "vision" in tags,
             "allow_empty_signature": True,
             "context_window": int(m.get("context_window") or 4096), "max_tokens": int(m.get("max_tokens") or 4096),
             "input_micro": base[0], "output_micro": base[1], "cache_read_micro": base[2], "cache_write_micro": base[3],
             "prompt_cache_short": 0, "prompt_cache_long": 0}
        e.update(_tier_fields(tiers))
        chat.append(e)
    return chat, clfs

OR_CHAT, OR_IMAGES, OR_CLF = build_openrouter()
VG_CHAT, VG_CLF = build_vercel()

out = []
_MD_EFFORT = {}
for pid, (api, base, md_id) in sorted(providers.items()):
    if pid in ("openrouter", "vercel-ai-gateway", "azure"):
        continue  # built from live listings / rebased provider rows below (Pi catalog)
    entry = md.get(md_id)
    if not entry:
        continue
    for mid, m in sorted(entry.get("models", {}).items()):
        if pid in ("qwen-token-plan-individual", "qwen-token-plan-individual-cn") and mid not in QWEN_INDIVIDUAL_IDS:
            continue
        caps = m.get("capabilities", {}) or {}
        if m.get("type", "chat") != "chat":
            continue
        if pid in ("opencode", "opencode-go") and mid == "gpt-5.3-codex-spark":
            continue
        if pid == "openai" and mid == "gpt-5.6":
            continue
        if pid == "xai" and mid in ("grok-4.20-0309-non-reasoning", "grok-4.20-0309-reasoning"):
            continue
        if pid in ("minimax", "minimax-cn") and mid in ("MiniMax-M2", "MiniMax-M2.1", "MiniMax-M2.5", "MiniMax-M2.5-highspeed"):
            continue
        if pid == "google-vertex" and not mid.startswith("gemini-"):
            continue
        # Pi per-provider filters: protocol (openai ships Responses only)
        # and skipDeprecated for the providers that opt in.
        if pid == "openai" and "responses" not in (m.get("api") or {}):
            continue
        if pid in ("ant-ling", "baseten", "github-copilot", "groq", "opencode", "opencode-go", "together", "xiaomi", "xiaomi-token-plan-ams", "xiaomi-token-plan-cn", "xiaomi-token-plan-sgp") or pid.startswith("qwen-token-plan"):
            if m.get("status") == "deprecated":
                continue
        if not ((caps.get("tools") or {}).get("supported")):
            continue
        if pid == "amazon-bedrock" and (mid == "anthropic.claude-opus-5" or mid.startswith("ai21.jamba") or mid.startswith("mistral.mistral-7b-instruct-v0")):
            continue  # Pi bedrock include() exclusions
        lim = m.get("limit", {}) or {}
        cost = ((m.get("cost") or {}).get("text") or {})
        def price(x):
            try:
                return max(0, int(round(float(x) * 1_000_000)))
            except Exception:
                return 0
        cache = ((cost.get("input") or {}).get("cache") or {}) if isinstance(cost.get("input"), dict) else {}
        write = cache.get("write", 0)
        if isinstance(write, dict):
            write = write.get("5m", next(iter(write.values()), 0))
        tiers = {"anthropic": (300, 3600), "github-copilot": (300, 3600)}.get(pid, (0, 0))
        imp = KIMI_IMPLIED.get(mid, {}) if pid == "kimi-coding" else {}
        out.append({
            "id": mid,
            "name": m.get("name", mid),
            "provider": pid,
            "api": CLASSIFIER_MODELS.get((pid, mid), api),
            "base_url": base,
            "context_window": int(lim.get("context", 128000) or 128000),
            "max_tokens": int(lim.get("output", 16384) or 16384),
            "reasoning": bool(((caps.get("reasoning") or {}).get("supported"))),
            "input_micro": price((cost.get("input") or {}).get("price", 0) if isinstance(cost.get("input"), dict) else 0) or price(imp.get("input", 0)),
            "output_micro": price((cost.get("output") or {}).get("price", 0) if isinstance(cost.get("output"), dict) else 0) or price(imp.get("output", 0)),
            "cache_read_micro": price(cache.get("read", 0)) or price(imp.get("cacheRead", 0)),
            "cache_write_micro": price(write) or price(imp.get("cacheWrite", 0)),
            "prompt_cache_short": tiers[0],
            "prompt_cache_long": tiers[1],
            "input_images": any(str(x).startswith("image") for x in ((m.get("modalities") or {}).get("input") or [])),
            "no_eager_streaming": pid in ("fireworks", "github-copilot"),
            "no_reasoning_replay": "moonshotai.kimi-k3" in mid,
            "allow_empty_signature": pid == "fireworks" or (pid == "opencode" and mid == "qwen3.8-flash"),
            "session_affinity": ("openai-nosession" if pid == "opencode" else "openai" if pid in ("baseten", "cloudflare-ai-gateway", "cloudflare-workers-ai", "fireworks") else ""),
            "strict_mode": pid in ("ant-ling", "azure", "baseten", "cloudflare-ai-gateway", "cloudflare-workers-ai", "deepseek", "fireworks", "github-copilot", "huggingface", "kimi-coding", "opencode", "opencode-go", "xiaomi", "zai", "zai-coding-cn") or pid.startswith("qwen-token-plan") or pid.startswith("xiaomi-token-plan"),
        })
        if pid in ("opencode", "opencode-go"):
            # API + base URL from the protocol models.dev lists (Pi opencodeApi).
            _apis = m.get("api") or {}
            _served = None
            for _proto, _api_name in (("responses", "openai-responses"), ("messages", "anthropic-messages"), ("generate-content", "google-generative-ai"), ("chat-completions", "openai-completions")):
                if _proto in _apis:
                    _served = (_api_name, (_apis[_proto] or {}).get("base_url") or base)
                    if _proto == "messages":
                        _served = (_api_name, re.sub(r"/v1/?$", "", _served[1]))
                    break
            if _served is None:
                out.pop()
                continue
            out[-1]["api"], out[-1]["base_url"] = _served
            if mid in ("claude-opus-4-6", "claude-sonnet-4-6"):
                out[-1]["context_window"] = 1000000
            if mid == "gpt-5.4":
                out[-1]["context_window"], out[-1]["max_tokens"] = 272000, 128000
        # Pi applies effort thinking-level maps only for selected providers.
        if pid == "amazon-bedrock":
            out[-1]["base_url"] = "https://bedrock-runtime.eu-central-1.amazonaws.com" if mid.startswith("eu.") else "https://bedrock-runtime.us-east-1.amazonaws.com"
        _effort = ((caps.get("reasoning") or {}).get("effort"))
        if _effort:
            _MD_EFFORT[(pid, mid)] = _effort
        _is_zai = pid in ("zai", "zai-coding-cn")
        _is_qwen_plan = pid.startswith("qwen-token-plan")
        _is_xiaomi = pid == "xiaomi" or pid.startswith("xiaomi-token-plan")
        _is_kimi_k3 = bool(re.match(r"^kimi-k3(\.\d+)?(-|$)", mid))
        if pid in ("moonshotai", "moonshotai-cn") and _is_kimi_k3:
            out[-1]["cache_write_micro"] = 0
            out[-1]["thinking_format"] = "openai"
        if _is_zai:
            out[-1]["thinking_format"] = "zai"
            out[-1]["tool_stream"] = True
        if _is_qwen_plan:
            out[-1]["thinking_format"] = "qwen"
        if _is_xiaomi:
            out[-1]["thinking_format"] = "deepseek"
            if out[-1]["reasoning"]:
                out[-1]["thinking_map_keys"] = ["off", "high"]
                out[-1]["thinking_map_vals"] = ["off", "high"]
                out[-1]["thinking_hidden"] = ["minimal", "low", "medium", "xhigh", "max"]
        if pid == "baseten" and mid == "zai-org/GLM-5.2":
            out[-1]["input_images"] = False
        _want_map = pid in ("baseten", "fireworks", "minimax", "minimax-cn", "google", "google-vertex", "mistral") or _is_zai or _is_qwen_plan or out[-1]["api"] == "google-generative-ai" or (pid == "opencode-go" and mid == "deepseek-v4.1-flash") or \
            (pid == "amazon-bedrock" and any(f in mid for f in ("moonshotai.kimi-k3", "zai.glm-5.3"))) or \
            (pid == "kimi-coding" and ("k3" in mid))
        if _want_map:
            _tm = effort_map(_effort) if _effort else None
            if _tm:
                # qwen plans: enable_thinking toggles off, so a toggle
                # restores off even without a "none" effort value.
                if _is_qwen_plan and "off" in _tm[2] and ((caps.get("reasoning") or {}).get("toggle")):
                    _tm[2].remove("off")
                if pid == "kimi-coding":
                    _keys, _vals, _hidden = list(_tm[0]), list(_tm[1]), list(_tm[2])
                    if "off" in _keys:
                        _oi = _keys.index("off"); _keys.pop(_oi); _vals.pop(_oi)
                    if "off" not in _hidden:
                        _hidden.append("off")
                    _tm = (_keys, _vals, _hidden)
                out[-1]["thinking_map_keys"], out[-1]["thinking_map_vals"], out[-1]["thinking_hidden"] = _tm
            elif pid in ("google", "google-vertex") and ("gemma-4" in mid or "gemma4" in mid):
                out[-1]["thinking_map_keys"] = ["minimal", "high"]
                out[-1]["thinking_map_vals"] = ["MINIMAL", "HIGH"]
                out[-1]["thinking_hidden"] = ["off", "low", "medium"]
            elif _is_qwen_plan:
                _budget = ((caps.get("reasoning") or {}).get("budget") or {})
                if mid == "glm-5.1":
                    out[-1]["thinking_map_keys"] = ["high", "max"]
                    out[-1]["thinking_map_vals"] = ["high", "max"]
                    out[-1]["thinking_hidden"] = ["minimal", "low", "medium", "xhigh"]
                elif isinstance(_budget, dict) and _budget.get("max") is not None:
                    out[-1]["thinking_budget_field"] = "thinking_budget"

# openai-codex: explicit inline list in Pi (models.dev does not carry it).
_cx = open(os.path.join(pi, "packages/ai/catalog/providers/openai-codex.ts")).read()
_oa = open(os.path.join(pi, "packages/ai/catalog/families/openai.ts")).read()
_oa_costs = {}
for _id, _body in re.findall(r'"([\w.-]+)": \{ input: ([^}]+)\}', _oa):
    _oa_costs[_id] = _cost_obj("input: " + _body)
def _price2(x):
    try:
        return max(0, int(round(float(x) * 1_000_000)))
    except Exception:
        return 0
for _id, _name, _ctx in re.findall(r'\{ id: "([^"]+)", name: "([^"]+)", contextWindow: (\d+) \}', _cx):
    _c = _oa_costs.get(_id, {})
    out.append({"id": _id, "name": _name, "provider": "openai-codex", "api": "openai-codex-responses",
                "base_url": "https://chatgpt.com/backend-api", "context_window": int(_ctx),
                "max_tokens": 128000, "reasoning": True,
                "input_micro": _price2(_c.get("input", 0)), "output_micro": _price2(_c.get("output", 0)),
                "cache_read_micro": _price2(_c.get("cacheRead", 0)), "cache_write_micro": _price2(_c.get("cacheWrite", 0)),
                "prompt_cache_short": 0, "prompt_cache_long": 0})

for mid, name in [("gemini-helium", "Gemini Helium"), ("gemini-4-hydrogen", "Gemini Hydrogen"), ("gemini-4-neon", "Gemini Neon"), ("gemini-4-carbon", "Gemini Carbon"), ("gemini-3.5-flash-lite", "Gemini 3.5 Flash-Lite")]:
    out.append({"id": mid, "name": name, "provider": "google-ai-ultra", "api": "google-interactions",
                "base_url": "https://generativelanguage.googleapis.com/v1beta", "context_window": 1048576,
                "max_tokens": 65536, "reasoning": True, "input_micro": 0, "output_micro": 0,
                "cache_read_micro": 0, "cache_write_micro": 0, "prompt_cache_short": 0, "prompt_cache_long": 0})
ADAPTIVE = ["opus-4-6","opus-4.6","opus-4-7","opus-4.7","opus-4-8","opus-4.8","opus-5","opus.5","sonnet-4-6","sonnet-4.6","sonnet-5","sonnet.5","haiku-5","haiku.5","fable-5","mythos-5"]
XHIGH = ["opus-4-7","opus-4.7","opus-4-8","opus-4.8","opus-5","opus.5","sonnet-5","sonnet.5","haiku-5","fable-5"]
MAXONLY = ["opus-4-6","opus-4.6","sonnet-4-6","sonnet-4.6"]
TEMPNO = ["opus-4-7","opus-4.7","opus-4-8","opus-4.8","opus-5","opus.5","sonnet-5","sonnet.5","haiku-5-5","haiku-5.5"]
def family_flags(mid, api):
    has = lambda frags: any(f in mid for f in frags)
    latest = bool(re.match(r"^~anthropic/claude-[a-z]+-latest$", mid))
    return {"adaptive_thinking": api == "anthropic-messages" and (has(ADAPTIVE) or latest),
            "effort_xhigh": has(XHIGH), "effort_max": has(XHIGH) or has(MAXONLY),
            "temp_unsupported": has(TEMPNO)}
# --- Classifier (decision) models: Pi modelsDevClassifiers + inline lists ---
SYS1 = "typesafe-system-one"
SYS1_CF = "cloudflare-workers-ai-system-one"
DEC = "openai-decisions"
def _clf(mid, name, pid, api, base, ctx, cost_in=0, cost_out=0, cr=0, cw=0):
    return {"id": mid, "name": name, "provider": pid, "api": api, "base_url": base,
            "context_window": ctx, "max_tokens": 1, "reasoning": False,
            "input_micro": price(cost_in), "output_micro": price(cost_out),
            "cache_read_micro": price(cr), "cache_write_micro": price(cw),
            "prompt_cache_short": 0, "prompt_cache_long": 0}
def _md_decisions(md_id, proto_key=None):
    prov = md.get(md_id) or {}
    res = []
    for mid, m in sorted((prov.get("models") or {}).items()):
        if m.get("type") != "decision": continue
        ctx = ((m.get("limit") or {}).get("input")) or ((m.get("limit") or {}).get("context")) or 0
        if not ctx: continue
        apis = m.get("api") or {}
        if proto_key and proto_key not in apis: continue
        res.append((mid, m))
    return res
def _md_cost(m):
    text_cost = ((m.get("cost") or {}).get("text") or {})
    ci = (text_cost.get("input") or {}); co = (text_cost.get("output") or {})
    return (ci.get("price", 0) if isinstance(ci, dict) else 0,
            co.get("price", 0) if isinstance(co, dict) else 0)
classifiers = []
# modelsDevClassifiers-driven providers (source md id, protocol key, our api, base override)
_CLF_SOURCES = [
    ("baseten", "baseten", "systemone", "https://inference.baseten.co/v1"),
    ("cloudflare-workers-ai", "cloudflare-workers-ai", "workers-ai-run", ""),
    ("opencode", "opencode", "systemone", "https://opencode.ai/zen/v1"),
    ("opencode-go", "opencode-go", "systemone", "https://opencode.ai/zen/go/v1"),
]
_CLEF_MAX_IMAGES = {
    "@cf/cloudflare/clef-2": 32,
    "@cf/cloudflare/clef": 4,
    "@cf/cloudflare/clef-flash": 4,
    "@cf/cloudflare/clef-omni": 4,
}
for pid, src_id, proto, base in _CLF_SOURCES:
    for mid, m in _md_decisions(src_id, proto):
        if pid == "cloudflare-workers-ai" and not mid.startswith("@cf/cloudflare/clef"): continue
        ci, co = _md_cost(m)
        ctx = (m.get("limit") or {}).get("input") or (m.get("limit") or {}).get("context") or 32768
        if mid == "@cf/cloudflare/clef-omni": ctx = 64000
        e = _clf(mid, m.get("name") or mid, pid, SYS1_CF if pid == "cloudflare-workers-ai" else SYS1, base, ctx, ci, co)
        e["input_images"] = any(str(x).startswith("image") for x in ((m.get("modalities") or {}).get("input") or []))
        if pid == "cloudflare-workers-ai" and mid in _CLEF_MAX_IMAGES:
            e["image_max_per_request"] = _CLEF_MAX_IMAGES[mid]
        classifiers.append(e)
# cloudflare inline Jev models (catalog/providers/cloudflare-workers-ai.ts)
for mid, name in [("typesafe/jev", "Jev"), ("typesafe/jev-1.14.0", "Jev 1.14")]:
    _cj = _clf(mid, name, "cloudflare-workers-ai", SYS1_CF, "", 32000, 0.042)
    _cj["input_images"] = True
    _cj["compat_image_input"] = "assets"
    classifiers.append(_cj)
# openai + copilot Decisions models (Pi inline; costs from Pi OPENAI_DECISIONS_COST family table where known)
# --- Image models: OpenRouter (Pi's built-in image source) from models.dev ---
images = list(OR_IMAGES)
classifiers.extend(OR_CLF)
classifiers.extend(VG_CLF)
classifiers.append(_clf("gpt-6-luna", "GPT-6 Luna", "openai", DEC, "https://api.openai.com/v1", 922000))
classifiers.append(_clf("gpt-6-luna-decisions", "GPT-6 Luna Decisions", "github-copilot", DEC, "https://api.individual.githubcopilot.com", 872000))
classifiers.append(_clf("microsoft-decision-1", "Microsoft-Decision-1", "github-copilot", SYS1, "https://api.individual.githubcopilot.com", 32768, 0.042))
out.extend(OR_CHAT)
out.extend(VG_CHAT)

# --- Anthropic family rules (catalog/families/anthropic.ts + providers/anthropic.ts) ---
import re as _re
MODELS_55 = {"claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-6", "claude-sonnet-5-6"}
ONE_M = {"claude-opus-4-6", "claude-sonnet-4-6"}
LEVELS_55 = (["low", "medium", "high", "xhigh", "max"], ["low", "medium", "high", "xhigh", "max"], ["minimal"])
_anth_md = (md.get("anthropic") or {}).get("models") or {}
def _anthropic_norm(mid):
    x = mid.lower()
    x = _re.sub(r"^~?anthropic/", "", x)
    x = _re.sub(r"[-:](batch|fast)$", "", x)
    return _re.sub(r"(\d)\.(\d)", r"\1-\2", x)
def _cannot_turn_off(e, canonical):
    cid = canonical or ("anthropic/" + _anthropic_norm(e["id"]))
    if not cid.startswith("anthropic/"):
        return False
    entry = _anth_md.get(cid[len("anthropic/"):])
    if not entry:
        return False
    reasoning = (entry.get("capabilities") or {}).get("reasoning") or {}
    if not reasoning.get("supported"):
        return False
    return not reasoning.get("toggle")
# canonical ids for models.dev-sourced rows
_canon = {}
for _pid_entry in md.values():
    for _mid, _mm in ((_pid_entry or {}).get("models") or {}).items():
        if _mm.get("canonical_id"):
            _canon[_mid] = _mm["canonical_id"]
for e in out:
    if e["api"] != "anthropic-messages":
        continue
    if e["provider"] == "anthropic" and e["id"] in MODELS_55:
        e["thinking_map_keys"], e["thinking_map_vals"], e["thinking_hidden"] = list(LEVELS_55[0]), list(LEVELS_55[1]), list(LEVELS_55[2])
    if e["provider"] == "github-copilot" and e["id"] == "claude-opus-5.5":
        e["thinking_map_keys"], e["thinking_map_vals"], e["thinking_hidden"] = list(LEVELS_55[0]), list(LEVELS_55[1]), list(LEVELS_55[2])
    if e["provider"] == "anthropic" and e["id"] in ONE_M:
        e["context_window"] = 1000000
    if _cannot_turn_off(e, _canon.get(e["id"])):
        hidden = list(e.get("thinking_hidden") or [])
        if "off" not in hidden:
            hidden.append("off")
        e["thinking_hidden"] = hidden
        keys = list(e.get("thinking_map_keys") or []); vals = list(e.get("thinking_map_vals") or [])
        if "off" in keys:
            i = keys.index("off"); keys.pop(i); vals.pop(i)
            e["thinking_map_keys"], e["thinking_map_vals"] = keys, vals
def _mid_effort(mid):
    x = mid.lower()
    return bool(_re.match(r"^claude-opus-5([.-][56])?(-\d{8})?$", x) or _re.match(r"^claude-sonnet-5[.-][56](-\d{8})?$", x)
        or _re.match(r"^claude-haiku-5[.-]5(-\d{8})?$", x) or _re.match(r"^claude-(fable|mythos)-5[.-][12](-\d{8})?$", x))
_FALLBACKS = {"claude-fable-5": ["claude-opus-4-8", "claude-opus-5"],
              "claude-fable-5-2": ["claude-opus-4-8", "claude-opus-5"],
              "claude-opus-5": ["claude-opus-4-8"]}
_anth_ids = {e["id"] for e in out if e["provider"] == "anthropic"}
for e in out:
    if e["provider"] != "anthropic" or e["id"] not in _FALLBACKS:
        continue
    fbs = _FALLBACKS[e["id"]]
    if _mid_effort(_anthropic_norm(e["id"])):
        fbs = [f for f in fbs if _mid_effort(f)]
    fbs = [f for f in fbs if f in _anth_ids]
    if fbs:
        e["fallback_models"] = fbs
# addMissing inline Anthropic models (not yet on models.dev)
_have = {e["id"] for e in out if e["provider"] == "anthropic"}
if "claude-fable-5-2" not in _have:
    out.append({"id": "claude-fable-5-2", "name": "Claude Fable 5.2", "provider": "anthropic",
                "api": "anthropic-messages", "base_url": "https://api.anthropic.com",
                "context_window": 1000000, "max_tokens": 128000, "reasoning": True, "input_images": True,
                "input_micro": 8000000, "output_micro": 40000000, "cache_read_micro": 200000, "cache_write_micro": 10000000,
                "prompt_cache_short": 300, "prompt_cache_long": 3600, "thinking_hidden": ["off"],
                "fallback_models": ["claude-opus-5"] if "claude-opus-5" in _have else []})
if "claude-sonnet-5-6" not in _have:
    out.append({"id": "claude-sonnet-5-6", "name": "Claude Sonnet 5.6", "provider": "anthropic",
                "api": "anthropic-messages", "base_url": "https://api.anthropic.com",
                "context_window": 1000000, "max_tokens": 128000, "reasoning": True, "input_images": True,
                "input_micro": 2000000, "output_micro": 10000000, "cache_read_micro": 100000, "cache_write_micro": 2500000,
                "prompt_cache_short": 300, "prompt_cache_long": 3600,
                "thinking_map_keys": list(LEVELS_55[0]), "thinking_map_vals": list(LEVELS_55[1]), "thinking_hidden": ["minimal", "off"]})

_oa_fam = open(os.path.join(pi, "packages/ai/catalog/families/openai.ts")).read()
_std_block = re.search(r"OPENAI_STANDARD_COSTS[^=]*= \{(.*?)\};", _oa_fam, re.S)
OPENAI_STD = {}
if _std_block:
    for _id, _body in re.findall(r'"([\w.-]+)": \{ input: ([^}]+)\}', _std_block.group(1)):
        OPENAI_STD[_id] = _cost_obj("input: " + _body)
# --- Muse per-model APIs (catalog/providers/github-copilot.ts) ---
_EXT_CTX = {"claude-opus-4.8", "claude-opus-5.5", "claude-sonnet-4.6", "claude-sonnet-5",
            "gpt-5.3-codex", "gpt-6-astra", "gpt-6-luna", "gpt-6-sol"}
def _copilot_api(mid):
    if re.match(r"^claude-(haiku|sonnet|opus|fable)-[45]([.-]|$)", mid):
        return "anthropic-messages"
    if re.match(r"^(gpt-|grok-|oswe|mai-)", mid):
        return "openai-responses"
    return "openai-completions"
for e in out:
    if e["provider"] != "github-copilot":
        continue
    e["api"] = _copilot_api(e["id"])
    if e["id"] in _EXT_CTX:
        e["context_window"] = 1000000
if not any(e["provider"] == "github-copilot" and e["id"] == "gpt-6-luna" for e in out):
    _std = globals().get("OPENAI_STD", {}).get("gpt-6-luna")
    out.append({"id": "gpt-6-luna", "name": "GPT-6 Luna", "provider": "github-copilot",
                "api": "openai-responses", "base_url": "https://api.individual.githubcopilot.com",
                "context_window": 1000000, "max_tokens": 128000, "reasoning": True, "input_images": True,
                "input_micro": _price2(_std.get("input", 0)) if _std else 0, "output_micro": _price2(_std.get("output", 0)) if _std else 0,
                "cache_read_micro": _price2(_std.get("cacheRead", 0)) if _std else 0,
                "cache_write_micro": _price2(_std.get("cacheWrite", 0)) if _std else 0,
                "prompt_cache_short": 0, "prompt_cache_long": 0})

# --- Family rules post-pass (catalog/build.ts applies these to every model) ---
def _merge_thinking(e, mapping):
    keys = list(e.get("thinking_map_keys") or [])
    vals = list(e.get("thinking_map_vals") or [])
    hidden = list(e.get("thinking_hidden") or [])
    for lvl, val in mapping.items():
        if val is None:
            if lvl in keys:
                i = keys.index(lvl); keys.pop(i); vals.pop(i)
            if lvl not in hidden:
                hidden.append(lvl)
        else:
            if lvl in hidden:
                hidden.remove(lvl)
            if lvl in keys:
                vals[keys.index(lvl)] = val
            else:
                keys.append(lvl); vals.append(val)
    if keys:
        e["thinking_map_keys"], e["thinking_map_vals"] = keys, vals
    if hidden:
        e["thinking_hidden"] = hidden

# --- Azure: OpenAI responses models rebadged + DeepSeek V4 Pro (providers/azure.ts) ---
_CTX_OVERRIDES = {"gpt-5.4": 1050000, "gpt-5.5": 1050000, "gpt-5.6-luna": 1050000, "gpt-5.6-sol": 1050000,
                  "gpt-5.6-terra": 1050000, "gpt-6-astra": 1050000, "gpt-6-luna": 1050000, "gpt-6-sol": 1050000,
                  "gpt-6.1-sol": 1050000, "gpt-6.1-terra": 1050000, "gpt-6.2-astra": 1050000, "gpt-6.2-sol": 1050000}
for _src in list(out):
    if _src["provider"] == "openai" and _src["api"] == "openai-responses":
        _az = dict(_src)
        _az["api"] = "azure-openai-responses"
        _az["provider"] = "azure"
        _az["base_url"] = ""
        if _az["id"] in _CTX_OVERRIDES:
            _az["context_window"] = _CTX_OVERRIDES[_az["id"]]
        out.append(_az)
        if ("openai", _az["id"]) in _MD_EFFORT:
            _MD_EFFORT[("azure", _az["id"])] = _MD_EFFORT[("openai", _az["id"])]
for _src in list(out):
    if _src["provider"] == "deepseek" and _src["id"] == "deepseek-v4-pro":
        _az = dict(_src)
        _az["provider"] = "azure"
        _az["base_url"] = ""
        _az["input_micro"], _az["output_micro"] = 1925000, 3828000
        _az["cache_read_micro"], _az["cache_write_micro"] = 165000, 0
        pass  # format decided by DeepSeek family rules, then azure finalize below
        out.append(_az)
        if ("deepseek", _az["id"]) in _MD_EFFORT:
            _MD_EFFORT[("azure", _az["id"])] = _MD_EFFORT[("deepseek", _az["id"])]

# --- applyModelsDevEffort: native-effort models take models.dev effort maps ---
_RESP_APIS = {"openai-responses", "azure-openai-responses", "openai-codex-responses"}
_NO_EFFORT_PROVIDERS = ("xai", "zai", "zai-coding-cn", "together", "cloudflare-ai-gateway", "nvidia", "ant-ling")
def _sends_native_effort(e):
    if e["api"] == "anthropic-messages":
        return any(f in e["id"] for f in ADAPTIVE) or bool(re.match(r"^~anthropic/claude-[a-z]+-latest$", e["id"]))
    if e["api"] in _RESP_APIS:
        return True
    if e["api"] != "openai-completions":
        return False
    fmt = e.get("thinking_format") or ""
    if "deepseek-v4" in e["id"] and not e["provider"].startswith("qwen-token-plan"):
        return False  # DeepSeek compat rules set the deepseek format first
    if fmt and fmt != "openai":
        return False
    if e["provider"] in _NO_EFFORT_PROVIDERS:
        return False
    if e["provider"].startswith("moonshotai") and not re.match(r"^kimi-k3(\.\d+)?(-|$)", e["id"]):
        return False
    if e["provider"] in ("deepseek",):  # detected deepseek format
        return False
    return True
for e in out:
    _vals = _MD_EFFORT.get((e["provider"], e["id"]))
    if _vals and _sends_native_effort(e):
        _tm = effort_map(_vals)
        if _tm:
            _m = {}
            for _k, _v in zip(_tm[0], _tm[1]):
                _m[_k] = _v
            for _h in _tm[2]:
                _m[_h] = None
            _merge_thinking(e, _m)

_GPT6_IDS = {"gpt-6-astra", "gpt-6-sol", "gpt-6-luna", "gpt-6.1-sol", "gpt-6.1-terra", "gpt-6.2-astra", "gpt-6.2-sol", "gpt-6.3-astra"}
_GPT6_NO_NONE = {"gpt-6-astra", "gpt-6.1-sol", "gpt-6.2-astra", "gpt-6.2-sol", "gpt-6.3-astra"}
def _xhigh_ok(mid):
    return any(f in mid for f in ("gpt-5.2", "gpt-5.3", "gpt-5.4", "gpt-5.5", "gpt-5.6", "gpt-6"))
for e in out:
    mid, api, pid = e["id"], e["api"], e["provider"]
    # OpenAI family
    if api in ("openai-responses", "azure-openai-responses") and mid.startswith("gpt-5"):
        _merge_thinking(e, {"off": None})
    if mid in _GPT6_IDS and api in _RESP_APIS:
        _merge_thinking(e, {"off": None if mid in _GPT6_NO_NONE else "none", "minimal": None,
                            "low": "low", "medium": "medium", "high": "high", "xhigh": "xhigh", "max": "max"})
    if _xhigh_ok(mid):
        e["effort_xhigh"] = True
        _merge_thinking(e, {"xhigh": "xhigh"})
    if ("gpt-5.6" in mid or "gpt-6" in mid) and (api in _RESP_APIS or api == "openai-completions"):
        e["effort_max"] = True
        _merge_thinking(e, {"max": "max"})
    if mid.endswith("gpt-5.5-pro"):
        _merge_thinking(e, {"off": None, "minimal": None, "low": None})
    if pid == "github-copilot":
        if mid.startswith("gpt-5"):
            _merge_thinking(e, {"minimal": "low"})
        if mid == "claude-opus-4.8":
            _merge_thinking(e, {"minimal": "low"})
        if mid == "claude-sonnet-4.6":
            _merge_thinking(e, {"minimal": "low", "max": "max"})
    # DeepSeek V4 family
    if api == "openai-completions" and "deepseek-v4" in mid and not pid.startswith("qwen-token-plan"):
        if pid not in ("openrouter", "opencode", "azure"):
            e["thinking_format"] = "deepseek"
        if not e.get("thinking_map_keys"):
            if pid == "openrouter":
                _merge_thinking(e, {"minimal": None, "low": None, "medium": None, "high": "high", "max": None, "xhigh": "xhigh"})
            elif pid == "azure":
                _merge_thinking(e, {"minimal": None, "low": "low", "medium": "medium", "high": "high", "xhigh": None, "max": None})
            elif pid in ("deepseek", "opencode", "opencode-go") and "deepseek-v4-flash" in mid:
                _merge_thinking(e, {"minimal": None, "low": "low", "medium": None, "high": "high", "max": "max"})
            else:
                _merge_thinking(e, {"minimal": None, "low": None, "medium": None, "high": "high", "max": "max"})
    # Kimi family (Moonshot hosts + kimi-coding)
    if pid in ("moonshotai", "moonshotai-cn") and api == "openai-completions":
        e["thinking_format"] = "openai" if re.match(r"^kimi-k3(\.\d+)?(-|$)", mid) else "deepseek"
    elif pid == "kimi-coding" and api == "openai-completions":
        e["thinking_format"] = "openai" if re.match(r"^(kimi-)?k3(\.\d+)?(-|$)", mid) else "deepseek"
# Input limits (provider finalize withInputLimits)
_LIMITS = {"anthropic": (32 * 1024 * 1024, None, 0), "google": (20 * 1024 * 1024, 3600, 0),
           "google-ai-ultra": (100 * 1024 * 1024, 3600, 0), "openai": (512 * 1024 * 1024, 1500, 0),
           "amazon-bedrock": (0, 0, 20)}
for e in out:
    lim = _LIMITS.get(e["provider"])
    if not lim:
        continue
    if lim[0]:
        e["max_request_bytes"] = lim[0]
    per_req = lim[1]
    if e["provider"] == "anthropic":
        per_req = 100 if e.get("context_window") == 200000 else 600
    if per_req:
        e["image_max_per_request"] = per_req
    if lim[2]:
        e["image_max_per_message"] = lim[2]

# Azure finalize: completions models take the openai thinking format
for e in out:
    if e["provider"] == "azure" and e["api"] == "openai-completions":
        e["thinking_format"] = "openai"
# OpenAI standard costs + long-context tier (provider openai)
for e in out:
    if e["provider"] != "openai":
        continue
    std = OPENAI_STD.get(e["id"])
    if std:
        e["input_micro"] = _price2(std.get("input", 0)); e["output_micro"] = _price2(std.get("output", 0))
        e["cache_read_micro"] = _price2(std.get("cacheRead", 0)); e["cache_write_micro"] = _price2(std.get("cacheWrite", 0))
    e["tier_above"] = [272000]
    e["tier_in"] = [e["input_micro"] * 2]
    e["tier_out"] = [int(round(e["output_micro"] * 1.5))]
    e["tier_cr"] = [e["cache_read_micro"] * 2]
    e["tier_cw"] = [e["cache_write_micro"] * 2]

# OpenAI short-context caps (direct requests stay in the short pricing tier)
_oa_src = open(os.path.join(pi, "packages/ai/catalog/providers/openai.ts")).read()
_SHORT_CTX = set(re.findall(r'"([\w.-]+)"', re.search(r"SHORT_CONTEXT_CAPPED_MODEL_IDS = new Set\(\[(.*?)\]\)", _oa_src, re.S).group(1))) if "SHORT_CONTEXT_CAPPED_MODEL_IDS" in _oa_src else set()
for e in out:
    if e["provider"] == "openai" and e["id"] in _SHORT_CTX:
        e["context_window"], e["max_tokens"] = 272000, 128000
# NVIDIA: only models the live NIM API serves, under its ids (+ NVCF header)
_nv = _fetch_json("https://integrate.api.nvidia.com/v1/models", "/tmp/nv-models.json")
_NV_LIVE = {}
for _m in _nv.get("data") or []:
    _NV_LIVE[_m["id"]] = _m["id"]
    _NV_LIVE[_m["id"].lower().replace("_", ".")] = _m["id"]
_NV_UNSUPPORTED = {"mistralai/mistral-nemotron", "sarvamai/sarvam-m"}
_kept = []
for e in out:
    if e["provider"] == "nvidia":
        _live = _NV_LIVE.get(e["id"]) or _NV_LIVE.get(e["id"].lower().replace("_", "."))
        if _live is None or _live in _NV_UNSUPPORTED:
            continue
        e["name"] = _live if e["name"] == e["id"] else e["name"]
        e["id"] = _live
        e["hdr_keys"], e["hdr_vals"] = ["NVCF-POLL-SECONDS"], ["3600"]
    _kept.append(e)
out = _kept
# Cloudflare AI Gateway mirrors Workers AI models under workers-ai/* ids
_gw_ids = {e["id"] for e in out if e["provider"] == "cloudflare-ai-gateway"}
for _src in list(out):
    if _src["provider"] == "cloudflare-workers-ai" and f"workers-ai/{_src['id']}" not in _gw_ids:
        _mir = dict(_src)
        _mir["provider"] = "cloudflare-ai-gateway"
        _mir["id"] = f"workers-ai/{_src['id']}"
        _mir["base_url"] = "https://gateway.ai.cloudflare.com/v1/{CLOUDFLARE_ACCOUNT_ID}/{CLOUDFLARE_GATEWAY_ID}/compat"
        out.append(_mir)
# Radius public catalog (unauthenticated /v1/config)
_radius = _fetch_json("https://radius.pi.dev/v1/config", "/tmp/radius-config.json")
_RBASE = _radius.get("baseUrl") or "https://radius.pi.dev/v1"
def _radius_map(tm):
    if not tm:
        return None
    keys, vals, hidden = [], [], []
    for _lvl in ["off", "minimal", "low", "medium", "high", "xhigh", "max"]:
        if _lvl not in tm:
            continue
        if tm[_lvl] is None:
            hidden.append(_lvl)
        else:
            keys.append(_lvl); vals.append(str(tm[_lvl]))
    return keys, vals, hidden
for _m in _radius.get("models") or []:
    if _m.get("enabled") is False:
        continue
    _cost = _m.get("cost") or {}
    _e = {"id": _m["id"], "name": _m.get("name") or _m["id"], "provider": "radius", "api": "pi-messages",
          "base_url": _RBASE, "context_window": int(_m.get("contextWindow") or 4096),
          "max_tokens": int(_m.get("maxTokens") or 4096), "reasoning": bool(_m.get("reasoning")),
          "input_images": "image" in (_m.get("input") or []),
          "input_micro": _price2(_cost.get("input", 0)), "output_micro": _price2(_cost.get("output", 0)),
          "cache_read_micro": _price2(_cost.get("cacheRead", 0)), "cache_write_micro": _price2(_cost.get("cacheWrite", 0)),
          "prompt_cache_short": 0, "prompt_cache_long": 0}
    _rm = _radius_map(_m.get("thinkingLevelMap"))
    if _rm:
        _e["thinking_map_keys"], _e["thinking_map_vals"], _e["thinking_hidden"] = _rm
    out.append(_e)
for e in out:
    e.update(family_flags(e["id"], e["api"]))
for _m in _radius.get("decision") or []:
    if _m.get("enabled") is False:
        continue
    _cost = _m.get("cost") or {}
    classifiers.append({"id": _m["id"], "name": _m.get("name") or _m["id"], "provider": "radius",
                        "api": "pi-decision", "base_url": _RBASE, "context_window": int(_m.get("contextWindow") or 4096),
                        "max_tokens": 1, "reasoning": False, "input_images": "image" in (_m.get("input") or []),
                        "input_micro": _price2(_cost.get("input", 0)), "output_micro": _price2(_cost.get("output", 0)),
                        "cache_read_micro": _price2(_cost.get("cacheRead", 0)), "cache_write_micro": _price2(_cost.get("cacheWrite", 0)),
                        "prompt_cache_short": 0, "prompt_cache_long": 0})
for _m in _radius.get("images") or []:
    if _m.get("enabled") is False:
        continue
    _cost = _m.get("cost") or {}
    images.append({"id": _m["id"], "name": _m.get("name") or _m["id"], "provider": "radius",
                   "api": "pi-image", "base_url": _RBASE, "context_window": 0, "max_tokens": 1, "reasoning": False,
                   "input_images": "image" in (_m.get("input") or []),
                   "output_text": "text" in (_m.get("output") or []),
                   "input_micro": _price2(_cost.get("input", 0)),
                   "output_micro": _price2(_cost.get("imageOutput", _cost.get("output", 0))),
                   "cache_read_micro": _price2(_cost.get("cacheRead", 0)), "cache_write_micro": _price2(_cost.get("cacheWrite", 0)),
                   "prompt_cache_short": 0, "prompt_cache_long": 0})
_md_decisions = _fetch_json("https://models.dev/models.json?type=decision", "/tmp/md-decisions.json")
_jev = _md_decisions.get("typesafe/jev-latest")
if _jev and _jev.get("type") == "decision":
    classifiers.append({"id": "jev-latest", "name": _jev.get("name") or "Jev", "provider": "typesafe",
                        "api": "typesafe-system-one", "base_url": "https://api.typesafe.ai/v1/",
                        "context_window": int((_jev.get("limit") or {}).get("context") or 64000), "max_tokens": 1,
                        "reasoning": False, "input_images": True, "compat_image_input": "assets", "image_optin": "true",
                        "input_micro": 0, "output_micro": 0, "cache_read_micro": 0, "cache_write_micro": 0,
                        "prompt_cache_short": 0, "prompt_cache_long": 0})
for _c in classifiers:
    if _c["provider"] == "github-copilot" and _c["id"] == "microsoft-decision-1":
        _c["input_images"] = False
        _c["input_micro"], _c["output_micro"], _c["cache_read_micro"], _c["cache_write_micro"] = 42000, 0, 0, 0
        _c["context_window"] = 32768
    if _c["provider"] == "github-copilot" and _c["id"] == "gpt-6-luna-decisions":
        _c["context_window"] = 872000
import catalog_endpoints
out, classifiers, images = catalog_endpoints.apply(out, classifiers, images)
catalog_endpoints.check(out, classifiers, images)
json.dump({"models": out, "classifiers": classifiers, "images": images}, open("catalog.json", "w"), separators=(",", ":"))
from collections import Counter
print(f"providers={len(providers)} models={len(out)} classifiers={len(classifiers)} images={len(images)} by_provider={dict(Counter(m['provider'] for m in out))}")
