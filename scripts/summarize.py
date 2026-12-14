#!/usr/bin/env python3
"""
summarize.py
============
Bagian dari proyek Jurnal Harian.
Menganalisis artikel ilmiah menggunakan Claude API (Anthropic):
- Mode:
    --mock    : Mengembalikan contoh ringkasan realistis (tanpa API call).
    --no-ai   : Melewati AI; hanya menampilkan metadata & abstrak dengan notice "Ringkasan AI belum aktif".
    --live    : Memanggil Claude API jika ANTHROPIC_API_KEY tersedia. Jika tidak ada key, otomatis jatuh ke --no-ai.
    --dry-run : Menjalankan alur lokal, menampilkan hasil, menulis preview tanpa menyimpan ke data permanen.
- Mengunduh PDF jika tersedia, ekstraksi teks menggunakan pypdf (hingga ~60.000 karakter).
- Menggunakan maksimal 2 panggilan Claude API per paper:
    Call 1: Ringkasan mendalam, metodologi, temuan kunci, dan rincian data (600-900 kata).
    Call 2: Baca kritis (asumsi, limitasi penulis, bahan berpikir AI), glosarium, dan kuis 4 soal.
- Verifikasi angka: mengecek apakah angka pada temuan kunci ada di teks sumber (tandai 'perlu dicek' jika tidak ada).
- Sitasi APA 7 dibuat secara deterministik dari metadata OpenAlex.

Penggunaan:
    python scripts/summarize.py --mock
    python scripts/summarize.py --no-ai --input data/latest_paper.json
    python scripts/summarize.py --live --input data/latest_paper.json
"""

import os
import re
import sys
import json
import io
import argparse
import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

import requests
from pypdf import PdfReader
from dotenv import load_dotenv

# Muat variabel lingkungan
load_dotenv()

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS_DATA_DIR = REPO_ROOT / "docs" / "data"


def get_wib_now(now_utc: Optional[datetime.datetime] = None) -> datetime.datetime:
    """
    Mengembalikan waktu saat ini dalam zona waktu Asia/Jakarta (WIB, UTC+7).
    """
    try:
        from zoneinfo import ZoneInfo
        wib_tz = ZoneInfo("Asia/Jakarta")
    except Exception:
        wib_tz = datetime.timezone(datetime.timedelta(hours=7), name="WIB")

    if now_utc is None:
        return datetime.datetime.now(wib_tz)
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=datetime.timezone.utc)
    return now_utc.astimezone(wib_tz)


def get_wib_today_str(now_utc: Optional[datetime.datetime] = None) -> str:
    """Mengembalikan tanggal hari ini di Asia/Jakarta (WIB) format YYYY-MM-DD."""
    return get_wib_now(now_utc).date().isoformat()


