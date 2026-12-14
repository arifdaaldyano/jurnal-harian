#!/usr/bin/env python3
"""
fetch_paper.py
==============
Bagian dari proyek Jurnal Harian.
Mengambil 1 artikel ilmiah open-access bertopik energi dari OpenAlex API:
- Filter: Open Access, artikel jurnal (type:article), bukan retraksi, punya abstrak.
- Topik harian berganti otomatis berdasarkan hari kerja (Senin - Minggu).
- Menghindari duplikasi dengan mengecek data/seen.json.
- Memverifikasi tautan asli dengan HTTP HEAD sebelum dipublikasikan.

Penggunaan:
    python scripts/fetch_paper.py --dry-run
    python scripts/fetch_paper.py --topic ml_energy
    python scripts/fetch_paper.py --output data/paper.json
"""

import os
import sys
import io
import re
import json
import random
import datetime
import argparse
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

import requests
import yaml
from dotenv import load_dotenv

# Muat variabel lingkungan dari .env jika ada
load_dotenv()

# Lokasi berkas relatif terhadap root repositori
REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = REPO_ROOT / "config.yaml"
SEEN_PATH = REPO_ROOT / "data" / "seen.json"

WEEKDAY_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def get_wib_now(now_utc: Optional[datetime.datetime] = None) -> datetime.datetime:
    """
    Mengembalikan waktu saat ini dalam zona waktu Asia/Jakarta (WIB, UTC+7).
    Jika now_utc diberikan (untuk pengujian atau konsistensi), konversikan ke Asia/Jakarta.
    """
    try:
        from zoneinfo import ZoneInfo
        wib_tz = ZoneInfo("Asia/Jakarta")
    except Exception:
        # Fallback aman jika tzdata tidak tersedia (WIB selalu UTC+7 tanpa DST)
        wib_tz = datetime.timezone(datetime.timedelta(hours=7), name="WIB")

    if now_utc is None:
        return datetime.datetime.now(wib_tz)
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=datetime.timezone.utc)
    return now_utc.astimezone(wib_tz)


def get_wib_today_str(now_utc: Optional[datetime.datetime] = None) -> str:
    """Mengembalikan tanggal hari ini di Asia/Jakarta (WIB) format YYYY-MM-DD."""
    return get_wib_now(now_utc).date().isoformat()


