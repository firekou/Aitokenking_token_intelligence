#!/usr/bin/env python3
"""AI Feature Radar — AI 模型新功能表 Dashboard

★ 這個服務只有一個工作：把「六家模型廠這個月宣布了什麼」變成一頁能看懂的表，
   並且在每一格旁邊誠實標明「我們憑什麼這樣說」。

  四個設計決定，與 mhl-studio／dpm-studio 同源：

  ① **JSON 是事實來源，服務只是產物。**
     所有內容來自 data/radar/<期別>.json。
     本服務不寫入任何東西、沒有後台、沒有「標記已讀」按鈕。
     要改內容就改 JSON 並推 commit——GitHub 仍是唯一事實來源。

  ② **觀察與詮釋在資料結構上就分開。**
     每一筆功能有兩個欄位：`observed`（廠商宣布了什麼）與 `meaning`（我方認為那代表什麼）。
     畫面上用不同底色與標籤呈現，不允許混寫。據實紅線第 2 條。

  ③ **證據強度印在每一筆旁邊，而且是印弱點不是印強項。**
     一份看起來很完整、但沒有人知道它有多可信的功能表，比沒有功能表更危險。

  ④ **★ v1.1 新增：每一條判讀都必須帶「可推翻門檻」。**
     這是外部對抗性覆核（GPT-5.6 Sol）指出的：沒有可推翻門檻的判讀，
     就只是一份加了評論的新聞剪報。falsification／owner／due 三欄缺一即為未完成。

  新增一期 → 在 data/ 放一個 <YYYY-MM>.json，不必改這支程式。

環境變數：PORT（預設 8080）｜REPO_ROOT（Docker 內 = /app）
"""

from __future__ import annotations

import html
import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(os.environ.get("REPO_ROOT", Path(__file__).resolve().parents[1]))
# ★ 預設服務對外版（tools/redact.py 的產物）。
#   內部原稿只有在 INTERNAL=1 時才會被讀到——**預設值必須是最嚴格的那一個**，
#   因為忘記設定的那一次，錯的方向應該是「少給」不是「多給」。
INTERNAL = os.environ.get("INTERNAL", "").strip() in ("1", "true", "yes")
PUBLIC_DIR = REPO / "public" / "radar"
INTERNAL_DIR = REPO / "data" / "radar"
DATA_DIR = INTERNAL_DIR if (INTERNAL and INTERNAL_DIR.is_dir()) else PUBLIC_DIR
EVENTS_DIR = REPO / "data" / "events"
BENCH_FILE = REPO / "data" / "benchmarks" / "real-task-benchmarks.json"

PERIOD_RE = re.compile(r"^\d{4}-\d{2}$")
NO_SRC = '<span class="none">未附來源</span>'

# 證據強度階梯 —— 沿用 projects/diagnostic-kits/01-measurement-spec.md
EVIDENCE = {
    "E1": ("技術實測", 1.0, "我方親自跑過"),
    "E2": ("官方文件", 0.8, "廠商官方 release notes 原始頁"),
    "E3": ("權威登錄", 0.9, "公開登錄或監理機關資料"),
    "E4": ("平台訊號", 0.6, "第三方聚合器與媒體轉述"),
    "E5": ("LLM 探測", 0.4, "模型回答，不得作為紅字唯一依據"),
    "E6": ("自評", 0.2, "廠商自宣基準"),
}


# ── 資料載入 ──────────────────────────────────────────────────────────────
def list_periods() -> list[str]:
    if not DATA_DIR.is_dir():
        return []
    return sorted((p.stem for p in DATA_DIR.glob("*.json") if PERIOD_RE.match(p.stem)), reverse=True)


def load_period(period: str) -> dict | None:
    if not PERIOD_RE.match(period):
        return None
    f = DATA_DIR / f"{period}.json"
    if not f.is_file():
        return None
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"_error": f"{f.name} 無法解析：{exc}"}


def load_events() -> list[dict]:
    """讀 data/events/*.json。★ 空的不是故障——沒有第二份快照就沒有東西可比。"""
    if not EVENTS_DIR.is_dir():
        return []
    out = []
    for f in sorted(EVENTS_DIR.glob("*.json"), reverse=True):
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except json.JSONDecodeError as exc:
            out.append({"_error": f"{f.name} 無法解析：{exc}"})
    return out


def load_sources() -> dict | None:
    f = REPO / "data" / "sources" / "registry.json"
    if not f.is_file():
        return None
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"_error": f"registry.json 無法解析：{exc}"}


def load_bench() -> dict | None:
    if not BENCH_FILE.is_file():
        return None
    try:
        return json.loads(BENCH_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"_error": f"{BENCH_FILE.name} 無法解析：{exc}"}


# ── HTML 工具 ─────────────────────────────────────────────────────────────
def e(s) -> str:
    return html.escape(str(s if s is not None else ""))


def ev_badge(code: str) -> str:
    label, weight, desc = EVIDENCE.get(code, ("未標記", 0.0, "資料未標明證據強度"))
    return (f'<span class="ev ev-{e(code)}" title="{e(desc)}（權重 {weight}）">'
            f"{e(code)} · {e(label)}</span>")