SAMPLE_MOCK_PAPER = {
    "id": "mock-2026-001",
    "date": get_wib_today_str(),
    "t": "Surrogate Model Berbasis Machine Learning untuk Optimasi Komposisi Refrigeran LNG",
    "t_original": "Machine Learning-Based Surrogate Modeling for LNG Refrigerant Composition Optimization",
    "a": "Penulis Contoh dkk.",
    "authors_full": ["Penulis Contoh", "Peneliti Kedua", "Rekan Riset"],
    "y": 2025,
    "v": "Jurnal Contoh Energi",
    "lic": "CC BY 4.0",
    "lvl": "Menengah",
    "min": 14,
    "topic": "ML untuk energi",
    "topic_id": "ml_energy",
    "doi": "10.0000/contoh.2025.001",
    "url": "https://doi.org/10.0000/contoh.2025.001",
    "landing_page_url": "https://doi.org/10.0000/contoh.2025.001",
    "pdf_url": "https://example.com/mock.pdf",
    "source_mode": "full_text",
    "one": "Studi ini menunjukkan bahwa model pembelajaran mesin yang dilatih dari data operasi dapat menggantikan simulasi proses yang lambat untuk menyaring ribuan kandidat komposisi refrigeran. Kandidat terbaik menurunkan daya kompresor dan tetap berada dalam batas yang pernah dijalani pabrik, lalu dikonfirmasi ulang di simulator termodinamika.",
    "prob": "Daya kompresor refrigeran adalah salah satu pengguna energi terbesar di unit pencairan LNG, dan komposisi campuran refrigeran sangat memengaruhinya. Komposisi biasanya dijalankan mengikuti resep tetap, padahal beban dan kondisi umpan terus berubah. Mencari komposisi yang lebih baik dengan simulasi proses penuh memakan waktu berjam-jam per kandidat, sehingga ruang pencarian hampir mustahil dijelajahi. Penulis juga menekankan risiko: komposisi yang tampak bagus di model tetapi tidak pernah dijalani pabrik dapat melanggar batas keselamatan.",
    "method": "Penulis menyusun alur tiga lapis: model data, saringan keselamatan, dan verifikasi fisika.",
    "steps": [
        "Data operasi dibersihkan dan dipilih pada kondisi tunak, lalu komposisi diubah dengan transformasi log-rasio isometrik agar jumlah fraksi mol tetap satu.",
        "Model gradient boosting dilatih untuk memprediksi daya kompresor dan suhu suction dari komposisi dan kondisi operasi, dengan pembagian data berdasarkan urutan waktu.",
        "Algoritma optimasi mencari komposisi dengan prediksi daya terendah, dan kandidat yang terlalu jauh dari data historis (jarak Mahalanobis) dibuang.",
        "Kandidat yang lolos diverifikasi di simulator termodinamika terhadap batas operasi, seperti suhu minimum suction dan selisih suhu pada penukar panas."
    ],
    "find": [
        "Galat prediksi daya kompresor di bawah 3% pada data uji kronologis, artinya model cukup akurat untuk menyaring kandidat sebelum simulasi penuh.",
        "Waktu pencarian turun dari hitungan jam menjadi hitungan menit, sehingga ribuan kandidat bisa dievaluasi dalam satu hari kerja.",
        "Komposisi terbaik tetap berada di dalam domain operasi historis dan memenuhi semua batas yang dicek di simulator.",
        "Penghematan daya terbesar muncul saat beban pabrik rendah, ketika sirkulasi refrigeran paling tidak efisien."
    ],
    "impl": "Pendekatan ini memungkinkan operator mengeksplorasi perubahan komposisi dengan risiko lebih kecil, karena setiap kandidat harus lolos dua pemeriksaan sebelum dipertimbangkan. Kontribusi utamanya adalah menggabungkan kecepatan model data dengan batas fisika dan batas data historis.",
    "lim": "Data hanya mencakup satu unit dan satu musim operasi, sehingga hasil belum tentu berlaku di unit lain atau pada kondisi umpan yang berbeda. Model berbasis pohon juga tidak dapat memprediksi di luar rentang data latih, jadi domain historis memang menjadi batas keras. Penghematan yang dilaporkan adalah hasil simulasi, belum diuji langsung di pabrik.",
    "why": "Pola kerja yang sama dipakai di proyek optimasi refrigeran: model data dibatasi domain, lalu divalidasi fisika. Baca bagian metode untuk melihat cara penulis membagi data berdasarkan waktu dan menghitung domain operasi, karena itu bisa langsung kamu terapkan dan bandingkan dengan pendekatanmu.",
    "d": {
        "src": "Historian DCS satu unit",
        "n": "Sekitar 100 ribu baris per menit",
        "per": "Dua tahun operasi",
        "inp": "Komposisi, beban, tekanan feed",
        "out": "Daya kompresor, suhu suction",
        "av": "Data: tidak tersedia, kode: tersedia"
    },
    "ass": [
        "Kondisi tunak selama jendela pengukuran",
        "Komposisi lab mewakili sirkulasi sebenarnya"
    ],
    "al": [
        "Satu unit saja",
        "Tanpa data musim berbeda"
    ],
    "th": [
        "Apakah galat 3% cukup aman untuk batas trip kompresor?",
        "Bagaimana performa model di luar domain historis?",
        "Apakah ada baseline sederhana yang hampir sama bagusnya?"
    ],
    "gl": [
        ["Surrogate model", "Model cepat yang meniru simulator atau proses yang lambat."],
        ["Jarak Mahalanobis", "Ukuran seberapa jauh satu titik dari sebaran data historis."],
        ["Specific energy", "Energi per ton LNG yang diproduksi (kWh/t)."]
    ],
    "qz": [
        {
            "q": "Untuk apa jarak Mahalanobis dipakai di studi ini?",
            "o": [
                "Menghitung biaya",
                "Menjaga kandidat dalam domain operasi historis",
                "Mengukur suhu"
            ],
            "c": 1,
            "e": "Kandidat hanya diterima jika masih mirip kondisi yang pernah dijalani pabrik.",
            "quote": "jarak Mahalanobis dibuang"
        }
    ],
    "cite": "Penulis Contoh, dkk. (2025). Surrogate model berbasis machine learning untuk optimasi komposisi refrigeran LNG. Jurnal Contoh Energi.",
    "related_works": [
        {
            "title": "Optimasi Siklus Refrigerasi Campuran dengan Algoritma Genetika",
            "year": "2024",
            "doi": "10.0000/contoh.2024.101",
            "url": "https://doi.org/10.0000/contoh.2024.101"
        },
        {
            "title": "Analisis Termodinamika Penukar Panas Kriogenik pada Kilang LNG",
            "year": "2024",
            "doi": "10.0000/contoh.2024.102",
            "url": "https://doi.org/10.0000/contoh.2024.102"
        }
    ],
    "token_usage": {
        "call1_input": 0,
        "call1_output": 0,
        "call2_input": 0,
        "call2_output": 0,
        "total_tokens": 0
    }
}


def download_and_extract_pdf_text(pdf_url: Optional[str], max_chars: int = 60000) -> Tuple[str, str]:
    """
    Mengunduh berkas PDF dari tautan open-access dan mengekstrak teksnya dengan pypdf.
    Mengembalikan tuple (extracted_text, source_mode): 'full_text' atau 'abstract_only'.
    """
    if not pdf_url or not pdf_url.startswith("http"):
        print("[INFO] Tidak ada URL PDF langsung, menggunakan abstrak saja.")
        return "", "abstract_only"

    print(f"[INFO] Mencoba mengunduh PDF dari: {pdf_url}")
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    try:
        res = requests.get(pdf_url, headers=headers, timeout=20, stream=True)
        if res.status_code != 200:
            print(f"[WARN] HTTP {res.status_code} saat mengunduh PDF. Menggunakan mode abstrak.")
            return "", "abstract_only"

        content = res.content
        if not content.startswith(b"%PDF"):
            print("[WARN] Berkas yang diunduh bukan header PDF valid (%PDF). Menggunakan mode abstrak.")
            return "", "abstract_only"

        # Ekstraksi teks menggunakan pypdf
        reader = PdfReader(io.BytesIO(content))
        num_pages = len(reader.pages)
        print(f"[INFO] PDF berhasil diunduh. Jumlah halaman: {num_pages}")

        full_extracted = []
        total_len = 0

        for idx, page in enumerate(reader.pages):
            try:
                page_text = page.extract_text() or ""
                if page_text.strip():
                    full_extracted.append(page_text)
                    total_len += len(page_text)
                if total_len >= max_chars:
                    print(f"[INFO] Teks telah mencapai batas {max_chars} karakter pada halaman {idx + 1}.")
                    break
            except Exception as pe:
                print(f"[DEBUG] Gagal membaca halaman {idx + 1}: {pe}")

        joined_text = "\n\n".join(full_extracted).strip()
        if len(joined_text) > 500:
            print(f"[OK] Berhasil mengekstrak {len(joined_text)} karakter dari PDF (full_text).")
            return joined_text[:max_chars], "full_text"
        else:
            print("[WARN] Teks yang diekstrak dari PDF terlalu sedikit (<500 karakter). Menggunakan mode abstrak.")
            return "", "abstract_only"

    except Exception as e:
        print(f"[WARN] Gagal mengunduh atau mengekstrak PDF ({e}). Menggunakan mode abstrak.")
        return "", "abstract_only"