def load_config() -> Dict[str, Any]:
    """Membaca berkas config.yaml."""
    if not CONFIG_PATH.exists():
        raise FileNotFoundError(f"Konfigurasi tidak ditemukan: {CONFIG_PATH}")
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_seen_ids() -> List[str]:
    """Membaca daftar ID/DOI paper yang sudah pernah diproses."""
    if not SEEN_PATH.exists():
        return []
    try:
        with open(SEEN_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception as e:
        print(f"[WARN] Gagal membaca seen.json ({e}), menggunakan daftar kosong.")
        return []


def save_seen_id(paper_id: str) -> None:
    """Menambahkan ID paper baru ke data/seen.json."""
    seen = load_seen_ids()
    if paper_id not in seen:
        seen.append(paper_id)
        SEEN_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(SEEN_PATH, "w", encoding="utf-8") as f:
            json.dump(seen, f, indent=2, ensure_ascii=False)
        print(f"[INFO] ID {paper_id} dicatat ke {SEEN_PATH}")


def _resolve_sunday_topic(config: Dict[str, Any]) -> Dict[str, Any]:
    """
    Untuk hari Minggu: pilih secara acak satu dari 5 bidang energi utama
    (renewable, oil_gas_lng, thermal_power, ml_energy, techno_economics).
    Topik Sunday di config.yaml menyimpan daftar 'areas'; jika tidak ada,
    gunakan five_areas dari root config.
    """
    topics = config.get("topics", {})
    sun_cfg = topics.get("sun", {})
    areas = sun_cfg.get("areas") or config.get("five_areas", [
        "renewable", "oil_gas_lng", "thermal_power", "ml_energy", "techno_economics"
    ])
    chosen_id = random.choice(areas)
    print(f"[INFO] Hari Minggu — memilih topik acak dari 5 bidang: '{chosen_id}'")
    # Cari topik yang sesuai berdasarkan id-nya
    for k, v in topics.items():
        if v.get("id") == chosen_id:
            t = v.copy()
            t["key"] = k
            t["display_id"] = f"Bebas ({v.get('display_id', chosen_id)})"
            return t
    # Fallback jika id tidak cocok (seharusnya tidak terjadi)
    return {"id": chosen_id, "name": chosen_id, "display_id": f"Bebas ({chosen_id})", "keywords": [chosen_id + " energy"], "key": "sun"}


def get_weekday_topic(
    config: Dict[str, Any],
    override_topic: Optional[str] = None,
    now_utc: Optional[datetime.datetime] = None
) -> Dict[str, Any]:
    """
    Menentukan topik hari ini berdasarkan hari dalam seminggu (Asia/Jakarta, UTC+7)
    atau override manual. 0 = Senin (mon), 6 = Minggu (sun).
    Hari Minggu selalu dipetakan ke salah satu dari 5 bidang utama yang dipilih acak.
    """
    topics = config.get("topics", {})
    if override_topic:
        # Cari berdasarkan key langsung (misal 'mon') atau id (misal 'ml_energy')
        if override_topic in topics:
            t = topics[override_topic].copy()
            t["key"] = override_topic
            # Jika override ke 'sun', tetap jalankan logika random
            if override_topic == "sun":
                return _resolve_sunday_topic(config)
            return t
        for k, v in topics.items():
            if v.get("id") == override_topic:
                t = v.copy()
                t["key"] = k
                return t
        print(f"[WARN] Topik '{override_topic}' tidak ditemukan di config.yaml, memakai hari ini.")

    wib_now = get_wib_now(now_utc)
    today_idx = wib_now.weekday()
    day_key = WEEKDAY_KEYS[today_idx]
    print(f"[INFO] Waktu WIB (Asia/Jakarta): {wib_now.strftime('%Y-%m-%d %H:%M:%S %Z')} -> hari '{day_key}'")

    # Hari Minggu (weekday 6): pilih acak salah satu dari 5 bidang utama
    if day_key == "sun":
        return _resolve_sunday_topic(config)

    topic_data = topics.get(day_key, {
        "id": "energy",
        "name": "General Energy",
        "display_id": "Energi Umum",
        "keywords": ["energy transition", "renewable energy"]
    }).copy()
    topic_data["key"] = day_key
    return topic_data


def reconstruct_abstract(inverted_index: Optional[Dict[str, List[int]]]) -> str:
    """
    Merekonstruksi teks abstrak utuh dari inverted index OpenAlex:
    OpenAlex menyimpan abstrak sebagai pasangan kata: [daftar posisi index integer].
    """
    if not inverted_index:
        return ""
    pos_map: Dict[int, str] = {}
    for word, positions in inverted_index.items():
        for pos in positions:
            pos_map[pos] = word
    sorted_pos = sorted(pos_map.keys())
    return " ".join(pos_map[p] for p in sorted_pos).strip()


def extract_readable_html_text(html_content: str) -> str:
    """
    Mengekstrak teks artikel yang terbaca dari halaman HTML dengan membersihkan
    tag script, style, navigasi, dan elemen non-konten.
    """
    import html
    # Hapus tag script, style, nav, header, footer, aside, noscript
    cleaned = re.sub(r'<(script|style|nav|header|footer|aside|noscript)[^>]*>.*?</\1>', '', html_content, flags=re.DOTALL | re.IGNORECASE)
    # Hapus seluruh tag HTML
    cleaned = re.sub(r'<[^>]+>', ' ', cleaned)
    # Unescape entitas HTML seperti &amp;, &lt;, dll.
    unescaped = html.unescape(cleaned)
    # Normalkan whitespace berlebih
    normalized = re.sub(r'\s+', ' ', unescaped).strip()
    return normalized


def test_and_download_fulltext(url: str, polite_email: str) -> Optional[Tuple[str, str, str, str]]:
    """
    Menguji apakah sebuah URL menyediakan teks lengkap yang valid:
    - PDF asli: Content-Type application/pdf atau stream dimulai dengan b'%PDF'
    - HTML artikel: Halaman HTML dengan minimal 8.000 karakter teks terbaca
    Mengembalikan tuple (working_url, content_type, cached_file_path, extracted_text) jika berhasil,
    atau None jika gagal.
    """
    if not url or not url.startswith("http"):
        return None

    headers = {
        "User-Agent": f"JurnalHarian/1.0 (mailto:{polite_email})",
        "Accept": "application/pdf, text/html, application/xhtml+xml, */*"
    }

    try:
        print(f"  [CHECK URL] Menguji akses teks lengkap: {url}")
        res = requests.get(url, headers=headers, timeout=20, stream=True, allow_redirects=True)
        if res.status_code != 200:
            print(f"  [FAIL] HTTP status {res.status_code}")
            return None

        content_type = res.headers.get("Content-Type", "").lower()
        
        # Baca chunk awal untuk memeriksa header b'%PDF'
        initial_chunk = b""
        for chunk in res.iter_content(chunk_size=4096):
            if chunk:
                initial_chunk += chunk
                if len(initial_chunk) >= 4096:
                    break

        is_pdf = ("application/pdf" in content_type) or initial_chunk.startswith(b"%PDF")

        cache_dir = REPO_ROOT / "data"
        cache_dir.mkdir(parents=True, exist_ok=True)

        if is_pdf:
            print(f"  [DETECTED] Format PDF terdeteksi. Mengunduh konten...")
            pdf_bytes = io.BytesIO()
            pdf_bytes.write(initial_chunk)
            for chunk in res.iter_content(chunk_size=16384):
                if chunk:
                    pdf_bytes.write(chunk)
                    if pdf_bytes.tell() > 25 * 1024 * 1024: # Batasi 25 MB
                        break
            
            pdf_data = pdf_bytes.getvalue()
            if not pdf_data.startswith(b"%PDF"):
                print("  [FAIL] Berkas yang diunduh bukan stream PDF valid.")
                return None

            # Simpan cache PDF lokal
            cached_pdf_path = cache_dir / "cached_paper.pdf"
            with open(cached_pdf_path, "wb") as pf:
                pf.write(pdf_data)

            # Ekstraksi teks dengan pypdf untuk memastikan teks dapat dibaca
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(pdf_data))
            extracted_pages = []
            total_chars = 0
            for page in reader.pages:
                txt = page.extract_text() or ""
                if txt.strip():
                    extracted_pages.append(txt)
                    total_chars += len(txt)
                if total_chars >= 60000:
                    break

            extracted_text = "\n\n".join(extracted_pages).strip()
            print(f"  [OK PDF] PDF valid terverifikasi! Panjang teks diekstrak: {len(extracted_text)} karakter ({len(reader.pages)} halaman).")
            return url, "pdf", str(cached_pdf_path), extracted_text

        else:
            # Uji kemungkinan halaman HTML artikel
            print(f"  [DETECTED] Konten HTML/Text. Membaca naskah web...")
            html_bytes = initial_chunk
            for chunk in res.iter_content(chunk_size=16384):
                if chunk:
                    html_bytes += chunk
                    if len(html_bytes) > 8 * 1024 * 1024: # Batasi 8 MB
                        break

            # Dekode teks HTML
            encoding = res.encoding or "utf-8"
            try:
                html_text = html_bytes.decode(encoding, errors="replace")
            except Exception:
                html_text = html_bytes.decode("utf-8", errors="replace")

            readable_text = extract_readable_html_text(html_text)
            char_len = len(readable_text)
            print(f"  [HTML CHECK] Panjang teks terbaca: {char_len} karakter (syarat minimal: 8.000).")

            if char_len >= 8000:
                cached_txt_path = cache_dir / "cached_paper.txt"
                with open(cached_txt_path, "w", encoding="utf-8") as tf:
                    tf.write(readable_text[:60000])
                print(f"  [OK HTML] Teks artikel web memenuhi syarat (>= 8.000 karakter).")
                return url, "html", str(cached_txt_path), readable_text[:60000]
            else:
                print("  [FAIL HTML] Teks terbaca kurang dari 8.000 karakter.")
                return None

    except Exception as e:
        print(f"  [ERROR CHECK] Gagal menguji URL {url}: {e}")
        return None


