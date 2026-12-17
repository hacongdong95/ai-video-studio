import hashlib, re, subprocess, time
from pathlib import Path
import requests

DOC_EXPORT_URL = "https://docs.google.com/document/d/10W1lVDPBHoMvTOZfQ3G1y8uiLjJ6WzXcgs3gDvlrJzU/export?format=txt"
LOCAL_AFF = Path(r"C:\shopee_aff_tool\ket_qua_link_aff.txt")
REPO_AFF = Path("presets/shopee_aff_links_live.txt")
GAS_CFG = Path("presets/shopee_aff_sync_local.json")

def parse_links(raw: str) -> dict[int, str]:
    out = {}
    auto_i = 1
    for ln in (raw or "").splitlines():
        s = ln.strip()
        if not s:
            continue
        m_num = re.match(r"^\s*(\d+)\s*\\?[\.\):\-]", s)
        m_url = re.search(r"https?://\S+", s)
        url = m_url.group(0).rstrip(",;)") if m_url else ""
        if m_num:
            idx = int(m_num.group(1))
            if url:
                out[idx] = url
            elif idx not in out:
                out[idx] = ""
            auto_i = max(auto_i, idx + 1)
        elif url:
            while auto_i in out and out[auto_i]:
                auto_i += 1
            out[auto_i] = url
            auto_i += 1
    return out

def push_to_gdocs(content: str):
    if not GAS_CFG.exists():
        return
    try:
        import json
        cfg = json.loads(GAS_CFG.read_text(encoding="utf-8-sig"))
        url = str(cfg.get("gas_webapp_url") or "").strip()
        sec = str(cfg.get("gas_secret") or "su_do_sync_2026").strip()
        if url.endswith("/exec"):
            requests.post(url, json={"secret": sec, "content": content}, timeout=15)
    except Exception:
        pass

def sync_once(last_hash: str) -> str:
    doc_raw = ""
    try:
        r = requests.get(DOC_EXPORT_URL, timeout=15)
        if r.status_code == 200:
            doc_raw = r.content.decode("utf-8-sig", errors="ignore")
    except Exception:
        pass

    doc_map = parse_links(doc_raw)
    local_map = parse_links(LOCAL_AFF.read_text(encoding="utf-8-sig", errors="ignore")) if LOCAL_AFF.exists() else {}
    repo_map = parse_links(REPO_AFF.read_text(encoding="utf-8-sig", errors="ignore")) if REPO_AFF.exists() else {}

    all_keys = sorted(set(doc_map) | set(local_map) | set(repo_map))
    if not all_keys:
        return last_hash

    merged = {}
    for k in all_keys:
        chosen = ""
        # Uu tien link hop le tu Google Docs -> Local -> Repo
        for src in (doc_map, local_map, repo_map):
            v = str(src.get(k) or "").strip()
            if v.startswith("http"):
                chosen = v
                break
        merged[k] = chosen

    lines = [f"{k}. {merged.get(k)}" if merged.get(k) else f"{k}. (Không có sản phẩm đính kèm)" for k in range(1, max(merged) + 1)]
    rendered = "\n".join(lines) + "\n"
    cur_hash = hashlib.md5(rendered.encode("utf-8")).hexdigest()

    if cur_hash == last_hash:
        return last_hash

    # Ghi dong bo ra ca Local va Repo
    if LOCAL_AFF.parent.exists():
        LOCAL_AFF.write_text(rendered, encoding="utf-8")
    REPO_AFF.parent.mkdir(parents=True, exist_ok=True)
    REPO_AFF.write_text(rendered, encoding="utf-8")

    # Day nguoc len Google Docs neu da co link /exec
    push_to_gdocs(rendered)

    # Tu dong git commit & push len GitHub
    subprocess.run(["git", "add", "presets/shopee_aff_links_live.txt"], check=False)
    diff_chk = subprocess.run(["git", "diff", "--cached", "--quiet"])
    if diff_chk.returncode != 0:
        subprocess.run(["git", "commit", "-m", "Auto-sync AFF links [skip ci]"], check=False)
        subprocess.run(["git", "pull", "--rebase", "--autostash", "origin", "main"], check=False)
        subprocess.run(["git", "push", "origin", "main"], check=False)
        valid_cnt = sum(1 for v in merged.values() if v.startswith("http"))
        print(f"[{time.strftime('%H:%M:%S')}] Da tu dong bo & push {valid_cnt}/{len(merged)} link AFF!")
    return cur_hash

if __name__ == "__main__":
    print("Dang chay chu trinh tu dong dong bo Link AFF moi 30 giay... (Ctrl+C de dung)")
    h = ""
    while True:
        try:
            h = sync_once(h)
        except Exception as e:
            print(f"[LOI] {e}")
        time.sleep(30)