def normalize_text_for_numbers(text: str) -> str:
    """
    Menormalisasi superskrip, subskrip, tanda minus, spasi non-breaking, dan simbol perkalian
    agar perbandingan angka antara respons model dan teks sumber akurat dan adil.
    """
    superscripts = {'⁰': '0', '¹': '1', '²': '2', '³': '3', '⁴': '4', '⁵': '5', '⁶': '6', '⁷': '7', '⁸': '8', '⁹': '9', '⁺': '+', '⁻': '-'}
    subscripts = {'₀': '0', '₁': '1', '₂': '2', '₃': '3', '₄': '4', '₅': '5', '₆': '6', '₇': '7', '₈': '8', '₉': '9'}
    for k, v in superscripts.items():
        text = text.replace(k, v)
    for k, v in subscripts.items():
        text = text.replace(k, v)
    
    # Tanda minus dan dash: U+2212, en-dash, em-dash, horiz bar -> standard hyphen '-'
    text = re.sub(r'[−–—―]', '-', text)
    # Spasi non-breaking, thin space, hair space -> spasi standar ' '
    text = re.sub(r'[\u00A0\u2000-\u200B\u202F\u205F\u3000]', ' ', text)
    # Simbol perkalian dan titik tengah
    text = re.sub(r'[×✕*]', 'x', text)
    text = re.sub(r'[·•]', ' ', text)
    return text


def check_numbers_in_text(findings: List[str], source_text: str) -> List[str]:
    """
    Memeriksa setiap angka yang muncul pada temuan utama (key_findings):
    Menormalisasi kedua sisi (model output dan teks sumber).
    Jika suatu angka tidak ditemukan dalam teks sumber baik dalam format titik maupun koma,
    beri tanda (perlu dicek).
    """
    verified = []
    norm_source = normalize_text_for_numbers(source_text).lower()

    for item in findings:
        norm_item = normalize_text_for_numbers(item).lower()
        numbers = re.findall(r"\b\d+(?:[\.,]\d+)?%?\b", norm_item)
        flagged = False
        
        for num in numbers:
            raw_num = num.rstrip("%")
            # Abaikan angka tunggal 1 digit (nomor urut) dan tahun 2020-2029
            if len(raw_num) == 1:
                continue
            if len(raw_num) == 4 and raw_num.startswith("202"):
                continue

            dot_variant = raw_num.replace(",", ".")
            comma_variant = raw_num.replace(".", ",")

            # Cek apakah varian dot, varian koma, atau string aslinya ada di sumber
            if (dot_variant not in norm_source and 
                comma_variant not in norm_source and 
                raw_num not in norm_source and 
                num not in norm_source):
                flagged = True
                break

        if flagged and "perlu dicek" not in item:
            verified.append(f"{item} (perlu dicek)")
        else:
            verified.append(item)

    return verified


