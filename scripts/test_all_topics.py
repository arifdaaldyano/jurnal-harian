"""
Tes pencarian paper untuk semua topik tanpa memanggil API Anthropic.
Jalankan dari root folder: python scripts/test_all_topics.py
"""
import time
import subprocess
import sys
import os

PYTHON = sys.executable
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOPICS = ["renewable", "oil_gas_lng", "thermal_power", "ml_energy", "techno_economics", "offshore"]

SHOW_TAGS = [
    "[INFO]", "[OK]", "[ERROR]", "[WARN]", "[SKIP", "[FASE", "[TIDAK",
    "KANDIDAT", "DRY-RUN", "Judul", "Full-Text", "Panjang", "HASIL",
    "Topik", "Query", "Required", "ELAPSED"
]

results_summary = []

for topic in TOPICS:
    print()
    print("=" * 72)
    print(f"TOPIK: {topic}")
    print("=" * 72)
    t0 = time.time()
    proc = subprocess.run(
        [PYTHON, "scripts/fetch_paper.py", "--dry-run", "--topic", topic],
        capture_output=True,
        text=True,
        timeout=300,
        cwd=ROOT,
    )
    elapsed = time.time() - t0
    out = proc.stdout + proc.stderr

    for line in out.split("\n"):
        stripped = line.strip()
        if any(tag in stripped for tag in SHOW_TAGS):
            print(stripped)

    # Determine outcome
    found = "[DRY-RUN]" in out and "seen.json" in out
    no_paper = "[TIDAK ADA PAPER]" in out or "[ERROR] Tidak ada paper" in out
    if found:
        status = "FOUND"
        # Extract title
        title_line = next((l for l in out.split("\n") if l.strip().startswith("Judul")), "")
        title = title_line.split(":", 1)[-1].strip() if title_line else "?"
    elif no_paper:
        status = "NOT_FOUND"
        title = "-"
    else:
        status = "ERROR"
        title = "-"

    # Count tried/skipped
    tried = sum(1 for l in out.split("\n") if "[KANDIDAT" in l)
    skip_kw = sum(1 for l in out.split("\n") if "[SKIP-KW" in l or "[SKIP] Tidak ada required" in l)
    skip_ft = sum(1 for l in out.split("\n") if "[SKIP-FT]" in l or "Seluruh tautan kandidat" in l)

    results_summary.append((topic, status, title[:70], tried, skip_kw, skip_ft, elapsed))
    print(f"[ELAPSED] {elapsed:.1f}s | exit={proc.returncode} | status={status}")

# Final summary table
print()
print("=" * 72)
print("RINGKASAN HASIL TES SEMUA TOPIK")
print("=" * 72)
print(f"{'Topik':<20} {'Status':<12} {'Dicoba':>7} {'Skip-KW':>8} {'Skip-FT':>8} {'Waktu':>8}  Judul")
print("-" * 72)
for topic, status, title, tried, skip_kw, skip_ft, elapsed in results_summary:
    print(f"{topic:<20} {status:<12} {tried:>7} {skip_kw:>8} {skip_ft:>8} {elapsed:>7.1f}s  {title}")
print("=" * 72)