def check_url_head(url: Optional[str], timeout: int = 6) -> bool:
    """
    Memeriksa ketersediaan URL menggunakan HTTP HEAD request singkat.
    """
    if not url or not url.startswith("http"):
        return False
    try:
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) JurnalHarian/1.0"}
        res = requests.head(url, headers=headers, timeout=timeout, allow_redirects=True)
        if res.status_code < 400:
            return True
        if res.status_code in (403, 405, 501):
            res_get = requests.get(url, headers=headers, timeout=timeout, stream=True, allow_redirects=True)
            return res_get.status_code < 400
        return False
    except Exception:
        return False


def determine_best_url(doi_clean: str, landing_page: Optional[str], pdf_url: Optional[str]) -> str:
    """
    Menentukan tautan paper terbaik dengan urutan prioritas:
    1. https://doi.org/<doi>
    2. landing_page_url
    3. pdf_url
    Setiap pilihan diverifikasi dengan HTTP HEAD sebelum disetujui.
    """
    candidates = []
    if doi_clean:
        candidates.append(f"https://doi.org/{doi_clean}")
    if landing_page:
        candidates.append(landing_page)
    if pdf_url:
        candidates.append(pdf_url)

    for cand in candidates:
        print(f"[INFO] Memeriksa tautan kandidat: {cand}")
        if check_url_head(cand):
            print(f"[OK] Tautan aktif: {cand}")
            return cand
        else:
            print(f"[WARN] Tautan tidak merespons: {cand}, mencoba alternatif berikutnya...")

    # Jika semua pemeriksaan ketat gagal (misal firewall/pemblokiran bot), tetap berikan DOI atau kandidat pertama
    fallback = candidates[0] if candidates else (landing_page or pdf_url or "#")
    print(f"[INFO] Menggunakan tautan fallback: {fallback}")
    return fallback


