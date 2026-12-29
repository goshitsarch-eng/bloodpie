#!/usr/bin/env python3
"""Provider endpoints of the model catalog, as Pi defines them.

Every catalog row must carry the base URL of its own provider. A row without
one used to be sent, with the user's key for that provider, to api.openai.com
or api.anthropic.com. gen_catalog.py calls apply() and check() before it
writes catalog.json, so a catalog with such a row can no longer be written.

Sources (Pi checkout, read by hand, never run):
  packages/ai/catalog/providers/<id>.ts      api and baseUrl of each provider
  packages/ai/catalog/sources/index.ts       NVIDIA_BASE_URL
  packages/ai/src/api/cloudflare.ts          the four Cloudflare base URLs

Usage: python3 scripts/catalog_endpoints.py [catalog.json]   rewrite in place
"""
import json
import re
import sys

QWEN_INTERNATIONAL = "https://token-plan.maas.qwencloudapi.com/compatible-mode/v1"
QWEN_CN = "https://token-plan.maas.qianwenaiapi.com/compatible-mode/v1"
COPILOT = "https://api.individual.githubcopilot.com"
CF_WORKERS_AI = "https://api.cloudflare.com/client/v4/accounts/{CLOUDFLARE_ACCOUNT_ID}/ai/v1"
CF_WORKERS_AI_REST = "https://api.cloudflare.com/client/v4/accounts/{CLOUDFLARE_ACCOUNT_ID}/ai"
CF_GATEWAY = "https://gateway.ai.cloudflare.com/v1/{CLOUDFLARE_ACCOUNT_ID}/{CLOUDFLARE_GATEWAY_ID}"
CF_GATEWAY_COMPAT = CF_GATEWAY + "/compat"
CF_GATEWAY_OPENAI = CF_GATEWAY + "/openai"
CF_GATEWAY_ANTHROPIC = CF_GATEWAY + "/anthropic"

# Chat providers with one API and one base URL: id -> (api, base URL).
CHAT = {
    "github-copilot": (None, COPILOT),  # the API is chosen per model by gen_catalog.py
    "cloudflare-workers-ai": ("openai-completions", CF_WORKERS_AI),
    "minimax": ("anthropic-messages", "https://api.minimax.io/anthropic"),
    "minimax-cn": ("anthropic-messages", "https://api.minimaxi.com/anthropic"),
    "moonshotai": ("openai-completions", "https://api.moonshot.ai/v1"),
    "moonshotai-cn": ("openai-completions", "https://api.moonshot.cn/v1"),
    "nvidia": ("openai-completions", "https://integrate.api.nvidia.com/v1"),
    "openai": (None, "https://api.openai.com/v1"),
    "qwen-token-plan": ("openai-completions", QWEN_INTERNATIONAL),
    "qwen-token-plan-cn": ("openai-completions", QWEN_CN),
    "qwen-token-plan-individual": ("openai-completions", QWEN_INTERNATIONAL),
    "qwen-token-plan-individual-cn": ("openai-completions", QWEN_CN),
    "xiaomi": ("openai-completions", "https://api.xiaomimimo.com/v1"),
    "xiaomi-token-plan-ams": ("openai-completions", "https://token-plan-ams.xiaomimimo.com/v1"),
    "xiaomi-token-plan-cn": ("openai-completions", "https://token-plan-cn.xiaomimimo.com/v1"),
    "xiaomi-token-plan-sgp": ("openai-completions", "https://token-plan-sgp.xiaomimimo.com/v1"),
    "zai": ("openai-completions", "https://api.z.ai/api/coding/paas/v4"),
    "zai-coding-cn": ("openai-completions", "https://open.bigmodel.cn/api/coding/paas/v4"),
}

# Classifier providers with one base URL.
CLASSIFIER = {
    "cloudflare-workers-ai": CF_WORKERS_AI_REST,
    "github-copilot": COPILOT,
}

# Sent with every GitHub Copilot request (catalog/providers/github-copilot.ts STATIC_HEADERS).
COPILOT_HEADERS = [
    ("User-Agent", "GitHubCopilotChat/0.35.0"),
    ("Editor-Version", "vscode/1.107.0"),
    ("Editor-Plugin-Version", "copilot-chat/0.35.0"),
    ("Copilot-Integration-Id", "vscode-chat"),
]

# Fireworks Messages models that take adaptive thinking although models.dev lists no effort levels.
FIREWORKS_ADAPTIVE_FALLBACK = {
    "accounts/fireworks/models/qwen3p8-max",
    "accounts/fireworks/models/qwen3p8-2p4t-a95b",
}

# Providers whose rows may have no base URL: the user supplies the host.
USER_SUPPLIED_BASE = {"azure"}

COST_FIELDS = ("input_micro", "output_micro", "cache_read_micro", "cache_write_micro",
               "tier_above", "tier_in", "tier_out", "tier_cr", "tier_cw")
THINKING_FIELDS = ("thinking_map_keys", "thinking_map_vals", "thinking_hidden", "effort_xhigh", "effort_max")


def _copy(row, source, fields):
    for field in fields:
        if field in source:
            row[field] = source[field]
        else:
            row.pop(field, None)