def build_no_ai_summary(paper_meta: Dict[str, Any]) -> Dict[str, Any]:
    """
    Mode --no-ai:
    Tidak memanggil AI. Menampilkan metadata OpenAlex dan abstrak asli dengan pemberitahuan jelas.
    """
    print("[INFO] Menyusun ringkasan mode --no-ai (tanpa AI)...")
    abstract_text = paper_meta.get("abstract", "Abstrak tidak tersedia.")
    today_str = get_wib_today_str()

    return {
        "id": paper_meta.get("doi") or paper_meta.get("id", f"paper-{today_str}"),
        "date": today_str,
        "t": paper_meta.get("title", "Tanpa Judul"),
        "t_original": paper_meta.get("title", "Tanpa Judul"),
        "a": paper_meta.get("authors", "Penulis"),
        "authors_full": paper_meta.get("authors_full", []),
        "y": paper_meta.get("year", get_wib_now().year),
        "v": paper_meta.get("venue", "Jurnal Ilmiah"),
        "lic": paper_meta.get("license", "OPEN ACCESS"),
        "lvl": "Menengah",
        "min": max(3, len(abstract_text.split()) // 100),
        "topic": paper_meta.get("topic_display", "Energi"),
        "topic_id": paper_meta.get("topic_id", "energy"),
        "doi": paper_meta.get("doi", ""),
        "url": paper_meta.get("best_url") or paper_meta.get("landing_page_url", "#"),
        "landing_page_url": paper_meta.get("landing_page_url", ""),
        "pdf_url": paper_meta.get("pdf_url", ""),
        "source_mode": "no_ai",
        "ai_notice": "Ringkasan AI belum aktif. Menampilkan metadata resmi dan abstrak asli dari penerbit.",
        "one": f"Paper ini berjudul '{paper_meta.get('title')}' yang dipublikasikan pada {paper_meta.get('venue')} ({paper_meta.get('year')}). Ringkasan AI otomatis belum diaktifkan.",
        "prob": "Teks lengkap latar belakang belum diekstrak oleh AI. Silakan merujuk pada abstrak di bawah atau baca paper asli melalui tautan penerbit.",
        "method": "Metodologi terperinci belum diuraikan AI.",
        "steps": [
            "Pemeriksaan metadata pada repositori OpenAlex.",
            "Verifikasi akses terbuka (Open Access) dan tautan DOI.",
            "Menampilkan teks abstrak resmi dari penerbit."
        ],
        "find": [
            f"Abstrak Resmi: {abstract_text}"
        ],
        "impl": "Kajian ini berkontribusi pada pustaka sektor energi; rincian dampak praktis dapat dibaca pada naskah lengkap.",
        "lim": "Belum dilakukan analisis keterbatasan oleh model AI.",
        "why": f"Paper bertopik {paper_meta.get('topic_display')} ini memperkaya wawasan literatur terkini bagi mahasiswa dan praktisi energi.",
        "d": {
            "src": "Publikasi jurnal " + str(paper_meta.get("venue", "")),
            "n": "Lihat artikel asli",
            "per": str(paper_meta.get("year", "")),
            "inp": "Variabel penelitian terkait topik " + str(paper_meta.get("topic_display", "")),
            "out": "Hasil eksperimen/simulasi dalam abstrak",
            "av": "Data: lihat artikel asli, kode: lihat artikel asli"
        },
        "ass": ["Diasumsikan data pada publikasi resmi telah melewati telaah sejawat (peer-review)."],
        "al": ["Analisis kritis AI belum diaktifkan."],
        "th": [
            "Bagaimana metodologi penelitian ini dibandingkan dengan standar industri terkini?",
            "Apa potensi replikasi studi ini di konteks sistem energi Indonesia?",
            "Bagaimana ketersediaan data terbuka mendukung validitas temuan?"
        ],
        "gl": [
            ["Open Access", "Model penerbitan artikel ilmiah yang dapat diakses publik secara gratis."],
            ["Peer Review", "Proses evaluasi naskah ilmiah oleh para pakar independen di bidang yang sama."],
            ["DOI", "Digital Object Identifier; penanda permanen unik untuk dokumen elektronik ilmiah."]
        ],
        "qz": [
            {
                "q": "Apakah artikel ilmiah ini tersedia secara terbuka (Open Access)?",
                "o": [
                    "Ya, tersedia secara Open Access",
                    "Tidak, berbayar (paywalled)",
                    "Hanya untuk anggota institusi tertentu"
                ],
                "c": 0,
                "e": "Artikel dipilih dari filter Open Access OpenAlex dengan lisensi bebas.",
                "quote": "Open Access"
            }
        ],
        "cite": paper_meta.get("citation_apa7", ""),
        "related_works": paper_meta.get("related_works", []),
        "token_usage": {
            "call1_input": 0,
            "call1_output": 0,
            "call2_input": 0,
            "call2_output": 0,
            "total_tokens": 0
        }
    }


def call_claude_api(client: Any, model: str, system_prompt: str, user_prompt: str, cached_context: Optional[str] = None, max_tokens: int = 8000, call_name: str = "call1") -> Tuple[Dict[str, Any], int, int, Dict[str, Any]]:
    """
    Memanggil Claude API dengan output JSON terstruktur, menangani prompt caching, batas max_tokens, dan menghitung token.
    Menyimpan respons mentah sebelum proses parsing ke data/raw_response_{call_name}.txt.
    """
    try:
        # Susun messages dengan Prompt Caching jika cached_context disediakan
        if cached_context:
            messages_payload = [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": cached_context,
                            "cache_control": {"type": "ephemeral"}
                        },
                        {
                            "type": "text",
                            "text": user_prompt
                        }
                    ]
                }
            ]
        else:
            messages_payload = [
                {"role": "user", "content": user_prompt}
            ]

        response = client.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=system_prompt,
            messages=messages_payload
        )

        stop_reason = getattr(response, "stop_reason", "")
        print(f"[INFO] {call_name} stop_reason: {stop_reason}")

        # Kumpulkan seluruh teks (tangani ThinkingBlock dan TextBlock)
        thinking_text = ""
        content_text = ""
        for block in response.content:
            b_type = getattr(block, "type", "")
            if b_type == "thinking" or hasattr(block, "thinking"):
                thinking_text += getattr(block, "thinking", "") + "\n"
            elif b_type == "text" or hasattr(block, "text"):
                content_text += getattr(block, "text", "") + "\n"

        content_text = content_text.strip()
        raw_combined = f"=== THINKING ===\n{thinking_text}\n=== CONTENT ===\n{content_text}" if thinking_text else content_text

        # SIMPAN SEBELUM PARSING sesuai instruksi
        raw_file = REPO_ROOT / "data" / f"raw_response_{call_name}.txt"
        raw_file.parent.mkdir(parents=True, exist_ok=True)
        with open(raw_file, "w", encoding="utf-8") as rf:
            rf.write(raw_combined)
        print(f"[INFO] Respons mentah disimpan ke: {raw_file}")

        # Jika terpotong batas max_tokens, JANGAN parse; simpan dan laporkan error!
        if stop_reason == "max_tokens":
            err_msg = f"[FATAL] {call_name} terpotong karena mencapai batas max_tokens ({max_tokens}). Berhenti tanpa parse."
            print(err_msg)
            raise RuntimeError(err_msg)

        if not content_text:
            raise ValueError("Tidak ditemukan blok teks (TextBlock) dalam respons model.")

        # Ekstrak JSON jika Claude membungkus dalam ```json ... ```
        clean_json_text = content_text
        if "```json" in clean_json_text:
            clean_json_text = clean_json_text.split("```json")[1].split("```")[0].strip()
        elif "```" in clean_json_text:
            clean_json_text = clean_json_text.split("```")[1].split("```")[0].strip()

        parsed = json.loads(clean_json_text)
        in_tok = getattr(response.usage, "input_tokens", 0)
        out_tok = getattr(response.usage, "output_tokens", 0)
        cache_create_tok = getattr(response.usage, "cache_creation_input_tokens", 0)
        cache_read_tok = getattr(response.usage, "cache_read_input_tokens", 0)
        
        # Cek detail thinking tokens di usage jika tersedia
        thinking_tok = getattr(response.usage, "thinking_tokens", None)
        if thinking_tok is None and hasattr(response.usage, "model_extra") and response.usage.model_extra:
            thinking_tok = response.usage.model_extra.get("thinking_tokens")
        
        # Jika tidak ada field eksplisit, hitung perkiraan dari panjang karakter thinking_text (~4 karakter per token)
        est_thinking = len(thinking_text) // 4 if thinking_text else 0
        thinking_reported = thinking_tok if thinking_tok is not None else est_thinking

        usage_info = {
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "cache_creation_input_tokens": cache_create_tok,
            "cache_read_input_tokens": cache_read_tok,
            "thinking_tokens": thinking_reported,
            "thinking_char_len": len(thinking_text),
            "stop_reason": stop_reason
        }
        print(f"[TOKEN] {call_name}: input={in_tok} (cache_create={cache_create_tok}, cache_read={cache_read_tok}), output={out_tok}, thinking={thinking_reported}, stop_reason={stop_reason}")
        return parsed, in_tok, out_tok, usage_info
    except json.JSONDecodeError as jde:
        print(f"[ERROR] Gagal melakukan parse JSON dari respons Claude: {jde}")
        raise
    except Exception as e:
        print(f"[ERROR] Panggilan Claude API gagal: {e}")
        raise