def format_apa7_citation(authors_raw: List[Dict[str, Any]], year: int, title: str, venue: str, doi: str) -> str:
    """
    Membuat sitasi APA 7th Edition secara deterministik dalam kode:
    Format: Penulis. (Tahun). Judul artikel. Nama Jurnal. https://doi.org/...
    """
    author_names = []
    for a in authors_raw:
        disp = a.get("author", {}).get("display_name", "")
        if disp:
            # Ubah "Nama Depan Nama Belakang" menjadi "Nama Belakang, Inisial." jika memungkinkan
            parts = disp.strip().split()
            if len(parts) > 1:
                last = parts[-1]
                initials = " ".join([f"{p[0]}." for p in parts[:-1]])
                author_names.append(f"{last}, {initials}")
            else:
                author_names.append(disp)

    if not author_names:
        authors_str = "Anonim"
    elif len(author_names) == 1:
        authors_str = author_names[0]
    elif len(author_names) == 2:
        authors_str = f"{author_names[0]} & {author_names[1]}"
    elif len(author_names) <= 20:
        authors_str = ", ".join(author_names[:-1]) + f", & {author_names[-1]}"
    else:
        # > 20 penulis menurut APA 7: cantumkan 19 pertama ... penulis terakhir
        authors_str = ", ".join(author_names[:19]) + f", ... {author_names[-1]}"

    # Pastikan judul berakhiran titik
    clean_title = title.strip().rstrip(".") + "."
    venue_part = f" *{venue.strip()}*." if venue else ""
    doi_part = f" https://doi.org/{doi.strip()}" if doi else ""

    return f"{authors_str} ({year}). {clean_title}{venue_part}{doi_part}".strip()


