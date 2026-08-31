#!/usr/bin/env python3
"""完整度計分器 — 讓「做到七、八成再掛上 Research Board」變成可計算的數字

★ 為什麼需要這支程式：

  「完整度七、八成」如果由人判斷，它就是一個宣稱；由程式算，它才是證據。
  這與本專案的第一條鐵律同源——**打勾是宣稱，檔案是證據**。

  四個維度的權重不是隨手給的，每一個都有理由：

  | 維度 | 權重 | 為什麼是這個權重 |
  |---|---|---|
  | C1 證據強度 | 35% | 最高。沒有可信度，其餘三項全是裝飾——
  |            |     | 一份不知道有多可信的功能表比沒有功能表更危險。
  | C2 涵蓋範圍 | 30% | 次高。FIX-6 已實證：**涵蓋範圍錯，結論就錯**。
  |            |     | 一把尺最常見的失效方式不是量錯，是量的範圍不對。
  | C4 可推翻實驗| 25% | 這是「尺」與「新聞剪報」的分界線。
  |            |     | 沒有人去驗的門檻等於沒有門檻。
  | C3 KOL 可達 | 10% | 最低。它是附加價值，不是判斷依據。
  |            |     | ★ 量的是 `link_alive`（程式可驗）不是 `verified`（需人看完影片）——
  |            |     | 把人工才能做的事算進自動計分，等於讓分數獎勵自欺。

  ★ C2 有兩道防灌水設計，兩道都承自 governance-kit/04 的 G-7「範圍即權重漏洞」：
     ① **分母是平台實際上架的模型數**，不是「我們想涵蓋幾家」——
        本表不可能靠縮小自己的範圍來讓分數好看。
     ② **分子只認「該期真的有條目的廠商」**——
        否則在 VENDOR_PATTERNS 加一行字串就能讓分數虛高，
        而實際上沒有任何人去看那家廠商發布了什麼。

用法：
    python3 tools/completeness.py                 # 印報表
    python3 tools/completeness.py --json          # 輸出 JSON
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DATA = REPO / "data" / "radar"
SNAPSHOTS = REPO / "data" / "platform"

STRONG = {"E1", "E2", "E3"}          # 視為「強證據」的等級
TARGET_MOUNT = 0.75                   # 掛上 Research Board 的門檻（Frank：七、八成）

WEIGHTS = {
    "C1": (0.35, "證據強度", "E1/E2/E3 佔全部條目比例"),
    "C2": (0.30, "涵蓋範圍", "平台實際上架模型中，落在本表涵蓋廠商內的比例"),
    "C4": (0.25, "可推翻實驗", "已執行並回填結果的可推翻門檻比例"),
    "C3": (0.10, "KOL 連結可達", "link_alive=true 的比例（★ 不用 verified，理由見上）"),
}

# 本表涵蓋廠商 → model_id 比對樣式。★ 啟發式，非權威對映。
VENDOR_PATTERNS = {
    "openai": ["gpt", "o1", "o3", "o4", "codex", "sora", "dall"],
    "anthropic": ["claude"],
    "google": ["gemini", "imagen", "veo", "nano banana"],
    "qwen": ["qwen", "wan", "happyhorse"],
    "kimi": ["kimi"],
    "minimax": ["minimax", "hailuo", "abab"],
    "zhipu": ["glm", "zai", "z.ai"],
    "bytedance": ["seedream", "seedance", "doubao", "dola-seed", "seed-"],
    "deepseek": ["deepseek"],
    "kling": ["kling"],
    "pixverse": ["pixverse"],
}


def latest_period() -> str:
    return sorted(p.stem for p in DATA.glob("[0-9]*.json"))[-1]


def latest_snapshot() -> dict | None:
    snaps = sorted(SNAPSHOTS.glob("platform-snapshot-*.json"))
    return json.loads(snaps[-1].read_text(encoding="utf-8")) if snaps else None


def score(period: str | None = None) -> dict:
    period = period or latest_period()
    d = json.loads((DATA / f"{period}.json").read_text(encoding="utf-8"))
    feats = d.get("features", [])
    crs = d.get("cross_reads", [])
    kol = d.get("kol", {}).get("items", [])

    # C1 證據強度
    n_strong = sum(1 for f in feats if f.get("evidence") in STRONG)
    c1 = n_strong / len(feats) if feats else 0.0

    # C2 涵蓋範圍 —— 分母是平台實際上架數，本表不能靠縮小範圍讓分數變好看
    # ★ 防「範圍即權重漏洞」（承 governance-kit/04 G-7）：
    #   只有「該期真的有條目的廠商」才算涵蓋。
    #   否則在 VENDOR_PATTERNS 加一行字串就能讓分數虛高，而實際上沒有人去看那家廠商。
    with_entry = {f.get("vendor") for f in feats}
    active_pats = {v: pats for v, pats in VENDOR_PATTERNS.items() if v in with_entry}
    snap = latest_snapshot()
    if snap:
        allm = [m for ep in snap.get("endpoints", {}).values()
                for m in ep.get("models", [])]
        covered = sum(1 for m in allm if any(
            p in (m.get("id") or "").lower()
            for pats in active_pats.values() for p in pats))
        c2, c2_hit, c2_tot = (covered / len(allm) if allm else 0.0), covered, len(allm)
    else:
        c2, c2_hit, c2_tot = 0.0, 0, 0

    # C4 可推翻實驗 —— 有 result 欄位且非空才算執行
    n_done = sum(1 for c in crs if c.get("falsification_result"))
    c4 = n_done / len(crs) if crs else 0.0

    # C3 KOL 連結可達
    # ★ 刻意用 link_alive（程式可驗）而不是 verified（需人看完影片）。
    #   把「看完 20 支影片確認內容相符」算進自動計分，等於讓分數獎勵自欺。
    n_ver = sum(1 for k in kol if k.get("link_alive"))
    c3 = n_ver / len(kol) if kol else 0.0

    raw = {"C1": c1, "C2": c2, "C3": c3, "C4": c4}
    total = sum(raw[k] * WEIGHTS[k][0] for k in WEIGHTS)

    return {
        "period": period,
        "total": round(total, 4),
        "target_mount": TARGET_MOUNT,
        "mountable": total >= TARGET_MOUNT,
        "dimensions": [
            {"id": k, "label": WEIGHTS[k][1], "desc": WEIGHTS[k][2],
             "weight": WEIGHTS[k][0], "value": round(raw[k], 4),
             "contrib": round(raw[k] * WEIGHTS[k][0], 4),
             "detail": {
                 "C1": f"{n_strong}/{len(feats)} 條為 E1/E2/E3",
                 "C2": f"{c2_hit}/{c2_tot} 個平台模型落在涵蓋範圍內（{len(active_pats)} 家有條目）",
                 "C3": f"{n_ver}/{len(kol)} 條連結可達（內容相符度仍待人工核）",
                 "C4": f"{n_done}/{len(crs)} 條可推翻門檻已回填結果",
             }[k]}
            for k in ("C1", "C2", "C4", "C3")
        ],
    }


def main() -> int:
    s = score()
    if "--json" in sys.argv:
        print(json.dumps(s, ensure_ascii=False, indent=2))
        return 0
    print(f"\n  AI Feature Radar 完整度 · {s['period']}\n")
    for dim in s["dimensions"]:
        bar = "█" * int(dim["value"] * 28) + "░" * (28 - int(dim["value"] * 28))
        print(f"  {dim['id']} {dim['label']:<7} {bar} {dim['value']*100:5.1f}%"
              f"  ×{dim['weight']:.2f} = {dim['contrib']*100:4.1f}")
        print(f"        └ {dim['detail']}")
    print(f"\n  {'─'*62}")
    print(f"  總完整度 {s['total']*100:.1f}%　門檻 {s['target_mount']*100:.0f}%　"
          f"→ {'✅ 可掛上 Research Board' if s['mountable'] else '⬜ 尚未達標，繼續做'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
