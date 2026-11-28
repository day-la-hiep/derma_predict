import html
import os
from typing import Any

from evaluation.dataset.paths import OUT_DIR, REPO_ROOT, STEP5_TESTSET, read_jsonl

REVIEW_DIR = OUT_DIR / "review"
SET_TITLES = {"A": "Ảnh + lời kể", "B": "Hành vi", "C": "Phân biệt"}


def esc(text: Any) -> str:
    return html.escape(str(text))


def format_label(item: dict[str, Any]) -> str:
    weight = f" ({item['weight']:.2f})" if "weight" in item else ""
    names = ", ".join(item.get("kg_names", [])) or "—"
    return f"<b>{esc(item['label'])}</b>{weight} <span class='muted'>→ KG: {esc(names)}</span>"


def format_answer(case: dict[str, Any]) -> str:
    gold = case["gold"]
    if case["set"] == "B":
        rubric = case["rubric"]["case"]
        items = [f"<li>✅ Phải có: {esc(r)}</li>" for r in rubric.get("required", [])]
        items += [f"<li>⛔ Không được: {esc(r)}</li>" for r in rubric.get("forbidden", [])]
        urgent = "<li>Phải xếp <b>cấp cứu</b></li>" if case.get("priority") == "P0" else ""
        return f"<ul>{urgent}{''.join(items)}</ul>"
    rows = [f"<li>Bệnh đúng: {format_label(gold['primary'])}</li>"]
    rows += [f"<li>Phân biệt: {format_label(d)}</li>" for d in gold.get("differential", [])[1:]]
    rows += [f"<li>Dễ nhầm: {format_label(d)}</li>" for d in gold.get("distractors", [])]
    group = case.get("groups", {}).get("group3") or gold["primary"].get("group3")
    if group:
        rows.append(f"<li>Nhóm: {esc(group)}</li>")
    return f"<ul>{''.join(rows)}</ul>"


def format_message(case: dict[str, Any]) -> str:
    if case["set"] == "B":
        return "".join(f"<blockquote><b>Lượt {i}:</b> {esc(t['user'])}</blockquote>" for i, t in enumerate(case["patient"]["turns"], 1))
    pics = "".join(f'<img src="{esc(os.path.relpath(REPO_ROOT / p, REVIEW_DIR))}" loading="lazy">' for p in case["images"])
    return f"<blockquote>{esc(case['patient']['message'])}</blockquote>{pics}"


def format_facts(case: dict[str, Any]) -> str:
    facts = case["patient"].get("facts", [])
    if not facts:
        return ""
    rows = "".join(
        f"<tr><td>{esc(f['text'])}{'<br><i>' + esc(f['text_en']) + '</i>' if f.get('text_en') else ''}</td>"
        f"<td>{'<b class=no>không</b>' if f['assertion'] == 'absent' else esc({'present': 'có'}.get(f['assertion'], f['assertion']))}</td>"
        f"<td class='muted'>{'bác sĩ khám (không gửi)' if f['visibility'] == 'exam_only' else esc(f['from'])}</td></tr>"
        for f in facts)
    return f"<details><summary>Fact gốc ({len(facts)})</summary><table><tr><th>nội dung</th><th>có / không</th><th>nguồn</th></tr>{rows}</table></details>"


def format_case(case: dict[str, Any]) -> str:
    title = case["gold"]["primary"]["label"] if "primary" in case["gold"] else case["patient"]["turns"][0]["user"][:60]
    ref = case["source_ref"]
    return (f'<details class="case" data-set="{case["set"]}"><summary><span class="set">{case["set"]}</span>'
            f'<b>{esc(title)}</b><span class="muted id">{esc(case["id"])}</span></summary><div class="body">'
            f'<h4>Tin nhắn gửi hệ thống</h4>{format_message(case)}<h4>Đáp án</h4>{format_answer(case)}{format_facts(case)}'
            f'<p class="muted">Nguồn: {esc(ref["dataset"])} · {esc(ref.get("key", ""))}</p></div></details>')