def fetch_related_works(related_urls: List[str], polite_email: str) -> List[Dict[str, str]]:
    """
    Mengambil judul dan tautan 2 artikel terkait untuk rekomendasi 'next reads'.
    """
    if not related_urls:
        return []
    # Ambil OpenAlex ID singkat (misal 'W123456789')
    ids = [u.split("/")[-1] for u in related_urls[:4] if "/" in u]
    if not ids:
        return []

    url = f"https://api.openalex.org/works?filter=openalex_id:{'|'.join(ids)}&select=id,title,doi,publication_year,primary_location"
    headers = {"User-Agent": f"JurnalHarian/1.0 (mailto:{polite_email})"}
    try:
        res = requests.get(url, headers=headers, timeout=10)
        if res.status_code == 200:
            items = res.json().get("results", [])
            out = []
            for item in items[:2]:
                title = item.get("title") or "Artikel Terkait"
                doi = (item.get("doi") or "").replace("https://doi.org/", "")
                pl = item.get("primary_location") or {}
                link = item.get("doi") or pl.get("landing_page_url") or f"https://openalex.org/{item.get('id')}"
                year = item.get("publication_year") or ""
                out.append({
                    "title": title,
                    "year": str(year),
                    "doi": doi,
                    "url": link
                })
            return out
    except Exception as e:
        print(f"[WARN] Gagal mengambil artikel terkait: {e}")
    return []


def _try_candidates(
    results: List[Dict[str, Any]],
    seen_ids: List[str],
    active_kws: List[str],
    kw_mode: str,
    polite_email: str,
    max_candidates: int = 15
) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]], int, int]:
    """
    Iterasi daftar hasil OpenAlex dan coba ambil full-text.
    Kembalikan (selected_work, working_ft_info, candidates_tried, candidates_skipped_kw).
    """
    selected_work = None
    working_ft_info = None
    candidate_count = 0
    kw_skipped = 0

    for work in results:
        work_id = work.get("id", "")
        raw_doi = work.get("doi") or ""
        clean_doi = raw_doi.replace("https://doi.org/", "").strip()
        title = (work.get("title") or work.get("display_name") or "Tanpa Judul").strip()

        # Sudah pernah dilihat?
        if work_id in seen_ids or (clean_doi and clean_doi in seen_ids):
            continue

        # Harus ada abstrak
        abstract = reconstruct_abstract(work.get("abstract_inverted_index"))
        if not abstract or len(abstract.strip()) < 100:
            continue

        # Filter kata kunci (ketat atau longgar)
        if active_kws:
            combined_text = (title + " " + abstract).lower()
            if not any(kw in combined_text for kw in active_kws):
                kw_skipped += 1
                print(f"  [SKIP-KW/{kw_mode}] '{title[:60]}...'")
                continue

        candidate_count += 1
        if candidate_count > max_candidates:
            print(f"[INFO] Batas maksimal {max_candidates} kandidat full-text tercapai.")
            break

        print(f"\n[KANDIDAT {candidate_count}/{max_candidates}] ({kw_mode}) '{title[:65]}...'")

        # Kumpulkan URL kandidat
        cand_urls = []
        best_oa_loc = work.get("best_oa_location") or {}
        primary_loc = work.get("primary_location") or {}

        if best_oa_loc.get("pdf_url") and best_oa_loc["pdf_url"] not in cand_urls:
            cand_urls.append(best_oa_loc["pdf_url"])
        for loc in work.get("locations", []):
            p_url = loc.get("pdf_url")
            if p_url and p_url not in cand_urls:
                cand_urls.append(p_url)
        oa_dict = work.get("open_access", {})
        if oa_dict.get("oa_url") and oa_dict["oa_url"] not in cand_urls:
            cand_urls.append(oa_dict["oa_url"])
        if raw_doi:
            doi_link = f"https://doi.org/{clean_doi}" if not raw_doi.startswith("http") else raw_doi
            if doi_link not in cand_urls:
                cand_urls.append(doi_link)
        if primary_loc.get("landing_page_url") and primary_loc["landing_page_url"] not in cand_urls:
            cand_urls.append(primary_loc["landing_page_url"])
        for loc in work.get("locations", []):
            l_url = loc.get("landing_page_url")
            if l_url and l_url not in cand_urls:
                cand_urls.append(l_url)

        print(f"  Ditemukan {len(cand_urls)} tautan kandidat.")

        for u in cand_urls:
            ft_res = test_and_download_fulltext(u, polite_email)
            if ft_res:
                working_url, ft_type, cached_path, ext_txt = ft_res
                print(f"[OK] Full-text berhasil: {working_url}")
                print(f"[INFO] Tipe: {ft_type.upper()} | Karakter: {len(ext_txt)}")
                working_ft_info = {
                    "full_text_url": working_url,
                    "full_text_type": ft_type,
                    "full_text_file": cached_path,
                    "full_text_char_len": len(ext_txt)
                }
                selected_work = work
                break

        if selected_work:
            break
        else:
            print(f"  [SKIP-FT] Semua URL gagal untuk paper ini.")

    return selected_work, working_ft_info, candidate_count, kw_skipped