def run_live_summarization(paper_meta: Dict[str, Any], source_text: str, source_mode: str) -> Dict[str, Any]:
    """
    Menjalankan 2 panggilan Claude API:
    Call 1: Ringkasan mendalam, metodologi, temuan kunci, dan data (~900 kata).
    Call 2: Baca kritis (asumsi, limitasi penulis, pemikiran kritis AI), glosarium, dan kuis 5 soal.
    """
    import anthropic

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("[WARN] ANTHROPIC_API_KEY tidak ditemukan. Otomatis beralih ke --no-ai.")
        return build_no_ai_summary(paper_meta)

    model_name = os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5")
    print(f"[INFO] Menginisialisasi Claude API (Model: {model_name}) dengan timeout 90s dan max_retries 3...")
    client = anthropic.Anthropic(api_key=api_key, timeout=90.0, max_retries=3)

    paper_context = f"""
JUDUL PAPER: {paper_meta.get('title')}
PENULIS: {paper_meta.get('authors')} ({paper_meta.get('year')})
JURNAL/VENUE: {paper_meta.get('venue')}
TOPIK: {paper_meta.get('topic_name')} ({paper_meta.get('topic_display')})

TEKS ARTIKEL ({source_mode.upper()}):
{source_text}
"""

    # SHARED SYSTEM PROMPT identik untuk Call 1 dan Call 2 agar Prompt Caching valid (cache hit)
    SHARED_SYSTEM_PROMPT = """Anda adalah analis riset energi dan edukator sains berpengalaman.
Tugas Anda adalah menganalisis paper ilmiah secara mendalam, bernas, dan komprehensif dalam Bahasa Indonesia (pertahankan istilah teknis berbahasa Inggris seperti 'surrogate model', 'suction pressure', 'loss function', dsb).
Gunakan HANYA informasi yang tercantum dalam teks yang diberikan. Jangan mengarang data. Jika suatu informasi tidak ada di teks, tulis secara tegas "tidak disebutkan".
Kembalikan HANYA format JSON valid tanpa kata pengantar."""

    # Sesuaikan instruksi panjang ringkasan berdasarkan ketersediaan teks
    if source_mode == "abstract_only":
        length_instruction = (
            f"PERHATIAN: Teks sumber yang tersedia terbatas ({len(source_text)} karakter, di bawah 6.000 karakter). "
            "Jangan memanjangkan secara paksa atau mengarang penjelasan hingga 900 kata. "
            "Buat ringkasan yang proporsional, padat, dan ringkas sesuai fakta yang ada, dan tulis 'tidak disebutkan' "
            "untuk setiap informasi yang tidak didukung langsung oleh teks sumber."
        )
    else:
        length_instruction = (
            f"Teks lengkap artikel ilmiah tersedia ({len(source_text)} karakter). "
            "Total panjang seluruh ringkasan harus berkisar antara 750 hingga 900 kata (padat dan mendalam, tidak bertele-tele). "
            "Buat penjelasan yang mendalam, bernas, dan menyeluruh. Tulis 'tidak disebutkan' jika suatu parameter teknis tidak tercantum."
        )

    task_instruction_1 = f"""TUGAS PANGGILAN 1: Buat ringkasan mendalam dan rincian data dalam format JSON.
{length_instruction}

Kembalikan HANYA format JSON valid tanpa kata pengantar dengan struktur skema persis:
{{
  "t_id": "Judul terjemahan Bahasa Indonesia yang lugas dan komunikatif",
  "one_sentence": "Ringkasan inti 2 sampai 3 kalimat padat yang menjelaskan apa yang dilakukan, bagaimana hasilnya, dan apa implikasinya.",
  "background_and_problem": "Satu paragraf utuh yang menjelaskan urgensi industri/keilmuan dan masalah spesifik yang diselesaikan.",
  "method": "Satu paragraf utuh menjelaskan pendekatan metodologis.",
  "method_steps": ["Langkah 1 secara jelas", "Langkah 2 ...", "Langkah 3-6"],
  "key_findings": ["Temuan 1 menyertakan ANGKA SPESIFIK dan arti praktisnya", "Temuan 2...", "Temuan 3 (4-6 butir)"],
  "why_it_matters": "Penjelasan mengapa temuan ini penting bagi industri energi atau kemajuan sains.",
  "limitations": "Satu paragraf tentang keterbatasan teknis dan ruang lingkup studi.",
  "why_relevant_for_energy_student": "Relevansi praktis langsung untuk mahasiswa teknik/ekonomi energi dan aplikasi di lapangan.",
  "data_and_features": {{
    "data_source": "Sumber data eksperimen / sensor / simulator / dataset",
    "sample_size": "Ukuran sampel atau jumlah data",
    "period_or_conditions": "Periode waktu atau kondisi eksperimen",
    "inputs_or_features": "Variabel masukan / fitur yang dipakai",
    "outputs_or_targets": "Variabel luaran / target yang diukur",
    "data_available": "ya / tidak / tidak disebutkan",
    "code_available": "ya / tidak / tidak disebutkan"
  }},
  "reading_level": "Pemula / Menengah / Lanjut",
  "estimated_reading_minutes": 14
}}"""

    # CALL 1: Summary & Data
    print(f"[INFO] Menjalankan Panggilan Claude 1/2: Ringkasan mendalam ({source_mode})...")
    res1, in1, out1, usage1 = call_claude_api(
        client, 
        model_name, 
        SHARED_SYSTEM_PROMPT, 
        task_instruction_1, 
        cached_context=paper_context, 
        max_tokens=8000, 
        call_name="call1"
    )
    print(f"[OK] Panggilan 1 selesai. Token input: {in1} (cache_create: {usage1.get('cache_creation_input_tokens', 0)}, cache_read: {usage1.get('cache_read_input_tokens', 0)}), output: {out1}, thinking: {usage1.get('thinking_tokens', 0)}")

    # CALL 2: Critical reading, Glossary, Quiz (menunggu Call 1 selesai sepenuhnya)
    task_instruction_2 = """TUGAS PANGGILAN 2: Buat analisis kritis, glosarium (5-8 istilah), dan 4 soal kuis pilihan ganda berdasarkan teks artikel ilmiah yang disediakan.

Kembalikan HANYA format JSON valid tanpa kata pengantar dengan struktur skema persis:
{
  "critical_reading": {
    "author_stated_assumptions": ["Asumsi eksplisit 1 yang dinyatakan penulis", "Asumsi 2 ..."],
    "author_stated_limitations": ["Batasan eksplisit 1 yang diakui penulis", "Batasan 2 ..."],
    "ai_thinking_prompts": [
      "Pertanyaan kritis 1 mengenai potensi kelemahan metodologi atau transferabilitas hasil (diberi nada opini objektif)",
      "Pertanyaan kritis 2 ...",
      "Pertanyaan kritis 3 ..."
    ]
  },
  "glossary": [
    ["Istilah 1", "Definisi singkat 1 baris yang mudah dipahami"],
    ["Istilah 2", "Definisi ..."],
    ["Istilah 3", "Definisi ..."],
    ["Istilah 4", "Definisi ..."],
    ["Istilah 5", "Definisi ..."]
  ],
  "quiz": [
    {
      "q": "Pertanyaan soal 1 tentang konsep penting dalam paper?",
      "o": ["Pilihan A", "Pilihan B", "Pilihan C"],
      "c": 0,
      "e": "Penjelasan ringkas mengapa jawaban ini benar.",
      "quote": "Kutipan langsung dari teks di bawah 15 kata sebagai bukti"
    },
    {
      "q": "Pertanyaan soal 2?",
      "o": ["Pilihan A", "Pilihan B", "Pilihan C"],
      "c": 1,
      "e": "Penjelasan...",
      "quote": "Kutipan di bawah 15 kata"
    },
    {
      "q": "Pertanyaan soal 3?",
      "o": ["Pilihan A", "Pilihan B", "Pilihan C"],
      "c": 2,
      "e": "Penjelasan...",
      "quote": "Kutipan di bawah 15 kata"
    },
    {
      "q": "Pertanyaan soal 4?",
      "o": ["Pilihan A", "Pilihan B", "Pilihan C"],
      "c": 0,
      "e": "Penjelasan...",
      "quote": "Kutipan di bawah 15 kata"
    }
  ]
}"""

    print("[INFO] Menjalankan Panggilan Claude 2/2: Baca kritis, glosarium, dan kuis (memanfaatkan Cache Prefix)...")
    res2, in2, out2, usage2 = call_claude_api(
        client, 
        model_name, 
        SHARED_SYSTEM_PROMPT, 
        task_instruction_2, 
        cached_context=paper_context, 
        max_tokens=8000, 
        call_name="call2"
    )
    print(f"[OK] Panggilan 2 selesai. Token input: {in2} (cache_create: {usage2.get('cache_creation_input_tokens', 0)}, cache_read: {usage2.get('cache_read_input_tokens', 0)}), output: {out2}, thinking: {usage2.get('thinking_tokens', 0)}")

    # Verifikasi angka pada temuan kunci
    raw_findings = res1.get("key_findings", [])
    verified_findings = check_numbers_in_text(raw_findings, source_text)

    # Susun data gabungan (tanggal sesuai WIB Asia/Jakarta)
    today_str = get_wib_today_str()
    d_info = res1.get("data_and_features", {})
    av_str = f"Data: {d_info.get('data_available', 'tidak disebutkan')}, kode: {d_info.get('code_available', 'tidak disebutkan')}"

    # Hitung estimasi biaya terperinci dengan prompt caching
    c1_create = usage1.get("cache_creation_input_tokens", 0)
    c1_read = usage1.get("cache_read_input_tokens", 0)
    c1_base = in1
    c2_create = usage2.get("cache_creation_input_tokens", 0)
    c2_read = usage2.get("cache_read_input_tokens", 0)
    c2_base = in2

    # Tarif per token (Claude 3.5 Sonnet standard: $3 base, $3.75 cache write, $0.30 cache read, $15 output)
    cost_c1 = (c1_base * 0.000003) + (c1_create * 0.00000375) + (c1_read * 0.0000003) + (out1 * 0.000015)
    cost_c2 = (c2_base * 0.000003) + (c2_create * 0.00000375) + (c2_read * 0.0000003) + (out2 * 0.000015)
    total_cost = cost_c1 + cost_c2

    final_paper = {
        "id": paper_meta.get("doi") or paper_meta.get("id", f"paper-{today_str}"),
        "date": today_str,
        "t": res1.get("t_id") or paper_meta.get("title"),
        "t_original": paper_meta.get("title"),
        "a": paper_meta.get("authors"),
        "authors_full": paper_meta.get("authors_full", []),
        "y": paper_meta.get("year"),
        "v": paper_meta.get("venue"),
        "lic": paper_meta.get("license"),
        "lvl": res1.get("reading_level", "Menengah"),
        "min": res1.get("estimated_reading_minutes", 12),
        "topic": paper_meta.get("topic_display"),
        "topic_id": paper_meta.get("topic_id"),
        "doi": paper_meta.get("doi"),
        "url": paper_meta.get("best_url"),
        "landing_page_url": paper_meta.get("landing_page_url"),
        "pdf_url": paper_meta.get("pdf_url"),
        "source_mode": source_mode,
        "one": res1.get("one_sentence"),
        "prob": res1.get("background_and_problem"),
        "method": res1.get("method"),
        "steps": res1.get("method_steps", []),
        "find": verified_findings,
        "impl": res1.get("why_it_matters"),
        "lim": res1.get("limitations"),
        "why": res1.get("why_relevant_for_energy_student"),
        "d": {
            "src": d_info.get("data_source", "Tidak disebutkan"),
            "n": str(d_info.get("sample_size", "Tidak disebutkan")),
            "per": str(d_info.get("period_or_conditions", "Tidak disebutkan")),
            "inp": str(d_info.get("inputs_or_features", "Tidak disebutkan")),
            "out": str(d_info.get("outputs_or_targets", "Tidak disebutkan")),
            "av": av_str
        },
        "ass": res2.get("critical_reading", {}).get("author_stated_assumptions", []),
        "al": res2.get("critical_reading", {}).get("author_stated_limitations", []),
        "th": res2.get("critical_reading", {}).get("ai_thinking_prompts", []),
        "gl": res2.get("glossary", []),
        "qz": res2.get("quiz", []),
        "cite": paper_meta.get("citation_apa7"),
        "related_works": paper_meta.get("related_works", []),
        "token_usage": {
            "call1_input": in1,
            "call1_output": out1,
            "call1_cache_create": c1_create,
            "call1_cache_read": c1_read,
            "call1_thinking": usage1.get("thinking_tokens", 0),
            "call2_input": in2,
            "call2_output": out2,
            "call2_cache_create": c2_create,
            "call2_cache_read": c2_read,
            "call2_thinking": usage2.get("thinking_tokens", 0),
            "total_input": in1 + in2,
            "total_output": out1 + out2,
            "total_tokens": in1 + in2 + out1 + out2,
            "estimated_cost_usd": round(total_cost, 4)
        }
    }

    print(f"[INFO] Total token terpakai dalam sesi ini: {final_paper['token_usage']['total_tokens']}")
    return final_paper