CSS = """
*{box-sizing:border-box}
:root{
  --bg:#f6f7f9; --card:#fff; --ink:#14161a; --dim:#5b6472; --line:#e2e6eb;
  --accent:#1f6feb; --warn-bg:#fff4e5; --warn-line:#e8a33d; --warn-ink:#6b4a10;
  --obs-bg:#f2f5f9; --mean-bg:#f0f7f2; --mean-line:#5aa06f;
  --gap-bg:#fdf1f1; --gap-line:#d05c5c;
  --fals-bg:#f3f0fa; --fals-line:#7c5cff;
  --ok:#2f8a4f; --no:#c0392b;
}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){
  --bg:#0e1116; --card:#161b22; --ink:#e6edf3; --dim:#8b949e; --line:#2a313c;
  --accent:#6ea8ff; --warn-bg:#3a2c14; --warn-line:#b8862f; --warn-ink:#f0d7a6;
  --obs-bg:#1b212a; --mean-bg:#16241b; --mean-line:#4f8a62;
  --gap-bg:#2d1a1a; --gap-line:#c05555;
  --fals-bg:#1e1a2e; --fals-line:#9b83ff;
  --ok:#57c07f; --no:#e8756a;
}}
:root[data-theme="dark"]{
  --bg:#0e1116; --card:#161b22; --ink:#e6edf3; --dim:#8b949e; --line:#2a313c;
  --accent:#6ea8ff; --warn-bg:#3a2c14; --warn-line:#b8862f; --warn-ink:#f0d7a6;
  --obs-bg:#1b212a; --mean-bg:#16241b; --mean-line:#4f8a62;
  --gap-bg:#2d1a1a; --gap-line:#c05555;
  --fals-bg:#1e1a2e; --fals-line:#9b83ff;
  --ok:#57c07f; --no:#e8756a;
}
body{margin:0;background:var(--bg);color:var(--ink);
  font:15px/1.75 -apple-system,"Noto Sans TC","PingFang TC","Microsoft JhengHei",sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:0 20px 80px}
header.top{border-bottom:1px solid var(--line);background:var(--card);margin-bottom:26px}
header.top .wrap{padding-top:26px;padding-bottom:20px}
h1{font-size:25px;margin:0 0 6px;letter-spacing:-.3px}
h1 .sub{color:var(--dim);font-weight:400;font-size:15px;margin-left:10px}
.meta{color:var(--dim);font-size:13px}
h2{font-size:19px;margin:46px 0 6px;padding-top:10px;letter-spacing:-.2px}
h2 .n{color:var(--dim);font-weight:400;font-size:14px;margin-left:8px}
.lead{color:var(--dim);font-size:13.5px;margin:0 0 16px}
.banner{background:var(--warn-bg);border:1px solid var(--warn-line);color:var(--warn-ink);
  border-radius:8px;padding:12px 16px;margin:18px 0;font-size:13.5px;line-height:1.7}
.periods{display:flex;gap:8px;flex-wrap:wrap;margin-top:14px}
.filt{display:flex;gap:9px;flex-wrap:wrap;align-items:center;margin:26px 0 4px;
  padding:13px 15px;background:var(--card);border:1px solid var(--line);border-radius:9px;
  position:sticky;top:0;z-index:9}
.filt input,.filt select{font:inherit;font-size:13.5px;padding:6px 10px;border-radius:7px;
  border:1px solid var(--line);background:var(--bg);color:var(--ink)}
.filt input{flex:1;min-width:190px}
.filt .cnt{font-size:12.5px;color:var(--dim);margin-left:auto;font-variant-numeric:tabular-nums}
.filt button{font:inherit;font-size:13px;padding:6px 12px;border-radius:7px;cursor:pointer;
  border:1px solid var(--line);background:var(--bg);color:var(--dim)}
.filt button:hover{border-color:var(--accent);color:var(--accent)}
.vhide{display:none!important}
.cards2{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px}
.nav{display:flex;gap:16px;flex-wrap:wrap;margin-top:12px;font-size:13.5px}
.nav a{color:var(--dim);text-decoration:none;border-bottom:1px solid transparent;padding-bottom:2px}
.nav a:hover{color:var(--accent)}
.nav a.on{color:var(--ink);font-weight:600;border-bottom-color:var(--accent)}
.pill{display:inline-block;font-size:11px;font-weight:700;letter-spacing:.4px;
  padding:2px 8px;border-radius:999px;border:1px solid var(--line);margin-left:8px}
.pill.pend{background:var(--warn-bg);border-color:var(--warn-line);color:var(--warn-ink)}
.pill.none{background:var(--obs-bg);color:var(--dim)}
.pill.stop{background:var(--gap-bg);border-color:var(--gap-line)}
.periods a{padding:5px 13px;border:1px solid var(--line);border-radius:999px;
  text-decoration:none;color:var(--dim);font-size:13px;background:var(--bg)}
.periods a.on{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:600}
.scroll{overflow-x:auto;-webkit-overflow-scrolling:touch}
table{border-collapse:collapse;width:100%;min-width:760px;font-size:13.5px;background:var(--card)}
th,td{border:1px solid var(--line);padding:9px 11px;text-align:left;vertical-align:top}
th{background:var(--obs-bg);font-weight:700;font-size:12.5px;color:var(--dim);
  letter-spacing:.4px;white-space:nowrap}
td .vn{font-weight:700;font-size:12px;display:block;margin-bottom:2px}
td ul{margin:0;padding-left:15px}
td li{margin-bottom:7px}td li:last-child{margin-bottom:0}
.none{color:var(--dim);font-style:italic}
.on-y{color:var(--ok);font-weight:700}.on-n{color:var(--no);font-weight:700}
.card{background:var(--card);border:1px solid var(--line);border-radius:9px;
  padding:16px 18px;margin-bottom:13px}
.card h3{margin:0 0 4px;font-size:16px;line-height:1.5}
.card .hd{display:flex;gap:9px;align-items:baseline;flex-wrap:wrap;margin-bottom:9px}
.date{font-variant-numeric:tabular-nums;font-weight:700;font-size:13px;color:var(--dim)}
.pill{font-size:11.5px;padding:2px 9px;border-radius:999px;color:#fff;font-weight:600}
.axis{font-size:11.5px;padding:2px 9px;border-radius:999px;background:var(--obs-bg);
  color:var(--dim);border:1px solid var(--line)}
.ev{font-size:11px;padding:2px 8px;border-radius:4px;border:1px solid var(--line);
  color:var(--dim);background:var(--bg);white-space:nowrap;cursor:help}
.ev-E1{border-color:var(--ok);color:var(--ok);font-weight:700}
.ev-E2,.ev-E3{border-color:var(--mean-line);color:var(--mean-line)}
.ev-E5,.ev-E6{border-color:var(--gap-line);color:var(--gap-line)}
.block{border-left:3px solid var(--line);padding:9px 13px;border-radius:0 6px 6px 0;
  margin-bottom:9px;font-size:14px}
.block .tag{display:block;font-size:11px;font-weight:700;letter-spacing:.7px;
  color:var(--dim);margin-bottom:3px}
.obs{background:var(--obs-bg)}
.mean{background:var(--mean-bg);border-left-color:var(--mean-line)}
.fals{background:var(--fals-bg);border-left-color:var(--fals-line)}
.fals .who{display:block;margin-top:6px;font-size:12.5px;color:var(--dim)}
.res{border:1px solid var(--line);border-radius:8px;padding:12px 15px;margin:10px 0 2px;
  background:var(--card);font-size:13.5px}
.res.CONFIRMED{border-left:4px solid var(--ok)}
.res.REFUTED{border-left:4px solid var(--no)}
.res .st{font-weight:700;font-size:13px;letter-spacing:.5px;margin-bottom:7px;display:block}
.res.CONFIRMED .st{color:var(--ok)}
.res.REFUTED .st{color:var(--no)}
.res dl{margin:0}
.res dt{font-size:11px;font-weight:700;letter-spacing:.6px;color:var(--dim);margin-top:9px}
.res dd{margin:2px 0 0}
.res .sub{background:var(--fals-bg);border-left:3px solid var(--fals-line);
  border-radius:0 6px 6px 0;padding:9px 12px;margin-top:10px}
.res .sub b{display:block;margin-bottom:3px}
.res .lim{color:var(--dim);font-size:12.5px;margin-top:9px;padding-top:8px;border-top:1px dashed var(--line)}
.notice{font-size:12.5px;color:var(--warn-ink);background:var(--warn-bg);
  border:1px solid var(--warn-line);border-radius:6px;padding:7px 11px;margin-bottom:9px}
.src{font-size:12px;color:var(--dim);margin-top:8px;word-break:break-all}
.src a{color:var(--accent);text-decoration:none;margin-right:10px}
.src a:hover{text-decoration:underline}
.gap{background:var(--gap-bg);border:1px solid var(--gap-line);border-radius:8px;
  padding:11px 15px;margin-bottom:9px;font-size:13.5px}
.gap.solved{background:var(--mean-bg);border-color:var(--mean-line)}
.gap .id{font-weight:700;margin-right:7px}
.gap .imp{display:block;color:var(--dim);font-size:12.5px;margin-top:3px}
.fix{background:var(--card);border:1px solid var(--line);border-left:3px solid var(--warn-line);
  border-radius:0 8px 8px 0;padding:12px 16px;margin-bottom:10px;font-size:13.5px}
.fix .t{font-weight:700;margin-bottom:5px}
.fix .was{color:var(--no);text-decoration:line-through;opacity:.75;display:block;margin-bottom:4px}
.fix .now{display:block;margin-bottom:5px}
.fix .imp{color:var(--dim);font-size:12.5px;display:block}
.rv{background:var(--card);border:1px solid var(--line);border-radius:8px;
  padding:11px 15px;margin-bottom:9px;font-size:13.5px}
.rv.acc{border-left:3px solid var(--mean-line)}
.rv.rej{border-left:3px solid var(--gap-line)}
.rv .id{font-weight:700;margin-right:7px}
.rv .act{display:block;color:var(--dim);font-size:13px;margin-top:4px}
.stats{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:14px}
.stat{background:var(--card);border:1px solid var(--line);border-radius:8px;
  padding:10px 16px;min-width:110px}
.stat b{display:block;font-size:22px;font-variant-numeric:tabular-nums;line-height:1.3}
.stat span{font-size:11.5px;color:var(--dim)}
.kol{display:grid;grid-template-columns:repeat(auto-fill,minmax(310px,1fr));gap:11px}
.kol a{display:block;background:var(--card);border:1px solid var(--line);border-radius:8px;
  padding:12px 14px;text-decoration:none;color:var(--ink);font-size:13.5px;line-height:1.6}
.kol a:hover{border-color:var(--accent)}
.kol .plat{font-size:11px;font-weight:700;letter-spacing:.5px;margin-bottom:4px;display:block}
.kol .bili{color:#fb7299}.kol .yt{color:#ff0033}
.kol .unv{font-size:11px;color:var(--gap-line);border:1px solid var(--gap-line);
  border-radius:4px;padding:1px 6px;margin-left:6px}
footer{margin-top:56px;padding-top:20px;border-top:1px solid var(--line);
  color:var(--dim);font-size:12.5px;line-height:1.9}
code{background:var(--obs-bg);padding:1px 5px;border-radius:4px;font-size:12.5px}
"""