def fetch_energy_paper(topic_data: Dict[str, Any], config: Dict[str, Any], seen_ids: List[str]) -> Optional[Dict[str, Any]]:
    """
    Mencari dan memilih 1 paper energi open-access dari OpenAlex API yang belum pernah dilihat.

    Strategi dua fase:
    - Fase 1 (KETAT): gunakan required_keywords dari config. Coba hingga 10 kandidat.
    - Fase 2 (LONGGAR): jika Fase 1 gagal, gunakan kata kunci energi umum. Coba 10 kandidat lagi.
    - Jika kedua fase gagal: kembalikan None dengan pesan jelas. Tidak ada email/publikasi hari ini.
    """
    polite_email = os.environ.get("OPENALEX_EMAIL") or config.get("mailto", "student@example.com")
    min_year = config.get("min_year", 2022)

    headers = {"User-Agent": f"JurnalHarian/1.0 (mailto:{polite_email})"}

    keywords = topic_data.get("keywords", ["energy"])
    required_kws = [kw.lower() for kw in topic_data.get("required_keywords", [])]
    # Kata kunci longgar — minimal satu istilah energi umum
    FALLBACK_KWS = ["energy", "power", "fuel", "heat", "electricity", "thermal", "renewable",
                    "battery", "solar", "wind", "gas", "oil", "petroleum", "hydrogen"]

    chosen_keyword = random.choice(keywords)
    search_query = chosen_keyword
    print(f"[INFO] Topik  : {topic_data.get('name')}")
    print(f"[INFO] Query  : '{search_query}'")
    if required_kws:
        print(f"[INFO] Required KW (ketat): {required_kws}")

    filters = (
        "open_access.is_oa:true,"
        "is_retracted:false,"
        "type:article,"
        "has_abstract:true,"
        f"from_publication_date:{min_year}-01-01"
    )
    params = {
        "filter": filters,
        "search": search_query,
        "per-page": 25,
        "sort": "relevance_score:desc"
    }

    try:
        response = requests.get("https://api.openalex.org/works", headers=headers, params=params, timeout=15)
        if response.status_code != 200:
            print(f"[ERROR] OpenAlex merespons status {response.status_code}: {response.text[:200]}")
            return None
        results = response.json().get("results", [])
    except Exception as e:
        print(f"[ERROR] Gagal menghubungi OpenAlex API: {e}")
        return None

    print(f"[INFO] OpenAlex mengembalikan {len(results)} hasil.")

    # ── FASE 1: Filter ketat (required_keywords) ─────────────────────────────
    print("\n[FASE 1] Mencari dengan required_keywords KETAT (maks 10 kandidat)...")
    sel, ft_info, tried1, skipped1 = _try_candidates(
        results, seen_ids, required_kws, "KETAT", polite_email, max_candidates=10
    )

    if sel:
        print(f"[OK] Paper ditemukan pada Fase 1 (dicoba: {tried1}, dilewati KW: {skipped1}).")
        selected_work = sel
        working_ft_info = ft_info
    else:
        # ── FASE 2: Fallback longgar (kata kunci energi umum) ─────────────────
        print(f"\n[FASE 2] Fase 1 gagal ({tried1} dicoba, {skipped1} dilewati KW).")
        print(f"[INFO] Beralih ke required_keywords LONGGAR: {FALLBACK_KWS}")
        sel2, ft_info2, tried2, skipped2 = _try_candidates(
            results, seen_ids, FALLBACK_KWS, "LONGGAR", polite_email, max_candidates=10
        )
        if sel2:
            print(f"[OK] Paper ditemukan pada Fase 2 (dicoba: {tried2}, dilewati KW: {skipped2}).")
            selected_work = sel2
            working_ft_info = ft_info2
        else:
            print("\n" + "=" * 60)
            print("[TIDAK ADA PAPER] Kedua fase gagal menemukan paper yang memenuhi syarat.")
            print(f"  Topik   : {topic_data.get('name')}")
            print(f"  Query   : '{search_query}'")
            print(f"  Fase 1  : {tried1} kandidat dicoba, {skipped1} dilewati (required_keywords ketat)")
            print(f"  Fase 2  : {tried2} kandidat dicoba, {skipped2} dilewati (kata kunci energi longgar)")
            print("  Tindakan: Tidak ada email/publikasi hari ini. Jalankan ulang besok.")
            print("=" * 60)
            return None

    # Ekstraksi field yang dibutuhkan
    work_id = selected_work.get("id", "")
    raw_doi = selected_work.get("doi") or ""
    clean_doi = raw_doi.replace("https://doi.org/", "").strip()
    title = (selected_work.get("title") or selected_work.get("display_name") or "Tanpa Judul").strip()
    year = selected_work.get("publication_year") or min_year

    # Penulis
    authorships = selected_work.get("authorships", [])
    author_list = [a.get("author", {}).get("display_name", "") for a in authorships if a.get("author", {}).get("display_name")]
    if len(author_list) == 1:
        author_short = author_list[0]
    elif len(author_list) == 2:
        author_short = f"{author_list[0]} & {author_list[1]}"
    elif len(author_list) > 2:
        author_short = f"{author_list[0]} dkk."
    else:
        author_short = "Penulis Tidak Diketahui"

    # Venue / Jurnal
    primary_loc = selected_work.get("primary_location") or {}
    best_oa_loc = selected_work.get("best_oa_location") or {}
    source_obj = primary_loc.get("source") or {}
    venue = source_obj.get("display_name") or primary_loc.get("raw_source_name") or "Jurnal Ilmiah"

    # URL dan Lisensi
    landing_page_url = primary_loc.get("landing_page_url") or best_oa_loc.get("landing_page_url")
    pdf_url = best_oa_loc.get("pdf_url") or primary_loc.get("pdf_url")
    license_str = best_oa_loc.get("license") or primary_loc.get("license") or "Open Access"

    # Verifikasi URL terbaik dengan HEAD request
    best_url = determine_best_url(clean_doi, landing_page_url, pdf_url)

    # Abstrak
    abstract = reconstruct_abstract(selected_work.get("abstract_inverted_index"))

    # Sitasi APA 7
    apa7 = format_apa7_citation(authorships, year, title, venue, clean_doi)

    # Next reads (artikel terkait)
    related_works = fetch_related_works(selected_work.get("related_works", []), polite_email)

    paper_metadata = {
        "id": work_id,
        "doi": clean_doi,
        "title": title,
        "authors": author_short,
        "authors_full": author_list,
        "year": year,
        "venue": venue,
        "landing_page_url": landing_page_url,
        "pdf_url": pdf_url,
        "license": license_str.upper() if license_str else "OPEN ACCESS",
        "best_url": best_url,
        "abstract": abstract,
        "topic_id": topic_data.get("id"),
        "topic_name": topic_data.get("name"),
        "topic_display": topic_data.get("display_id"),
        "citation_apa7": apa7,
        "related_works": related_works,
        "full_text_url": working_ft_info.get("full_text_url") if working_ft_info else None,
        "full_text_type": working_ft_info.get("full_text_type") if working_ft_info else None,
        "full_text_file": working_ft_info.get("full_text_file") if working_ft_info else None,
        "full_text_char_len": working_ft_info.get("full_text_char_len") if working_ft_info else 0,
        "fetched_at": get_wib_now().isoformat()
    }

    return paper_metadata