def summarize_paper(paper_meta: Dict[str, Any], mode: str) -> Dict[str, Any]:
    """
    Mengorkestrasi peringkasan berdasarkan mode yang dipilih:
    - 'mock': Mengembalikan data sampel realistis tanpa panggil API.
    - 'no-ai': Menyusun ringkasan berbasis metadata & abstrak OpenAlex saja.
    - 'live': Mengunduh PDF dan memanggil Claude API (jika ANTHROPIC_API_KEY tersedia).
    """
    if mode == "mock":
        print("[MODE] --mock aktif: Mengembalikan data sampel realistis tanpa koneksi API.")
        mock_data = SAMPLE_MOCK_PAPER.copy()
        mock_data["date"] = get_wib_today_str()
        return mock_data

    # Cek kunci API untuk mode live
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if mode == "live" and not api_key:
        print("[WARN] Mode --live diminta tetapi ANTHROPIC_API_KEY tidak ada di lingkungan.")
        print("[INFO] Sesuai aturan sistem: Otomatis beralih ke mode --no-ai.")
        mode = "no-ai"

    if mode == "no-ai":
        return build_no_ai_summary(paper_meta)

    # Muat teks lengkap yang telah diunduh oleh fetch_paper.py (tanpa mengulang unduhan)
    source_text = ""
    cached_file = paper_meta.get("full_text_file")
    ft_type = paper_meta.get("full_text_type")

    if cached_file and Path(cached_file).exists():
        print(f"[INFO] Menggunakan teks lengkap tersimpan dari fetch_paper.py: {cached_file} ({ft_type})")
        if ft_type == "pdf":
            try:
                reader = PdfReader(cached_file)
                extracted = []
                total_len = 0
                for page in reader.pages:
                    t = page.extract_text() or ""
                    if t.strip():
                        extracted.append(t)
                        total_len += len(t)
                    if total_len >= 60000:
                        break
                source_text = "\n\n".join(extracted).strip()[:60000]
            except Exception as e:
                print(f"[WARN] Gagal membaca berkas cache PDF ({e}).")
        elif ft_type == "html":
            try:
                with open(cached_file, "r", encoding="utf-8") as tf:
                    source_text = tf.read()[:60000]
            except Exception as e:
                print(f"[WARN] Gagal membaca berkas cache teks HTML ({e}).")

    # Jika cache tidak ada / gagal, coba unduh PDF jika ada pdf_url
    if not source_text and paper_meta.get("pdf_url"):
        pdf_text, _ = download_and_extract_pdf_text(paper_meta.get("pdf_url"))
        if pdf_text:
            source_text = pdf_text

    # Jika tetap belum ada teks lengkap, gunakan teks abstrak
    if not source_text:
        source_text = paper_meta.get("abstract", "")
        print("[INFO] Menggunakan teks abstrak sebagai sumber ringkasan.")

    # Aturan ambang batas 6.000 karakter sesuai permintaan
    char_len = len(source_text)
    print(f"[INFO] Panjang teks sumber masukan: {char_len} karakter.")
    if char_len < 6000:
        source_mode = "abstract_only"
        print(f"[INFO] Teks di bawah 6.000 karakter ({char_len} char) -> source_mode='abstract_only'.")
    else:
        source_mode = "full_text"
        print(f"[INFO] Teks mencapai {char_len} karakter (>= 6.000 char) -> source_mode='full_text'.")

    return run_live_summarization(paper_meta, source_text, source_mode)


