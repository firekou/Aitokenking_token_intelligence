#!/usr/bin/env python3
"""AI Token King 平台上架清單快照工具 — 解 G-2 的可重複版本

★ 為什麼是離線腳本而不是服務 runtime 呼叫：

  ai-radar 服務刻意**不在 runtime 呼叫任何付費 API**。理由有三：
  ① 每有一個人開網頁就打一次閘道，等於把「看報表」變成「花錢」——
     這與治理鐵律「機器可擬不可動錢」同源。
  ② 服務一旦會呼叫外部 API，畫面內容就不再等於 repo 內容，
     「GitHub 是唯一事實來源」立刻破功。
  ③ 快照有 `measured_at`，即時查詢沒有。差集是一個**時點**的判定，
     不標時點的差集無法被覆核。

  所以流程是：人跑這支腳本 → 產出快照 JSON → 人看過並寫進當期 data → commit。
  中間那一步「人看過」是刻意的，不自動化。

用法：
    export AITK_API_KEY=sk-...          # ★ 絕不寫進 repo
    python3 tools/fetch_platform_models.py                 # 印摘要
    python3 tools/fetch_platform_models.py --out snap.json # 另存快照

輸出**不含**金鑰，可安全提交。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from collections import Counter
from datetime import date

BASE = os.environ.get("AITK_BASE", "https://api.aitokenking.com.tw/api/v1")
ENDPOINTS = {"text": "models", "image": "image-models", "video": "video-models"}

# 本表涵蓋的六家 → model_id 比對樣式。★ 這是啟發式，不是權威對映（見 method_caveat）。
VENDOR_PATTERNS = {
    "openai": ["gpt", "o1", "o3", "o4", "codex", "sora", "dall"],
    "anthropic": ["claude"],
    "google": ["gemini", "imagen", "veo", "nano banana"],
    "qwen": ["qwen", "wan"],
    "kimi": ["kimi"],
    "minimax": ["minimax", "hailuo", "abab"],
}


def fetch(path: str, key: str) -> list[dict]:
    req = urllib.request.Request(
        f"{BASE}/{path}",
        headers={"Authorization": f"Bearer {key}", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        body = json.loads(r.read().decode("utf-8"))
    return body.get("data", body) if isinstance(body, dict) else body


def price_of(m: dict) -> str:
    tiers = m.get("price_tiers") or []
    if not tiers or tiers[0].get("inputPrice") is None:
        return "—"
    t = tiers[0]
    return f'{t["inputPrice"]}/{t["outputPrice"]}'


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", help="快照輸出路徑（JSON）")
    args = ap.parse_args()

    key = os.environ.get("AITK_API_KEY")
    if not key:
        print("✗ 未設定 AITK_API_KEY。金鑰絕不寫進 repo——請以環境變數提供。", file=sys.stderr)
        return 2

    snap: dict = {
        "measured_at": date.today().isoformat(),
        "evidence": "E1",
        "base": BASE,
        "note": "本快照為單一帳戶、單一時點的實測結果。「查不到」不等於「廠商未發布」，"
                "也不等於「平台落後」——可能是未開放轉售、別名、或帳戶白名單差異。",
        "endpoints": {},
    }

    for kind, path in ENDPOINTS.items():
        try:
            models = fetch(path, key)
        except urllib.error.HTTPError as exc:
            print(f"✗ /{path} HTTP {exc.code}", file=sys.stderr)
            snap["endpoints"][kind] = {"error": f"HTTP {exc.code}"}
            continue
        snap["endpoints"][kind] = {
            "count": len(models),
            "models": [
                {
                    "id": m.get("id"),
                    "owned_by": m.get("owned_by"),
                    "provider": m.get("provider"),
                    "context_length": m.get("context_length"),
                    "price": price_of(m),
                }
                for m in models
            ],
        }
        print(f"\n=== {kind}（{path}）· {len(models)} 個 ===")
        # ⚠️ image-models／video-models 端點無 owned_by 欄位，退回 provider。
        for v, n in Counter(m.get("owned_by") or m.get("provider") or "未標示"
                            for m in models).most_common():
            print(f"  {str(v):26} {n}")

    print("\n=== 六家涵蓋範圍比對（啟發式）===")
    allm = [m for k in snap["endpoints"].values() if "models" in k for m in k["models"]]
    covered = set()
    for vend, pats in VENDOR_PATTERNS.items():
        hit = [m for m in allm if any(p in (m["id"] or "").lower() for p in pats)]
        covered.update(m["id"] for m in hit)
        print(f"  {vend:10} {len(hit):3} 個")
    outside = [m["id"] for m in allm if m["id"] not in covered]
    print(f"\n  ★ 不在本表六家範圍內：{len(outside)} 個（G-9）")
    print("    " + ", ".join(sorted(outside)[:18]) + (" …" if len(outside) > 18 else ""))
    snap["outside_scope_count"] = len(outside)
    snap["outside_scope_ids"] = sorted(outside)

    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(snap, f, ensure_ascii=False, indent=2)
        print(f"\n✓ 快照已寫入 {args.out}（不含金鑰，可安全提交）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