def _gateway_row(row, first_party):
    """catalog/providers/cloudflare-ai-gateway.ts routeGatewayModel: models.dev
    lists gateway models as <upstream>/<id>; only three upstreams are served."""
    base = row.get("base_url") or ""
    if base.startswith(CF_GATEWAY + "/") or "{account}" in base:
        # Already routed (or the mirrored Workers AI rows with the old placeholders).
        if row["id"].startswith("workers-ai/"):
            row["base_url"] = CF_GATEWAY_COMPAT
        return row
    upstream, slash, native = row["id"].partition("/")
    if not slash:
        return None
    if upstream == "openai":
        row["id"] = native
        row["api"] = "openai-responses"
        row["base_url"] = CF_GATEWAY_OPENAI
        row["strict_mode"] = True
        source = first_party.get(("openai", native))
        if source:
            # The gateway passes OpenAI usage through at OpenAI list prices, and
            # the Responses family rules give the same thinking levels.
            _copy(row, source, COST_FIELDS + THINKING_FIELDS)
        return row
    if upstream == "anthropic":
        # Anthropic accepts dashed ids only (claude-opus-5-5, not claude-opus-5.5).
        row["id"] = native.replace(".", "-")
        row["api"] = "anthropic-messages"
        row["base_url"] = CF_GATEWAY_ANTHROPIC
        source = first_party.get(("anthropic", row["id"]))
        if source and "off" in (source.get("thinking_hidden") or []):
            hidden = list(row.get("thinking_hidden") or [])
            if "off" not in hidden:
                hidden.append("off")
            row["thinking_hidden"] = hidden
            keys = list(row.get("thinking_map_keys") or [])
            if "off" in keys:
                vals = list(row.get("thinking_map_vals") or [])
                at = keys.index("off")
                keys.pop(at)
                vals.pop(at)
                row["thinking_map_keys"], row["thinking_map_vals"] = keys, vals
        return row
    if upstream == "workers-ai":
        row["api"] = "openai-completions"
        row["base_url"] = CF_GATEWAY_COMPAT
        return row
    return None


def _headers(row, headers):
    keys = list(row.get("hdr_keys") or [])
    vals = list(row.get("hdr_vals") or [])
    for name, value in headers:
        if name in keys:
            vals[keys.index(name)] = value
        else:
            keys.append(name)
            vals.append(value)
    row["hdr_keys"], row["hdr_vals"] = keys, vals


def apply(models, classifiers, images):
    """Give every row the API and base URL Pi gives its provider. Idempotent."""
    first_party = {(r["provider"], r["id"]): r for r in models if r["provider"] in ("openai", "anthropic")}
    out = []
    for row in models:
        provider = row["provider"]
        if provider == "cloudflare-ai-gateway":
            row = _gateway_row(row, first_party)
            if row is None:
                continue
        elif provider == "fireworks":
            # catalog/providers/fireworks.ts: GLM and Kimi K3 are served on Chat Completions.
            if "glm-" in row["id"] or "kimi-k3" in row["id"]:
                row["api"] = "openai-completions"
                row["base_url"] = "https://api.fireworks.ai/inference/v1"
                row["allow_empty_signature"] = False
                row["no_eager_streaming"] = False
                row["adaptive_thinking"] = False
                if "kimi-k3" in row["id"]:
                    row["thinking_format"] = "openai"
            else:
                row["api"] = "anthropic-messages"
                row["base_url"] = "https://api.fireworks.ai/inference"
                if row.get("thinking_map_keys") or row["id"] in FIREWORKS_ADAPTIVE_FALLBACK:
                    row["adaptive_thinking"] = True
        elif provider in CHAT:
            api, base = CHAT[provider]
            if api:
                row["api"] = api
            row["base_url"] = base
            if provider in ("minimax", "minimax-cn") and row.get("thinking_map_keys"):
                # Models with effort levels take adaptive thinking (forceAdaptiveThinking).
                row["adaptive_thinking"] = True
        if provider == "github-copilot":
            _headers(row, COPILOT_HEADERS)
        out.append(row)
    for row in classifiers:
        provider = row["provider"]
        if provider in CLASSIFIER:
            row["base_url"] = CLASSIFIER[provider]
        if provider == "github-copilot":
            _headers(row, COPILOT_HEADERS)
    return out, classifiers, images


def check(models, classifiers, images):
    """Refuse a catalog in which a provider has no host of its own."""
    problems = []
    for kind, rows in (("models", models), ("classifiers", classifiers), ("images", images)):
        for row in rows:
            base = row.get("base_url") or ""
            if not base:
                if row["provider"] not in USER_SUPPLIED_BASE:
                    problems.append(f"{kind}: {row['provider']}/{row['id']} has no base URL")
            elif not re.match(r"^https://[^/]+", base):
                problems.append(f"{kind}: {row['provider']}/{row['id']} has base URL {base!r}")
    if problems:
        shown = "\n  ".join(problems[:20])
        raise SystemExit(f"catalog refused, {len(problems)} rows without a provider host:\n  {shown}\n"
                         "Add the provider to scripts/catalog_endpoints.py from its Pi definition.")


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "catalog.json"
    data = json.load(open(path))
    models, classifiers, images = apply(data["models"], data.get("classifiers") or [], data.get("images") or [])
    check(models, classifiers, images)
    json.dump({"models": models, "classifiers": classifiers, "images": images}, open(path, "w"), separators=(",", ":"))
    print(f"models={len(models)} classifiers={len(classifiers)} images={len(images)}")


if __name__ == "__main__":
    main()