def update_docs_data(paper_data: Dict[str, Any], date_str: str, dry_run: bool = False) -> None:
    """
    Menyimpan paper terangkum ke docs/data/{date}.json dan memperbarui docs/data/index.json.
    Jika dry_run=True, berkas permanen tidak ditimpa/ditulis, melainkan ditulis ke data/preview_summary.json.
    """
    if dry_run:
        preview_path = REPO_ROOT / "data" / "preview_summary.json"
        preview_path.parent.mkdir(parents=True, exist_ok=True)
        with open(preview_path, "w", encoding="utf-8") as f:
            json.dump(paper_data, f, indent=2, ensure_ascii=False)
        print(f"[DRY-RUN] Pratinjau ringkasan ditulis ke: {preview_path}")
        return

    DOCS_DATA_DIR.mkdir(parents=True, exist_ok=True)
    paper_file = DOCS_DATA_DIR / f"{date_str}.json"
    with open(paper_file, "w", encoding="utf-8") as f:
        json.dump(paper_data, f, indent=2, ensure_ascii=False)
    print(f"[OK] Berkas paper harian disimpan: {paper_file}")

    # Perbarui docs/data/index.json
    index_file = DOCS_DATA_DIR / "index.json"
    index_list: List[Dict[str, Any]] = []
    if index_file.exists():
        try:
            with open(index_file, "r", encoding="utf-8") as f:
                index_list = json.load(f)
        except Exception as e:
            print(f"[WARN] Gagal membaca index.json ({e}), membuat index baru.")

    # Filter entry dengan tanggal sama jika sudah ada
    index_list = [item for item in index_list if item.get("date") != date_str]

    # Masukkan ringkasan singkat untuk indeks arsip
    index_entry = {
        "id": paper_data.get("id"),
        "date": date_str,
        "t": paper_data.get("t"),
        "t_original": paper_data.get("t_original"),
        "a": paper_data.get("a"),
        "y": paper_data.get("y"),
        "v": paper_data.get("v"),
        "lic": paper_data.get("lic"),
        "lvl": paper_data.get("lvl"),
        "min": paper_data.get("min"),
        "topic": paper_data.get("topic"),
        "topic_id": paper_data.get("topic_id"),
        "doi": paper_data.get("doi"),
        "url": paper_data.get("url"),
        "source_mode": paper_data.get("source_mode"),
        "one": paper_data.get("one")
    }
    # Tambahkan di awal list (urutan kronologis terbaru pertama)
    index_list.insert(0, index_entry)

    with open(index_file, "w", encoding="utf-8") as f:
        json.dump(index_list, f, indent=2, ensure_ascii=False)
    print(f"[OK] Indeks arsip diperbarui: {index_file} (Total item: {len(index_list)})")