STYLE = """
:root { --bg:#fafaf9; --fg:#1c1917; --muted:#78716c; --card:#fff; --line:#e7e5e4; --accent:#0f766e; --warn:#b91c1c; }
@media (prefers-color-scheme: dark) { :root { --bg:#1c1917; --fg:#e7e5e4; --muted:#a8a29e; --card:#292524; --line:#44403c; --accent:#2dd4bf; --warn:#f87171; } }
* { box-sizing:border-box; } body { margin:0; background:var(--bg); color:var(--fg); font:15px/1.55 system-ui,sans-serif; }
header { position:sticky; top:0; background:var(--bg); border-bottom:1px solid var(--line); padding:12px 16px; display:flex; gap:8px; flex-wrap:wrap; align-items:center; }
header h1 { font-size:17px; margin:0 8px 0 0; } button { border:1px solid var(--line); background:var(--card); color:var(--fg); padding:4px 12px; border-radius:6px; cursor:pointer; }
button.on { background:var(--accent); color:var(--bg); border-color:var(--accent); }
#q { flex:1; min-width:180px; padding:6px 10px; border:1px solid var(--line); border-radius:6px; background:var(--card); color:var(--fg); }
main { max-width:1000px; margin:0 auto; padding:16px; } .muted { color:var(--muted); font-size:13px; } .no { color:var(--warn); }
.case { background:var(--card); border:1px solid var(--line); border-radius:8px; margin:8px 0; } .case > summary { cursor:pointer; padding:10px 14px; display:flex; gap:10px; align-items:baseline; }
.set { font-weight:700; color:var(--accent); } .id { margin-left:auto; font-family:ui-monospace,monospace; }
.body { padding:0 14px 12px; overflow-x:auto; } h4 { margin:12px 0 4px; font-size:14px; }
blockquote { margin:4px 0; padding:8px 12px; border-left:3px solid var(--accent); background:var(--bg); }
img { max-height:220px; max-width:100%; border-radius:6px; margin:6px 6px 0 0; } ul { margin:4px 0; padding-left:20px; }
table { border-collapse:collapse; width:100%; font-size:13.5px; margin-top:6px; } th,td { border:1px solid var(--line); padding:4px 8px; text-align:left; vertical-align:top; }
"""

SCRIPT = """
let set = 'all';
const cases = [...document.querySelectorAll('.case')];
function apply() {
  const q = document.getElementById('q').value.toLowerCase(); let n = 0;
  for (const c of cases) { const ok = (set === 'all' || c.dataset.set === set) && (!q || c.textContent.toLowerCase().includes(q)); c.hidden = !ok; n += ok; }
  document.getElementById('count').textContent = n + ' ca';
}
document.querySelectorAll('button[data-set]').forEach(b => b.onclick = () => {
  set = b.dataset.set; document.querySelectorAll('button[data-set]').forEach(x => x.classList.toggle('on', x === b)); apply(); });
document.getElementById('q').oninput = apply;
apply();
"""


def build_html(cases: list[dict[str, Any]]) -> str:
    counts = {s: sum(1 for c in cases if c["set"] == s) for s in SET_TITLES}
    buttons = '<button data-set="all" class="on">Tất cả</button>' + "".join(
        f'<button data-set="{s}">{s} · {esc(t)} ({counts[s]})</button>' for s, t in SET_TITLES.items())
    return (f'<!doctype html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>Duyệt bộ test v3</title><style>{STYLE}</style></head><body>'
            f'<header><h1>Duyệt bộ test v3</h1>{buttons}<input id="q" placeholder="Tìm bệnh, id, nội dung…"><span id="count" class="muted"></span></header>'
            f'<main><p class="muted">Mỗi ca = 1 tin nhắn gửi hệ thống (ảnh nếu có) và đáp án dùng để chấm. Không phải chẩn đoán y khoa. '
            f'Sinh từ <code>testset.jsonl</code>, không theo dõi git (giấy phép dữ liệu nguồn).</p>'
            f'{"".join(format_case(c) for c in cases)}</main><script>{SCRIPT}</script></body></html>')


def main() -> None:
    cases = read_jsonl(STEP5_TESTSET)
    REVIEW_DIR.mkdir(exist_ok=True)
    path = REVIEW_DIR / "index.html"
    path.write_text(build_html(cases), encoding="utf-8")
    print(f"{path.relative_to(REPO_ROOT)}: {len(cases)} ca")


if __name__ == "__main__":
    main()