def page(title: str, body: str) -> bytes:
    return f"""<!doctype html><html lang="zh-Hant"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)}</title><style>{CSS}</style></head><body>{body}</body></html>""".encode()


# ── 各區塊 ────────────────────────────────────────────────────────────────
def sec_filter(d) -> str:
    vs = "".join(f'<option value="{e(v["id"])}">{e(v["label"])}</option>'
                 for v in d.get("vendors", []))
    ax = "".join(f'<option value="{e(a["id"])}">{e(a["label"])}</option>'
                 for a in d.get("axes", []))
    n = len(d.get("features", []))
    return f'''<div class="filt">
<input id="q" type="search" placeholder="搜尋型號、功能、廠商…（例：r2v、cache、退役）" autocomplete="off">
<select id="fv"><option value="">全部廠商</option>{vs}</select>
<select id="fa"><option value="">全部功能軸</option>{ax}</select>
<select id="fe"><option value="">全部證據強度</option>
<option value="E1">E1 技術實測</option><option value="E2">E2 官方文件</option>
<option value="E3">E3 權威登錄</option><option value="E4">E4 平台訊號</option>
<option value="E5">E5 LLM 探測</option><option value="E6">E6 自評</option></select>
<button id="fr" type="button">清除</button>
<span class="cnt" id="fc">{n} / {n} 筆</span></div>
<script>
(function(){{
  var q=document.getElementById('q'),fv=document.getElementById('fv'),
      fa=document.getElementById('fa'),fe=document.getElementById('fe'),
      fc=document.getElementById('fc'),fr=document.getElementById('fr'),
      cards=[].slice.call(document.querySelectorAll('.card.f'));
  function apply(){{
    var t=q.value.trim().toLowerCase(),v=fv.value,a=fa.value,ev=fe.value,n=0;
    cards.forEach(function(c){{
      var ok=(!t||c.dataset.hay.indexOf(t)>=0)&&(!v||c.dataset.vendor===v)
           &&(!a||c.dataset.axis===a)&&(!ev||c.dataset.ev===ev);
      c.classList.toggle('vhide',!ok); if(ok)n++;
    }});
    fc.textContent=n+' / '+cards.length+' 筆';
    // 整區沒有命中就把該區標題也收起來，避免留下一排空標題
    [].slice.call(document.querySelectorAll('h2')).forEach(function(h){{
      var el=h.nextElementSibling,any=false,seen=false;
      while(el&&el.tagName!=='H2'){{
        if(el.classList&&el.classList.contains('f')){{seen=true;
          if(!el.classList.contains('vhide'))any=true;}}
        el=el.nextElementSibling;
      }}
      if(seen)h.classList.toggle('vhide',!any);
    }});
  }}
  [q,fv,fa,fe].forEach(function(el){{el.addEventListener('input',apply);}});
  fr.addEventListener('click',function(){{q.value='';fv.value='';fa.value='';fe.value='';apply();}});
  // ★ 篩選只動畫面，不動資料、不寫回任何地方，重整就回到全部。
}})();
</script>'''