def main():
    parser = argparse.ArgumentParser(description="Summarize scientific energy paper.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--mock", action="store_true", help="Gunakan sample mock data realistis (tanpa API)")
    group.add_argument("--no-ai", action="store_true", help="Lewati AI; hanya gunakan metadata & abstrak OpenAlex")
    group.add_argument("--live", action="store_true", help="Jalankan pemanggilan Claude API nyata")
    parser.add_argument("--dry-run", action="store_true", help="Jalankan lokal tanpa memperbarui berkas arsip permanen")
    parser.add_argument("--input", type=str, default="data/latest_paper.json", help="Path berkas metadata masukan dari fetch_paper.py")
    parser.add_argument("--output-date", type=str, default=None, help="Tanggal terbit (format YYYY-MM-DD), default hari ini")
    parser.add_argument("--force", action="store_true", help="Timpa JSON hari ini jika email sebelumnya belum selesai terkirim")

    args = parser.parse_args()

    mode = "mock"
    if args.no_ai:
        mode = "no-ai"
    elif args.live:
        mode = "live"
    elif args.mock:
        mode = "mock"

    today_str = args.output_date or get_wib_today_str()
    target_doc = DOCS_DATA_DIR / f"{today_str}.json"
    if not args.dry_run and target_doc.exists():
        if not args.force:
            print(f"[SKIP] Publikasi harian {target_doc} sudah ada. Peringkasan dilewati agar tidak duplikat.")
            return
        # Jika --force diberikan, periksa apakah email pada run sebelumnya sudah terkirim
        prev_email_sent = False
        try:
            with open(target_doc, "r", encoding="utf-8") as tf:
                prev_data = json.load(tf)
                prev_email_sent = prev_data.get("email_sent") is True
        except Exception:
            prev_email_sent = False

        if prev_email_sent:
            print(f"[SKIP] Publikasi harian {target_doc} sudah ada dan email sebelumnya sudah terkirim (email_sent=true). Gunakan JSON tersimpan untuk mengirim ulang email tanpa memanggil API.")
            return
        print(f"[FORCE] Publikasi harian {target_doc} ada namun email sebelumnya belum terkirim. Menjalankan ulang dan menimpa JSON...")

    print(f"[*] Menjalankan peringkasan dengan mode: --{mode} (tanggal WIB: {today_str}, dry-run: {args.dry_run}, force: {args.force})")

    paper_meta = {}
    if mode != "mock":
        input_path = REPO_ROOT / args.input
        if not input_path.exists():
            print(f"[ERROR] Berkas metadata {input_path} tidak ditemukan. Jalankan fetch_paper.py terlebih dahulu.")
            sys.exit(1)
        with open(input_path, "r", encoding="utf-8") as f:
            paper_meta = json.load(f)

    result = summarize_paper(paper_meta, mode)
    result["date"] = today_str
    result["email_sent"] = False

    print("\n" + "=" * 60)
    print("HASIL PERINGKASAN:")
    print("=" * 60)
    print(f"Judul         : {result.get('t')}")
    print(f"Penulis       : {result.get('a')} ({result.get('y')})")
    print(f"Topik         : {result.get('topic')}")
    print(f"Tingkat/Waktu : {result.get('lvl')} ({result.get('min')} menit)")
    print(f"Mode Sumber   : {result.get('source_mode')}")
    print(f"Inti          : {result.get('one')[:160]}...")
    print(f"Temuan Utama  : {len(result.get('find', []))} butir")
    print(f"Glosarium     : {len(result.get('gl', []))} istilah")
    print(f"Kuis          : {len(result.get('qz', []))} pertanyaan")
    print("=" * 60)

    update_docs_data(result, today_str, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