def main():
    parser = argparse.ArgumentParser(description="Fetch open-access energy paper from OpenAlex.")
    parser.add_argument("--dry-run", action="store_true", help="Jalankan fetch tanpa mencatat ID ke data/seen.json")
    parser.add_argument("--topic", type=str, help="Override topik harian (misal: renewable, oil_gas_lng, ml_energy, dsb)")
    parser.add_argument("--output", type=str, default="data/latest_paper.json", help="Path untuk menyimpan metadata JSON")
    parser.add_argument("--force", action="store_true", help="Paksa ambil ulang meski docs/data hari ini sudah ada (jika diizinkan workflow)")
    args = parser.parse_args()

    today_wib = get_wib_today_str()
    today_doc = REPO_ROOT / "docs" / "data" / f"{today_wib}.json"
    if not args.dry_run and not args.force and today_doc.exists():
        print(f"[SKIP] Publikasi harian {today_doc} sudah ada. Pengambilan paper hari ini ({today_wib} WIB) dilewati.")
        return

    print("[*] Memulai pengambilan paper OpenAlex...")
    config = load_config()
    seen = load_seen_ids()
    print(f"[INFO] Total paper di seen.json: {len(seen)}")

    topic_data = get_weekday_topic(config, args.topic)
    paper = fetch_energy_paper(topic_data, config, seen)

    if not paper:
        print("[ERROR] Gagal mengambil paper hari ini.")
        sys.exit(1)

    print("\n" + "=" * 60)
    print("HASIL FETCH PAPER BERHASIL:")
    print("=" * 60)
    print(f"Judul   : {paper['title']}")
    print(f"Penulis : {paper['authors']} ({paper['year']})")
    print(f"Jurnal  : {paper['venue']}")
    print(f"DOI     : {paper['doi']}")
    print(f"Topik   : {paper['topic_display']}")
    print(f"Lisensi : {paper['license']}")
    print(f"Tautan  : {paper['best_url']}")
    print(f"Sitasi  : {paper['citation_apa7']}")
    print(f"Full-Text URL Aktif : {paper.get('full_text_url')} ({paper.get('full_text_type', 'N/A')})")
    print(f"Panjang Teks Sumber : {paper.get('full_text_char_len', 0)} karakter")
    print(f"Abstrak : {paper['abstract'][:200]}...")
    print(f"Artikel Terkait : {len(paper['related_works'])} rekomendasi")
    print("=" * 60)

    out_path = REPO_ROOT / args.output
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(paper, f, indent=2, ensure_ascii=False)
    print(f"[INFO] Metadata paper disimpan ke: {out_path}")

    if args.dry_run:
        print("[DRY-RUN] Selesai tanpa memperbarui data/seen.json.")
    else:
        save_seen_id(paper["id"])
        if paper["doi"]:
            save_seen_id(paper["doi"])
        print("[OK] Paper berhasil dicatat ke seen.json.")


if __name__ == "__main__":
    main()
