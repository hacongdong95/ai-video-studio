from pathlib import Path

for f, s, e in [
    ("pages/6_Remix_Video_AI.py", 790, 810),
    ("pages/6_Remix_Video_AI.py", 1140, 1210),
    ("pages/7_Auto_Facebook_Reels.py", 1408, 1460),
    ("studio_all_in_one/video_remix_aio.py", 1270, 1305),
]:
    p = Path(f)
    if p.exists():
        lines = p.read_text(encoding="utf-8").splitlines()
        print(f"\n=== {f} ({s}..{min(e, len(lines))}) ===")
        for i in range(s, min(e, len(lines)) + 1):
            print(f"{i:4d}: {lines[i-1]}")