def sec_matrix(d, vendors, axes, regions, feats) -> str:
    rows = []
    for ax in axes:
        cells = []
        for rg in regions:
            items = []
            for vid in rg.get("vendors", []):
                for f in [x for x in feats if x.get("vendor") == vid and x.get("axis") == ax["id"]]:
                    title = f.get("title", "")
                    mark = "★ " if title.startswith("★") else ("⚠️ " if title.startswith("⚠️") else "")
                    t = title.lstrip("★⚠️ ")
                    items.append(
                        f'<li><span class="vn" style="color:{e(vendors.get(vid, {}).get("color", "#888"))}">'
                        f'{e(vendors.get(vid, {}).get("label", vid))}</span>{e(mark)}{e(t)}</li>')
            cells.append(f'<td><ul>{"".join(items)}</ul></td>' if items
                         else '<td><span class="none">本期無</span></td>')
        rows.append(f'<tr><th>{e(ax["label"])}<br><span style="font-weight:400;letter-spacing:0">'
                    f'{e(ax["desc"])}</span></th>{"".join(cells)}</tr>')
    rheads = "".join(
        f'<th>{e(r["label"])}<br><span style="font-weight:400;letter-spacing:0">'
        + "・".join(e(vendors.get(v, {}).get("label", v).split(" · ")[-1]) for v in r["vendors"])
        + "</span></th>" for r in regions)
    return (f'<h2>① 跨區域功能對照表<span class="n">功能軸 × 區域陣營</span></h2>'
            f'<p class="lead">同一個功能軸上，兩個陣營各做了什麼。空格是「本期沒做」，不是「做不到」。</p>'
            f'<div class="scroll"><table><thead><tr><th style="min-width:150px">功能軸</th>{rheads}'
            f'</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


def sec_cross(d) -> str:
    out = []
    for c in d.get("cross_reads", []):
        fals = ""
        if c.get("falsification"):
            who = ""
            if c.get("owner") or c.get("due"):
                who = (f'<span class="who">負責人：<b>{e(c.get("owner", "—"))}</b>'
                       f'　·　期限：<b>{e(c.get("due", "—"))}</b></span>')
            fals = (f'<div class="block fals"><span class="tag">★ 可推翻門檻 · FALSIFICATION</span>'
                    f'{e(c["falsification"])}{who}</div>')
        res = ""
        fr = c.get("falsification_result")
        if fr:
            st = fr.get("status", "")
            rows = []
            for k, lab in (("method", "方法"), ("result", "結果"), ("verdict", "判定")):
                if fr.get(k):
                    rows.append(f'<dt>{lab}</dt><dd>{e(fr[k])}</dd>')
            sub = ""
            for key, icon in (("new_finding", "★ 衍生發現"), ("side_finding", "★ 副產品發現"),
                              ("self_critique", "★ 自我批判")):
                x = fr.get(key)
                if x:
                    who = ""
                    if x.get("owner") or x.get("due"):
                        who = (f'<br><span style="color:var(--dim);font-size:12.5px">負責人 '
                               f'<b>{e(x.get("owner","—"))}</b>　·　期限 <b>{e(x.get("due","—"))}</b></span>')
                    extra = "".join(f'<br><span style="color:var(--dim);font-size:12.5px">'
                                    f'{lb}：{e(x[kk])}</span>'
                                    for kk, lb in (("next", "下一步"), ("next_threshold", "下期新門檻"))
                                    if x.get(kk))
                    sub += (f'<div class="sub"><b>{icon}　{e(x.get("id",""))} {e(x.get("title",""))}</b>'
                            f'{e(x.get("body",""))}<br>{e(x.get("so_what",""))}{who}{extra}</div>')
            lim = f'<div class="lim">⚠️ 限制：{e(fr["limitations"])}</div>' if fr.get("limitations") else ""
            res = (f'<div class="res {e(st)}"><span class="st">實驗結果 · {e(st)}'
                   f'　（{e(fr.get("executed_at",""))}　{e(fr.get("executed_by",""))}）</span>'
                   f'<dl>{"".join(rows)}</dl>{sub}{lim}</div>')
        out.append(f'<div class="card"><div class="hd"><span class="date">{e(c.get("id"))}</span>'
                   f'<h3>{e(c.get("title"))}</h3></div>'
                   f'<div class="block obs"><span class="tag">依據 · OBSERVED</span>{e(c.get("body"))}</div>'
                   f'<div class="block mean"><span class="tag">意義 · 編輯部詮釋</span>{e(c.get("so_what"))}</div>'
                   f'{fals}{res}</div>')
    n_done = sum(1 for c in d.get("cross_reads", []) if c.get("falsification_result"))
    return (f'<h2>② 跨區域判讀<span class="n">{len(out)} 條　·　'
            f'已執行可推翻實驗 {n_done}／{len(out)}</span></h2>'
            f'<p class="lead">★ 這一節是本頁唯一有決策價值的部分。上面的表告訴你發生了什麼，這一節告訴你所以呢。'
            f'<b>每一條都必須帶「可推翻門檻」——沒有門檻的判讀只是評論，不是尺。</b></p>{"".join(out)}')


def sec_platform(d) -> str:
    pg = d.get("platform_gap")
    if not pg:
        return ""
    t = pg.get("totals", {})
    stats = "".join(f'<div class="stat"><b>{e(v)}</b><span>{e(k)}</span></div>' for k, v in [
        ("文字／理解模型", t.get("text")), ("圖片生成", t.get("image")),
        ("影片生成", t.get("video")), ("合計", t.get("sum")), ("帳戶餘額 credit", t.get("balance_credit"))]
        if v is not None)
    vc = "　".join(f'{e(x["label"])} <b>{e(x["n"])}</b>' for x in pg.get("vendor_counts", []))
    rows = "".join(
        f'<tr><td>{e(r.get("released"))}</td>'
        f'<td class="{"on-y" if r.get("status") == "on" else "on-n"}">'
        f'{"✅ 已上架" if r.get("status") == "on" else "❌ 查無"}</td>'
        f'<td><code>{e(r.get("platform_id"))}</code></td><td>{e(r.get("note"))}</td></tr>'
        for r in pg.get("rows", []))
    finds = "".join(
        f'<div class="card"><div class="hd"><span class="date">{e(x.get("id"))}</span>'
        f'<h3>{e(x.get("title"))}</h3></div>'
        f'<div class="block obs"><span class="tag">觀察 · OBSERVED</span>{e(x.get("body"))}</div>'
        f'<div class="block mean"><span class="tag">意義 · 編輯部詮釋</span>{e(x.get("so_what"))}</div></div>'
        for x in pg.get("findings", []))
    return (f'<h2>③ {e(pg.get("title"))}<span class="n">{ev_badge(pg.get("evidence", "E1"))}'
            f'　實測於 {e(pg.get("measured_at"))}</span></h2>'
            f'<p class="lead">{e(pg.get("note"))}</p>'
            f'<div class="stats">{stats}</div>'
            f'<p class="lead">文字模型廠商分布：{vc}</p>'
            f'<div class="banner"><b>⚠️ 方法的結構限制</b><br>{e(pg.get("method_caveat"))}</div>'
            f'<div class="scroll"><table><thead><tr><th>本期／近期發布</th><th>平台</th>'
            f'<th>model_id</th><th>備註</th></tr></thead><tbody>{rows}</tbody></table></div>'
            f'<div style="height:16px"></div>{finds}')


def sec_detail(d, vendors, axes, regions, feats) -> str:
    axmap = {a["id"]: a["label"] for a in axes}
    det = []
    for rg in regions:
        det.append(f'<h2>④ 逐廠明細 · {e(rg["label"])}</h2>')
        for vid in rg.get("vendors", []):
            v = vendors.get(vid, {})
            vf = sorted([f for f in feats if f.get("vendor") == vid], key=lambda x: (x.get("date") or "9999"))
            det.append(f'<p class="lead" style="margin-top:18px;font-size:15px;'
                       f'color:{e(v.get("color", "#888"))};font-weight:700">{e(v.get("label", vid))}'
                       f'　<span style="color:var(--dim);font-weight:400;font-size:13px">{len(vf)} 項</span></p>')
            if not vf:
                det.append('<div class="card"><span class="none">本期未檢索到發布。</span></div>')
            for f in vf:
                note = f'<div class="notice">{e(f["date_note"])}</div>' if f.get("date_note") else ""
                srcs = "".join(f'<a href="{e(u)}" target="_blank" rel="noopener">'
                               f'{e(u.split("//")[-1][:56])}…</a>' for u in f.get("sources", []))
                # ★ 對外資料集沒有 meaning。不補一句話填滿版面——缺就讓它缺。
                mean = (f'<div class="block mean"><span class="tag">意義 · 編輯部詮釋</span>'
                        f'{e(f.get("meaning"))}</div>') if f.get("meaning") else ""
                hay = " ".join(str(f.get(k) or "") for k in
                               ("id", "title", "observed", "product", "vendor")).lower()
                det.append(
                    f'<div class="card f" data-vendor="{e(f.get("vendor"))}" '
                    f'data-axis="{e(f.get("axis"))}" data-ev="{e(f.get("evidence"))}" '
                    f'data-hay="{e(hay)}"><div class="hd">'
                    f'<span class="date">{e(f.get("date") or "日期未取得")}</span>'
                    f'<span class="pill" style="background:{e(v.get("color", "#888"))}">{e(f.get("product"))}</span>'
                    f'<span class="axis">{e(axmap.get(f.get("axis"), f.get("axis")))}</span>'
                    f'{ev_badge(f.get("evidence", "—"))}</div>'
                    f'<h3>{e(f.get("title"))}</h3>{note}'
                    f'<div class="block obs"><span class="tag">觀察 · OBSERVED</span>{e(f.get("observed"))}</div>'
                    f'{mean}'
                    f'<div class="src">來源：{srcs or NO_SRC}</div></div>')
    return "".join(det)


def sec_corrections(d) -> str:
    c = d.get("corrections")
    if not c:
        return ""
    items = "".join(
        f'<div class="fix"><div class="t">{e(x.get("id"))}　{e(x.get("target"))}</div>'
        f'<span class="was">v1.0：{e(x.get("was"))}</span>'
        f'<span class="now">→ {e(x.get("now"))}　{ev_badge(x.get("evidence", "—"))}</span>'
        f'<span class="imp">影響：{e(x.get("impact"))}</span></div>'
        for x in c.get("items", []))
    return (f'<h2>⑤ 修正紀錄<span class="n">{len(c.get("items", []))} 項被推翻</span></h2>'
            f'<p class="lead">{e(c.get("note"))}</p>{items}')


def sec_review(d) -> str:
    r = d.get("external_review")
    if not r:
        return ""
    acc = "".join(f'<div class="rv acc"><span class="id">{e(x.get("id"))}</span>{e(x.get("finding"))}'
                  f'<span class="act">{e(x.get("action"))}</span></div>' for x in r.get("accepted", []))
    rej = "".join(f'<div class="rv rej"><span class="id">{e(x.get("id"))}</span>{e(x.get("finding"))}'
                  f'<span class="act">{e(x.get("action"))}</span></div>' for x in r.get("rejected", []))
    meta = (f'<div class="banner"><b>★ 方法論收穫</b><br>{e(r.get("meta_finding"))}</div>'
            if r.get("meta_finding") else "")
    return (f'<h2>⑥ {e(r.get("title"))}<span class="n">{ev_badge(r.get("evidence_class", "E5")[:2])}</span></h2>'
            f'<p class="lead">覆核者 <b>{e(r.get("reviewer"))}</b>　·　{e(r.get("date"))}　·　'
            f'{e(r.get("cost"))}<br>通道：{e(r.get("channel"))}<br>為什麼做：{e(r.get("why"))}<br>'
            f'證據等級：{e(r.get("evidence_class"))}</p>'
            f'<p class="lead" style="font-weight:700;color:var(--mean-line)">已採納 '
            f'{len(r.get("accepted", []))} 項</p>{acc}'
            f'<p class="lead" style="font-weight:700;color:var(--gap-line);margin-top:18px">'
            f'未採納 {len(r.get("rejected", []))} 項</p>{rej}{meta}')


def sec_kol(d, vendors) -> str:
    kol = d.get("kol", {})
    ks = []
    for it in kol.get("items", []):
        cls, name = ("bili", "Bilibili") if it.get("platform") == "bilibili" else ("yt", "YouTube")
        unv = "" if it.get("verified") else '<span class="unv">連結未驗證</span>'
        vlabel = vendors.get(it.get("vendor"), {}).get("label", it.get("vendor", ""))
        ks.append(f'<a href="{e(it.get("url"))}" target="_blank" rel="noopener">'
                  f'<span class="plat {cls}">{name}　·　{e(vlabel)}{unv}</span>{e(it.get("title"))}</a>')
    return (f'<h2>⑦ KOL 與網紅介紹影片<span class="n">{len(ks)} 支</span></h2>'
            f'<p class="lead">{e(kol.get("note"))}</p><div class="kol">{"".join(ks)}</div>')


def sec_gaps(d) -> str:
    gs = []
    for g in d.get("gaps", []):
        solved = "solved" if "已解決" in (g.get("text") or "") else ""
        gs.append(f'<div class="gap {solved}"><span class="id">{e(g.get("id"))}</span>{e(g.get("text"))}'
                  f'<span class="imp">影響：{e(g.get("impact"))}</span></div>')
    return (f'<h2>⑧ 未取得與已知矛盾<span class="n">{len(gs)} 項</span></h2>'
            f'<p class="lead">抓不到、查不到、來源互相矛盾的，一律寫在這裡。'
            f'<b>誠實輸出「未取得」不得被懲罰</b>——沒有這一節，上面七節看起來會比它實際上更可信。'
            f'綠色為本期已解決。</p>{"".join(gs)}')


# ── 版面組裝 ──────────────────────────────────────────────────────────────
def nav(cur: str) -> str:
    items = [("/", "功能表 Feature Radar"), ("/sources", "資訊源與提報"),
             ("/api/v1", "API")]
    if INTERNAL:
        items += [("/events", "型號變動 Events"), ("/benchmarks", "Benchmark（內部）")]
    return ('<div class="nav">'
            + "".join(f'<a href="{h}" class="{"on" if h == cur else ""}">{e(t)}</a>'
                      for h, t in items)
            + "</div>")


def shell(title: str, sub: str, meta: str, cur: str, body: str) -> bytes:
    head = (f'<header class="top"><div class="wrap"><h1>{e(title)}'
            f'<span class="sub">{e(sub)}</span></h1>'
            f'<div class="meta">{meta}</div>{nav(cur)}</div></header>')
    foot = ("""<footer>
<b>AI Token King · Token Intelligence</b>　由 AI Token King 編輯部維護<br>
事實來源＝本 repo 的 <code>data/</code>，本服務<b>不寫入任何資料</b>、無資料庫、無登入、
<b>runtime 不呼叫任何付費 API</b>——每有人開網頁就打閘道，等於把「看報表」變成「花錢」。<br>
本頁為<b>研究性整理，非投資建議、非採購建議、不構成任何對外承諾</b>。
</footer></div>""")
    return page(title, head + '<div class="wrap">' + body + foot)


def render_sources() -> bytes:
    d = load_sources()
    if d is None or d.get("_error"):
        return shell("資訊源與提報", "AI Token King · Token Intelligence", "—", "/sources",
                     f'<div class="banner">{e((d or {}).get("_error", "查無資訊源清單"))}</div>')

    REPO_URL = "https://github.com/firekou/Aitokenking_token_intelligence"
    STAT = {"ok": ("可取得", "none"), "partial": ("部分可取得", "pend"),
            "blocked": ("取不到", "stop"), "unknown": ("尚未建立路徑", "stop")}
    rows = []
    for x in d.get("sources", []):
        lbl, cls = STAT.get(x.get("status"), (x.get("status"), "none"))
        rows.append(
            f'<tr><td><b>{e(x.get("label"))}</b></td>'
            f'<td><a href="{e(x.get("url"))}" target="_blank" rel="noopener">'
            f'{e(str(x.get("url"))[:58])}…</a></td>'
            f'<td>{e(x.get("type"))}</td>'
            f'<td><span class="pill {cls}">{e(lbl)}</span></td>'
            f'<td>{e(x.get("note") or "—")}</td></tr>')

    pol = "".join(f"<li>{e(x)}</li>" for x in d.get("fetch_policy", []))
    gaps = "".join(f'<div class="gap"><span class="id">⬜</span>{e(x)}</div>'
                   for x in d.get("known_gaps", []))
    how = d.get("how_to_contribute", {})

    body = (f'<div class="banner"><b>{e(d.get("why_public"))}</b></div>'
            f'<h2>提報：兩種，都走 GitHub Issue</h2>'
            f'<div class="cards2">'
            f'<div class="card"><h3>我們漏了誰</h3><p>{e(how.get("missing_source"))}</p>'
            f'<p><a href="{REPO_URL}/issues/new?template=suggest-source.yml" '
            f'target="_blank" rel="noopener">→ 提報資訊源</a></p></div>'
            f'<div class="card"><h3>哪一筆寫錯了</h3><p>{e(how.get("wrong_entry"))}</p>'
            f'<p><a href="{REPO_URL}/issues/new?template=report-error.yml" '
            f'target="_blank" rel="noopener">→ 提報錯誤</a></p></div></div>'
            f'<div class="gap"><span class="id">★ 提報之後會發生什麼</span>'
            f'{e(how.get("review"))}</div>'
            f'<h2>資訊源清單<span class="n">{len(d.get("sources", []))} 個</span></h2>'
            f'<div class="scroll"><table><thead><tr><th>廠商</th><th>官方來源</th>'
            f'<th>類型</th><th>取得狀態</th><th>備註</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>'
            f'<h2>抓取原則</h2><ul>{pol}</ul>'
            f'<h2>已知缺口<span class="n">不隱藏</span></h2>{gaps}')
    return shell("資訊源與提報", "AI Token King · Token Intelligence",
                 f'清單更新於 {e(d.get("updated_at"))}　·　歡迎提報遺漏與錯誤', "/sources", body)


def render_events() -> bytes:
    evs = load_events()
    banner = ('<div class="banner"><b>⚠️ 偵測自動、判讀人工、發布人工——三段不得合併</b><br>'
              '本頁的每一筆都是機器比對兩份平台快照的結果，<b>尚未經人判讀</b>。'
              '本 repo 沒有任何會自動發布的路徑：<code>published</code> 恆為 <code>false</code>，'
              '<code>reviewed_by</code> 只能由人手動填進 JSON 並 commit。<br>'
              '★ <b>數量是數量，不是曝險。</b>以型號數佔比判斷退役或成本風險已被 CR-07 否證'
              '（型號數 2.8% vs 實際花費 81.2%）——曝險必須以花費加權。</div>')

    if not evs:
        body = banner + ('<h2>尚無 event</h2>'
                         '<div class="gap"><span class="id">空的不是故障</span>'
                         'event 需要<b>兩份</b>平台快照才能比對，目前 <code>data/platform/</code> 只有一份。'
                         '這是「還沒有量測」，不是「量測結果為 0」——'
                         '<b>0 看起來像量測結果，空白不畫成 0</b>。'
                         '<span class="imp">產生第一筆：'
                         '<code>python3 tools/fetch_platform_models.py --out '
                         'data/platform/platform-snapshot-&lt;日期&gt;.json</code> → '
                         '<code>python3 tools/detect_changes.py --write</code></span></div>')
        return shell("型號變動 Events", "AI Token King · Token Intelligence",
                     "S2 §3.1 事件偵測　·　離線比對兩份快照，不呼叫任何 API", "/events", body)

    cards = []
    for ev in evs:
        if ev.get("_error"):
            cards.append(f'<div class="banner">{e(ev["_error"])}</div>')
            continue
        v = ev.get("verdict", "?")
        cls = "pend" if v == "PENDING_HUMAN" else "none"
        c = ev.get("counts", {})
        rows = "".join(
            f'<tr><td>{e(lbl)}</td><td>{c.get(k, 0)}</td></tr>'
            for k, lbl in (("added", "新增型號"), ("removed", "消失型號"),
                           ("moved_category", "換分類"), ("price_changed", "價格欄位變動"),
                           ("context_changed", "context 變動"),
                           ("metadata_changed", "詮釋資料變動")))
        unk = ev.get("unknown_categories") or []
        unk_html = (f'<div class="gap"><span class="id">⬜ unknown</span>'
                    f'分類 {e("、".join(unk))} 只出現在其中一份快照，已整批排除比對——'
                    f'<b>「我們沒看到」不等於「它下架了」</b>。</div>') if unk else ""
        det = []
        for key, lbl in (("price_changed", "價格欄位變動"), ("added", "新增"),
                         ("removed", "消失"), ("moved_category", "換分類")):
            for it in (ev.get("changes", {}).get(key) or [])[:20]:
                if key == "price_changed":
                    det.append(f'<li><b>{e(it["id"])}</b>　{e(it["from"])} → {e(it["to"])}'
                               f'（方向 {e(it["direction"])}，<b>單位未確認</b>，不換算金額）</li>')
                elif key == "moved_category":
                    det.append(f'<li><b>{e(it["id"])}</b>　{e(it["from"])} → {e(it["to"])}</li>')
                else:
                    det.append(f'<li>{e(lbl)}：<b>{e(it["id"])}</b>'
                               f'（{e(it.get("category"))}／{e(it.get("provider"))}）</li>')
        cards.append(
            f'<div class="card"><div class="hd"><h3>{e(ev.get("event_id"))}'
            f'<span class="pill {cls}">{e(v)}</span></h3></div>'
            f'<div class="act">{e(ev["from_snapshot"].get("measured_at"))} → '
            f'{e(ev["to_snapshot"].get("measured_at"))}　·　偵測於 {e(ev.get("detected_at"))}'
            f'　·　比對分類 {e("、".join(ev.get("compared_categories", [])))}</div>'
            f'<div class="scroll"><table><thead><tr><th>類別</th><th>筆數</th></tr></thead>'
            f'<tbody>{rows}</tbody></table></div>'
            + (f'<ul>{"".join(det)}</ul>' if det else "")
            + unk_html
            + "".join(f'<div class="gap"><span class="id">注意</span>{e(cv)}</div>'
                      for cv in ev.get("caveats", []))
            + '</div>')

    body = banner + f'<h2>型號變動 Events<span class="n">{len(evs)} 筆</span></h2>' + "".join(cards)
    return shell("型號變動 Events", "AI Token King · Token Intelligence",
                 "S2 §3.1 事件偵測　·　離線比對兩份快照，不呼叫任何 API", "/events", body)


def render_benchmarks() -> bytes:
    d = load_bench()
    if d is None or d.get("_error"):
        return shell("真實任務 Benchmark", "AI Token King · Token Intelligence", "—",
                     "/benchmarks",
                     f'<div class="banner">{e((d or {}).get("_error", "查無帳本檔案"))}</div>')

    b = d.get("budget", {})
    fx = b.get("fx") or {}
    has_fx = fx.get("usd_twd") is not None and fx.get("source")
    usd = sum(t["cost"]["usd"] for t in d["tasks"]
              if isinstance(t.get("cost", {}).get("usd"), (int, float)))
    creds = sum(t["cost"]["credits"] for t in d["tasks"]
                if not isinstance(t.get("cost", {}).get("usd"), (int, float))
                and isinstance(t.get("cost", {}).get("credits"), (int, float)))
    if has_fx:
        twd = usd * float(fx["usd_twd"])
        status = "STOP_AND_ESCALATE" if twd > float(b.get("monthly_limit_twd", 0)) else "OK"
        amt = f"US${usd:.4g} ≈ NT${twd:,.2f}"
    else:
        status = "CANNOT_EVALUATE"
        amt = f"US${usd:.4g}　·　NT$ 換算不可得"
    scls = "stop" if status != "OK" else "none"

    brake = (f'<div class="card"><div class="hd"><h3>BR-3 成本煞車'
             f'<span class="pill {scls}">{e(status)}</span></h3></div>'
             f'<div class="stats"><div class="stat"><b>{e(amt)}</b>'
             f'<span>已計金額（上限 NT${e(b.get("monthly_limit_twd"))}／月）</span></div>'
             f'<div class="stat"><b>{creds}</b><span>credits 未換算成金額</span></div>'
             f'<div class="stat"><b>{e(b.get("escalate_to"))}</b><span>超標升級對象</span></div></div>'
             + ("" if has_fx else
                '<div class="gap"><span class="id">為什麼是 CANNOT_EVALUATE 而不是綠燈</span>'
                '帳本裡的錢是 US$，門檻是 NT$，中間需要匯率，而我方沒有具名來源的匯率。'
                '隨手填一個數字，煞車會給出一個看起來很精確的判定——'
                '<b>一道量不到的煞車，不能報告自己是綠的</b>。'
                '<span class="imp">要讓它能動：把 <code>budget.fx</code> 的 rate／as_of／source '
                '三個欄位填上並 commit。這是人的動作。</span></div>')
             + f'<div class="act">記帳方式：{e(b.get("method"))}</div></div>')

    cards = []
    for t in d["tasks"]:
        c = t["cost"]
        money = (f'US${c["usd"]}' if isinstance(c.get("usd"), (int, float))
                 else (f'{c["credits"]} credits' if isinstance(c.get("credits"), (int, float))
                       else "未量測"))
        finds = "".join(f'<li><b>{e(f["metric"])}</b>：{e(f["value"])}'
                        f'<span class="act">{e(f.get("note"))}</span></li>'
                        for f in t.get("findings", []))
        gaps = "".join(f'<div class="gap"><span class="id">⬜</span>{e(g)}</div>'
                       for g in t.get("gaps", []))
        disc = t.get("workload", {}).get("discrepancy")
        disc_html = (f'<div class="gap"><span class="id">來源矛盾 · {e(disc["status"])}</span>'
                     f'{e(disc["field"])}：{e(disc["values"])}　{e(disc["note"])}'
                     f'<span class="imp">{e("；".join(disc["sources"]))}</span></div>') if disc else ""
        cards.append(
            f'<div class="card"><div class="hd"><h3>{e(t["title"])}'
            f'{ev_badge(t.get("evidence", "E1"))}</h3></div>'
            f'<div class="act">{e(t["id"])}　·　{e(t["run_date"])}　·　成本 <b>{e(money)}</b>'
            f'　·　來源 {e(t["source_project"])}</div>'
            f'<p>{e(t.get("why_this_task"))}</p>'
            f'<ul>{finds}</ul>{disc_html}{gaps}</div>')

    rules = "".join(f"<li>{e(r)}</li>" for r in d.get("rules", []))
    notin = "".join(f"<li>{e(x)}</li>" for x in d.get("not_in_this_ledger", []))
    banner = ('<div class="banner"><b>本帳本只收 E1（我方親自跑過）。</b>'
              '他人自述屬 E6，不進本表——這條由 <code>tools/benchmark_ledger.py</code> 檢核，'
              '不是靠自律。<br>成本查不到寫 <code>NOT_MEASURED</code>，'
              '<b>不得寫 0</b>——0 看起來像量測結果。</div>')
    body = (banner + f'<h2>BR-3 成本煞車</h2>' + brake
            + f'<h2>真實任務<span class="n">{len(d["tasks"])} 項　·　全部 E1 實測</span></h2>'
            + "".join(cards)
            + f'<h2>本帳本的規則</h2><ul>{rules}</ul>'
            + f'<h2>刻意不收進本帳本的東西</h2><ul>{notin}</ul>')
    return shell("真實任務 Benchmark", "AI Token King · Token Intelligence",
                 f'S2 §3.2　·　彙整 {e(d.get("compiled_at"))}　·　{e(d.get("compiled_by"))}',
                 "/benchmarks", body)


def render_home(period: str, d: dict, periods: list[str]) -> bytes:
    if d.get("_error"):
        return page("AI Feature Radar", f'<div class="wrap"><div class="banner">{e(d["_error"])}</div></div>')

    vendors = {v["id"]: v for v in d.get("vendors", [])}
    axes, regions, feats = d.get("axes", []), d.get("regions", []), d.get("features", [])
    evc = {}
    for f in feats:
        evc[f.get("evidence", "—")] = evc.get(f.get("evidence", "—"), 0) + 1
    evsum = "　".join(f"{k} × {v}" for k, v in sorted(evc.items()))

    tabs = "".join(f'<a href="/p/{e(p)}" class="{"on" if p == period else ""}">{e(p)}</a>' for p in periods)
    w = d.get("window", {})
    rev = f'　·　修訂 {e(d.get("revised_at"))}' if d.get("revised_at") else ""
    head = f"""<header class="top"><div class="wrap">
<h1>AI 新功能表 · Feature Radar<span class="sub">AI Token King · Token Intelligence</span></h1>
<div class="meta">觀測期 {e(d.get('period_label'))}（{e(w.get('from'))} ～ {e(w.get('to'))}）
　·　彙整 {e(d.get('compiled_at'))}{rev}　·　{e(d.get('compiled_by'))}
　·　<code>{e(d.get('version', 'v1.0'))} {e(d.get('status', '—'))}</code>
<br>收錄 {len(feats)} 項功能 × {len(vendors)} 家廠商　·　證據強度分布：{e(evsum)}</div>
<div class="periods">{tabs}</div>{nav("/")}</div></header>"""

    banner = f"""<div class="banner">
<b>⚠️ 證據強度聲明（不可關閉）</b><br>{e(d.get('evidence_note'))}<br>
本頁的<b>「觀察」</b>是廠商宣布了什麼，證據強度是<b>憑什麼這樣說</b>——兩者在資料結構上分開儲存，不得互相代替。<br>
★ <b>本對外版沒有判讀層</b>：每一筆只有「發生了什麼」，沒有「這代表什麼」。
這是<b>缺，不是零</b>——對外判讀尚未撰寫，寫好之前不拿一句話填滿版面。</div>"""

    body = ("".join([
        head, '<div class="wrap">', banner,
        sec_matrix(d, vendors, axes, regions, feats),
        sec_cross(d),
        sec_platform(d),
        sec_filter(d),
        sec_detail(d, vendors, axes, regions, feats),
        sec_corrections(d),
        sec_review(d),
        sec_kol(d, vendors),
        sec_gaps(d),
        """<footer>
<b>AI 新功能表 · Feature Radar</b>　由 AI Token King 編輯部維護<br>
事實來源＝<code>data/radar/&lt;期別&gt;.json</code>，本服務不寫入任何資料、無資料庫、無登入。
要修正內容請改該 JSON 並推 commit——<b>GitHub 仍是唯一事實來源</b>。<br>
本頁為<b>研究性整理，非投資建議、非採購建議、不構成任何對外承諾</b>。
廠商自宣基準屬 E6，不得作為選型唯一依據。<br>
API：<code>/api/state</code>　·　<code>/api/""" + e(period) + """.json</code>　·　<code>/api/events</code>　·　<code>/api/benchmarks</code>
</footer></div>"""]))
    return page(f"AI 新功能表 · {d.get('period_label', '')}", body)


# ── HTTP ──────────────────────────────────────────────────────────────────
class Handler(BaseHTTPRequestHandler):
    server_version = "TokenIntelligence/1.0"

    def log_message(self, fmt, *args):
        print(f"[token-intel] {self.address_string()} {fmt % args}", flush=True)

    def _send(self, code: int, ctype: str, payload: bytes):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        # 對外資料集：任何人都可以接。CC BY 4.0，引用請標來源與 measured_at。
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.end_headers()
        self.wfile.write(payload)

    def _api_v1(self, path: str, raw: str):
        """對外查詢 API。★ 只讀、只算，不寫入任何東西。"""
        from urllib.parse import parse_qs, urlparse
        q = parse_qs(urlparse(raw).query)
        one = lambda k, d=None: (q.get(k) or [d])[0]

        def send(obj, code=200):
            return self._send(code, "application/json; charset=utf-8",
                              json.dumps(obj, ensure_ascii=False, indent=2).encode())

        periods = list_periods()
        tail = path[len("/api/v1/"):]

        if tail == "periods":
            return send({"periods": periods, "latest": periods[0] if periods else None})

        if tail == "sources":
            src = load_sources()
            return send(src if src else {"error": "not found"}, 200 if src else 404)

        if not periods:
            return send({"error": "no data"}, 404)

        period = one("period") or periods[0]
        d = load_period(period)
        if d is None:
            return send({"error": f"unknown period: {period}"}, 404)

        if tail == "vendors":
            return send({"period": period, "vendors": d.get("vendors", []),
                         "regions": d.get("regions", [])})
        if tail == "axes":
            return send({"period": period, "axes": d.get("axes", [])})

        if tail == "features":
            feats = d.get("features", [])
            vendor, axis = one("vendor"), one("axis")
            ev, since, text = one("evidence"), one("since"), (one("q") or "").strip().lower()
            if vendor:
                feats = [f for f in feats if f.get("vendor") == vendor]
            if axis:
                feats = [f for f in feats if f.get("axis") == axis]
            if ev:
                feats = [f for f in feats if f.get("evidence") == ev.upper()]
            if since:
                feats = [f for f in feats if str(f.get("date") or "") >= since]
            if text:
                feats = [f for f in feats
                         if text in json.dumps(f, ensure_ascii=False).lower()]
            try:
                limit = max(1, min(int(one("limit", "200")), 500))
            except ValueError:
                limit = 200
            return send({
                "period": period,
                "query": {k: one(k) for k in ("vendor", "axis", "evidence", "since", "q")
                          if one(k)},
                "count": len(feats),
                "returned": min(len(feats), limit),
                "features": feats[:limit],
                "note": "observed ＝ 廠商宣布了什麼；evidence ＝ 憑什麼這樣說。"
                        "本資料集不含判讀層。",
            })

        return send({"error": f"unknown endpoint: {path}"}, 404)

    def do_GET(self):
        path = self.path.split("?", 1)[0].rstrip("/") or "/"
        periods = list_periods()

        if path == "/healthz":
            return self._send(200, "text/plain; charset=utf-8", b"ok")

        if path == "/api/state":
            return self._send(200, "application/json; charset=utf-8", json.dumps(
                {"periods": periods, "latest": periods[0] if periods else None,
                 "data_dir": str(DATA_DIR), "source_of_truth": "GitHub repo · data/",
                 "events": len(load_events()),
                 "benchmark_ledger": BENCH_FILE.is_file(),
                 "runtime_calls_paid_api": False},
                ensure_ascii=False, indent=2).encode())

        if path == "/api/v1" or path == "/api/v1/index.json":
            return self._send(200, "application/json; charset=utf-8", json.dumps({
                "name": "AI Token King · Token Intelligence API",
                "version": "v1",
                "license": "CC BY 4.0（資料）· MIT（程式）",
                "source_of_truth": "https://github.com/firekou/Aitokenking_token_intelligence",
                "public_dataset": not INTERNAL,
                "endpoints": {
                    "/api/v1/periods": "有哪些期別",
                    "/api/v1/vendors": "涵蓋哪些廠商",
                    "/api/v1/axes": "功能軸定義",
                    "/api/v1/features": "查詢功能條目。參數 period／vendor／axis／evidence／q／since／limit",
                    "/api/v1/sources": "本表的資訊源清單（歡迎提報遺漏）",
                },
                "notes": [
                    "每一筆的 observed 是廠商宣布了什麼，evidence 是憑什麼這樣說。",
                    "★ 本對外資料集不含判讀層——沒有『這代表什麼』。那是缺，不是零。",
                    "E6（廠商自宣基準）不得作為選型唯一依據。",
                ],
            }, ensure_ascii=False, indent=2).encode())

        if path.startswith("/api/v1/"):
            return self._api_v1(path, self.path)

        if path == "/sources":
            return self._send(200, "text/html; charset=utf-8", render_sources())

        # ★ 內部頁面（成本、BR-3 預算煞車、型號變動待審佇列）預設不對外。
        #   它們不是「機密」，是**對外沒有意義而且會被誤讀**的內部治理欄位。
        if path in ("/events", "/benchmarks") and not INTERNAL:
            return self._send(404, "text/html; charset=utf-8", page(
                "404", '<div class="wrap"><div class="banner">'
                '這一頁是內部治理視圖（成本帳本與預算煞車），不在對外版。<br>'
                '<a href="/">← 回功能表</a></div></div>'))

        if path == "/events":
            return self._send(200, "text/html; charset=utf-8", render_events())

        if path == "/benchmarks":
            return self._send(200, "text/html; charset=utf-8", render_benchmarks())

        if path in ("/api/events", "/api/benchmarks") and not INTERNAL:
            return self._send(404, "application/json; charset=utf-8",
                              b'{"error":"internal view; not part of the public dataset"}')

        if path == "/api/events":
            return self._send(200, "application/json; charset=utf-8", json.dumps(
                {"events": load_events(),
                 "note": "verdict 只會是 PENDING_HUMAN 或 NO_CHANGE；published 恆為 false。"
                         "偵測自動、判讀人工、發布人工——三段不得合併。"},
                ensure_ascii=False, indent=2).encode())

        if path == "/api/benchmarks":
            b = load_bench()
            if b is None:
                return self._send(404, "application/json; charset=utf-8", b'{"error":"not found"}')
            return self._send(200, "application/json; charset=utf-8",
                              json.dumps(b, ensure_ascii=False, indent=2).encode())

        m = re.match(r"^/api/(\d{4}-\d{2})\.json$", path)
        if m:
            d = load_period(m.group(1))
            if d is None:
                return self._send(404, "application/json; charset=utf-8", b'{"error":"not found"}')
            return self._send(200, "application/json; charset=utf-8",
                              json.dumps(d, ensure_ascii=False, indent=2).encode())

        if not periods:
            return self._send(200, "text/html; charset=utf-8", page(
                "AI Feature Radar",
                '<div class="wrap"><div class="banner"><b>尚無資料。</b><br>'
                f'在 <code>{e(DATA_DIR)}</code> 放一個 <code>YYYY-MM.json</code> 即可。<br>'
                '這不是錯誤，是還沒有東西可看——空白不畫成 0。</div></div>'))

        m = re.match(r"^/p/(\d{4}-\d{2})$", path)
        period = m.group(1) if m else periods[0]
        d = load_period(period)
        if d is None:
            return self._send(404, "text/html; charset=utf-8",
                              page("404", '<div class="wrap"><div class="banner">查無此期別。</div></div>'))
        return self._send(200, "text/html; charset=utf-8", render_home(period, d, periods))


def main():
    port = int(os.environ.get("PORT", "8080"))
    print(f"[token-intel] REPO_ROOT={REPO}", flush=True)
    print(f"[token-intel] DATA_DIR={DATA_DIR} · 期別={list_periods()}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
