#!/usr/bin/env python3
"""
send_email.py
=============
Bagian dari proyek Jurnal Harian.
Mengirimkan ringkasan paper harian via Gmail SMTP (port 465 SSL):
- Menghasilkan email berformat multipart (HTML ramah perangkat bergerak + teks polos).
- Judul email: [Jurnal Harian] <judul dipotong maksimal 80 karakter>.
- Isi: Judul, Penulis & Tahun, Ringkasan Inti, 3 Temuan Utama Teratas, Tingkat & Estimasi Waktu Baca,
  Tautan 'Buka di website', Tautan 'Baca paper asli' (dengan label lisensi), dan pemberitahuan
  'Ringkasan otomatis, cek ke artikel asli'.
- Tidak menyertakan kuis, catatan, atau lampiran PDF.
- Jika variabel email (EMAIL_ADDRESS, EMAIL_APP_PASSWORD, EMAIL_TO) belum diatur, atau
  jika dipanggil dengan --dry-run, proses pengiriman dilewati dan pratinjau disimpan ke
  data/email_preview.html.
- Flag --test: Mengirim email uji koneksi singkat untuk memverifikasi akun SMTP.

Penggunaan:
    python scripts/send_email.py --dry-run
    python scripts/send_email.py --input data/preview_summary.json
    python scripts/send_email.py --test
"""

import os
import sys
import json
import smtplib
import argparse
import datetime
from pathlib import Path
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Dict, Any, Optional

from dotenv import load_dotenv

# Muat variabel lingkungan
load_dotenv()

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
PREVIEW_HTML_PATH = DATA_DIR / "email_preview.html"


def get_wib_now() -> datetime.datetime:
    """Mengembalikan waktu saat ini dalam zona waktu Asia/Jakarta (WIB, UTC+7)."""
    try:
        from zoneinfo import ZoneInfo
        wib_tz = ZoneInfo("Asia/Jakarta")
    except Exception:
        wib_tz = datetime.timezone(datetime.timedelta(hours=7), name="WIB")
    return datetime.datetime.now(wib_tz)


def get_wib_timestamp_str() -> str:
    """Format waktu kirim WIB yang jelas untuk footer email."""
    return get_wib_now().strftime("%Y-%m-%d %H:%M:%S WIB")


def get_website_url(paper_id: Optional[Any] = None) -> str:
    """
    Menentukan tautan ke website GitHub Pages.
    Dapat dikonfigurasi melalui variabel lingkungan SITE_URL.
    """
    base_url = os.environ.get("SITE_URL", "https://aldy.github.io/jurnal-harian").rstrip("/")
    if paper_id:
        return f"{base_url}/index.html?id={paper_id}"
    return f"{base_url}/index.html"


def generate_email_content(paper: Dict[str, Any]) -> tuple[str, str, str]:
    """
    Menghasilkan subjek, teks polos, dan HTML responsif untuk email ringkasan harian.
    """
    title = paper.get("t") or paper.get("title") or "Artikel Ilmiah Energi Harian"
    authors = paper.get("a") or paper.get("authors") or "Penulis Ilmiah"
    year = paper.get("y") or paper.get("year") or 2025
    venue = paper.get("v") or paper.get("venue") or "Jurnal Terindeks"
    topic = paper.get("topic") or "Energi"
    lvl = paper.get("lvl") or "Menengah"
    read_min = paper.get("min") or 10
    lic = paper.get("lic") or "Open Access"
    paper_url = paper.get("url") or "#"
    website_url = get_website_url(paper.get("id"))

    # Potong subjek jika lebih dari 80 karakter
    subject_title = title if len(title) <= 80 else title[:77] + "..."
    subject = f"[Jurnal Harian] {subject_title}"

    one_sentence = paper.get("one") or "Ringkasan inti naskah ilmiah hari ini."
    findings = paper.get("find") or []
    top3_findings = findings[:3] if findings else ["Temuan utama selengkapnya dapat dibaca pada naskah asli."]
    sent_wib = get_wib_timestamp_str()

    # 1. Plain-text version
    text_findings = "\n".join([f"  * {f}" for f in top3_findings])
    plain_text = f"""JURNAL HARIAN ENERGI
{'-' * 50}
Judul   : {title}
Penulis : {authors} ({year}) — {venue}
Topik   : {topic}
Tingkat : {lvl} (Estimasi baca: {read_min} menit)
Lisensi : {lic}

INTI ARTIKEL:
{one_sentence}

3 TEMUAN UTAMA TERATAS:
{text_findings}

TAUTAN:
* Buka di Website: {website_url}
* Baca Paper Asli ({lic}): {paper_url}

{'-' * 50}
Catatan: Ringkasan otomatis, cek ke artikel asli.
Waktu kirim: {sent_wib}
"""

    # 2. Responsive HTML version (tema selaras navy & lime)
    findings_html = "".join([f"<li style='margin-bottom:8px;line-height:1.45;'>{f}</li>" for f in top3_findings])

    html_content = f"""<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{subject}</title>
</head>
<body style="margin:0;padding:24px 12px;background-color:#090e19;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#f1f4fa;">
  <table role="presentation" width="100%" border="0" cellspacing="0" cellpadding="0" style="max-width:620px;margin:0 auto;background-color:#111a2c;border:1px solid #22304a;border-radius:20px;overflow:hidden;">
    <!-- HEADER -->
    <tr>
      <td style="padding:24px 28px;background-color:#141d30;border-bottom:1px solid #22304a;">
        <table width="100%" border="0" cellspacing="0" cellpadding="0">
          <tr>
            <td>
              <span style="display:inline-block;width:12px;height:12px;border-radius:4px;background-color:#a8ff1f;margin-right:8px;vertical-align:middle;"></span>
              <strong style="font-size:16px;letter-spacing:-0.01em;color:#f1f4fa;">Jurnal Harian Energi</strong>
            </td>
            <td align="right">
              <span style="font-size:12px;color:#8996ae;background-color:#22304a;padding:4px 12px;border-radius:999px;">{topic}</span>
            </td>
          </tr>
        </table>
      </td>
    </tr>

    <!-- CONTENT -->
    <tr>
      <td style="padding:28px;">
        <div style="font-size:13px;color:#8996ae;margin-bottom:6px;">{authors} ({year}) • <em>{venue}</em></div>
        <h1 style="font-size:22px;line-height:1.3;margin:0 0 16px 0;color:#ffffff;font-weight:600;">{title}</h1>

        <div style="margin-bottom:20px;">
          <span style="display:inline-block;background-color:#1e293b;color:#a8ff1f;font-size:12px;padding:4px 10px;border-radius:999px;margin-right:6px;font-weight:600;">{lvl}</span>
          <span style="display:inline-block;background-color:#1e293b;color:#cbd5e1;font-size:12px;padding:4px 10px;border-radius:999px;margin-right:6px;">⏱ {read_min} menit baca</span>
          <span style="display:inline-block;background-color:#1e293b;color:#cbd5e1;font-size:12px;padding:4px 10px;border-radius:999px;">📄 {lic}</span>
        </div>

        <!-- INTI -->
        <div style="background-color:#172238;border-left:4px solid #a8ff1f;padding:14px 18px;border-radius:8px;margin-bottom:24px;">
          <strong style="display:block;font-size:12px;text-transform:uppercase;color:#a8ff1f;letter-spacing:0.04em;margin-bottom:4px;">Inti Gagasan:</strong>
          <p style="margin:0;font-size:15px;line-height:1.55;color:#e2e8f0;">{one_sentence}</p>
        </div>

        <!-- 3 TEMUAN -->
        <h2 style="font-size:14px;text-transform:uppercase;color:#a8ff1f;letter-spacing:0.04em;margin:0 0 10px 0;">Top 3 Temuan Utama:</h2>
        <ul style="margin:0 0 28px 0;padding-left:20px;font-size:14px;color:#d6deec;">
          {findings_html}
        </ul>

        <!-- TOMBOL AKSI -->
        <table role="presentation" border="0" cellspacing="0" cellpadding="0" style="margin-bottom:24px;">
          <tr>
            <td style="border-radius:999px;background-color:#a8ff1f;text-align:center;">
              <a href="{website_url}" target="_blank" rel="noopener noreferrer" style="background-color:#a8ff1f;border:1px solid #a8ff1f;border-radius:999px;color:#0a0f1a;display:inline-block;font-size:14px;font-weight:700;padding:12px 22px;text-decoration:none;">Buka di Website →</a>
            </td>
            <td style="width:12px;"></td>
            <td style="border-radius:999px;border:1px solid #334155;text-align:center;">
              <a href="{paper_url}" target="_blank" rel="noopener noreferrer" style="border:1px solid #334155;border-radius:999px;color:#f1f4fa;display:inline-block;font-size:14px;padding:12px 20px;text-decoration:none;">Baca Paper Asli ({lic}) ↗</a>
            </td>
          </tr>
        </table>

        <!-- NOTICE FOOTER -->
        <div style="padding-top:18px;border-top:1px solid #22304a;font-size:12px;color:#64748b;line-height:1.5;">
          <p style="margin:0;">⚠️ <em>Ringkasan otomatis, cek ke artikel asli.</em></p>
          <p style="margin:4px 0 0 0;">Email ini dikirimkan otomatis oleh bot Jurnal Harian sebagai sarana studi literatur sains energi terbuka.</p>
          <p style="margin:6px 0 0 0;font-size:11px;color:#475569;">Waktu kirim: {sent_wib}</p>
        </div>
      </td>
    </tr>
  </table>
</body>
</html>
"""
    return subject, plain_text, html_content


def save_local_preview(html_content: str, path: Path = PREVIEW_HTML_PATH) -> None:
    """
    Menyimpan salinan pratinjau HTML email ke media lokal.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(html_content)
    print(f"[OK] Berkas pratinjau email HTML disimpan: {path}")


def send_via_gmail_smtp(subject: str, plain_text: str, html_content: str) -> bool:
    """
    Mengirimkan email melalui Gmail SMTP SSL (smtp.gmail.com, port 465).
    Memeriksa variabel lingkungan: EMAIL_ADDRESS, EMAIL_APP_PASSWORD, EMAIL_TO.
    """
    sender_email = os.environ.get("EMAIL_ADDRESS")
    sender_password = os.environ.get("EMAIL_APP_PASSWORD")
    recipient_email = os.environ.get("EMAIL_TO")

    if not sender_email or not sender_password or not recipient_email:
        print("[WARN] Variabel email (EMAIL_ADDRESS, EMAIL_APP_PASSWORD, EMAIL_TO) belum lengkap di lingkungan.")
        print("[INFO] Pengiriman SMTP dilewati. Hanya menyimpan berkas pratinjau HTML lokal.")
        return False

    # Buat pesan MIME multipart
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = f"Jurnal Harian <{sender_email}>"
    msg["To"] = recipient_email

    part1 = MIMEText(plain_text, "plain", "utf-8")
    part2 = MIMEText(html_content, "html", "utf-8")
    msg.attach(part1)
    msg.attach(part2)

    try:
        print(f"[INFO] Menghubungkan ke smtp.gmail.com:465 (SSL) atas nama {sender_email}...")
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as server:
            server.login(sender_email, sender_password)
            server.sendmail(sender_email, [recipient_email], msg.as_string())
        print(f"[OK] Email berhasil dikirimkan ke: {recipient_email}")
        return True
    except smtplib.SMTPAuthenticationError as auth_err:
        print(f"[ERROR] Otentikasi SMTP Gmail gagal: {auth_err}")
        print("[TIP] Pastikan menggunakan 'App Password' 16 digit dari Akun Google (bukan password akun biasa).")
        return False
    except Exception as e:
        print(f"[ERROR] Gagal mengirimkan email via SMTP: {e}")
        return False


def run_test_email() -> None:
    """
    Mengirimkan email uji koneksi sederhana ke alamat penerima.
    """
    print("[*] Menjalankan pengujian koneksi email (--test)...")
    sender_email = os.environ.get("EMAIL_ADDRESS")
    sender_password = os.environ.get("EMAIL_APP_PASSWORD")
    recipient_email = os.environ.get("EMAIL_TO")

    if not sender_email or not sender_password or not recipient_email:
        print("[WARN] Pengujian gagal: EMAIL_ADDRESS, EMAIL_APP_PASSWORD, atau EMAIL_TO belum disetel di .env.")
        print("[INFO] Format di .env:")
        print("       EMAIL_ADDRESS=alamat_anda@gmail.com")
        print("       EMAIL_APP_PASSWORD=xxxx xxxx xxxx xxxx")
        print("       EMAIL_TO=tujuan_anda@gmail.com")
        sys.exit(0)

    test_sub = "[Jurnal Harian] Tes Koneksi Email Berhasil"
    test_text = "Halo!\n\nIni adalah pesan konfirmasi bahwa konfigurasi Gmail SMTP proyek Jurnal Harian telah berfungsi dengan baik."
    test_html = f"""<!DOCTYPE html>
<html>
<body style="font-family:sans-serif;padding:20px;background:#090e19;color:#fff;">
  <div style="max-width:500px;margin:auto;background:#111a2c;padding:24px;border-radius:16px;border:1px solid #22304a;">
    <h2 style="color:#a8ff1f;margin-top:0;">Tes Koneksi Berhasil! ⚡</h2>
    <p>Pengaturan Gmail SMTP untuk <strong>Jurnal Harian</strong> telah aktif dan siap mengirimkan intisari paper harian.</p>
    <p style="font-size:12px;color:#8996ae;">Dikirim dari: {sender_email}</p>
  </div>
</body>
</html>"""

    success = send_via_gmail_smtp(test_sub, test_text, test_html)
    if success:
        print("[OK] Pengujian SMTP sukses! Periksa kotak masuk email Anda.")
    else:
        print("[WARN] Pengujian SMTP tidak berhasil terkirim.")


def main():
    parser = argparse.ArgumentParser(description="Send daily journal email via Gmail SMTP.")
    parser.add_argument("--dry-run", action="store_true", help="Buat pratinjau HTML tanpa mengirim email nyata")
    parser.add_argument("--test", action="store_true", help="Kirim email uji koneksi SMTP singkat")
    parser.add_argument("--input", type=str, default=None, help="Path berkas JSON paper ringkasan")

    args = parser.parse_args()

    if args.test:
        run_test_email()
        return

    # Tentukan berkas input
    input_file = None
    if args.input:
        input_file = Path(args.input)
    else:
        # Coba preview_summary.json dulu, lalu cari file terbaru di docs/data/*.json
        cand_preview = DATA_DIR / "preview_summary.json"
        if cand_preview.exists():
            input_file = cand_preview
        else:
            docs_data = REPO_ROOT / "docs" / "data"
            json_files = sorted(docs_data.glob("20*.json"), reverse=True)
            if json_files:
                input_file = json_files[0]
            elif (docs_data / "sample-1.json").exists():
                input_file = docs_data / "sample-1.json"

    if not input_file or not input_file.exists():
        print("[WARN] Tidak ditemukan berkas data paper. Menggunakan contoh ringkasan internal.")
        paper_data = {
            "id": "contoh-001",
            "t": "Surrogate Model Berbasis Machine Learning untuk Optimasi Komposisi Refrigeran LNG",
            "a": "Penulis Contoh dkk.",
            "y": 2025,
            "v": "Jurnal Contoh Energi",
            "topic": "ML untuk energi",
            "lvl": "Menengah",
            "min": 14,
            "lic": "CC BY 4.0",
            "url": "https://doi.org/10.0000/contoh.2025.001",
            "one": "Model surrogate berbasis machine learning memangkas waktu penyaringan komposisi refrigeran dari jam menjadi menit dengan galat prediksi daya di bawah 3%.",
            "find": [
                "Galat prediksi daya kompresor di bawah 3% pada pengujian kronologis.",
                "Waktu evaluasi kandidat turun dari jam ke menit.",
                "Penghematan daya terbesar diperoleh pada saat beban rendah."
            ]
        }
    else:
        print(f"[INFO] Membaca data paper dari: {input_file}")
        with open(input_file, "r", encoding="utf-8") as f:
            paper_data = json.load(f)

    subject, plain_text, html_content = generate_email_content(paper_data)
    print(f"\nSubjek Email: {subject}")
    print(f"Panjang HTML: {len(html_content)} karakter")

    # Selalu simpan pratinjau lokal
    save_local_preview(html_content)

    if args.dry_run:
        print("[DRY-RUN] Pengiriman email diabaikan. Pratinjau tersimpan di data/email_preview.html.")
        return

    # Kirim jika variabel ada, jika tidak otomatis fallback ke pratinjau saja
    sent = send_via_gmail_smtp(subject, plain_text, html_content)
    if sent and input_file and input_file.exists():
        try:
            docs_data_dir = (REPO_ROOT / "docs" / "data").resolve()
            if input_file.resolve().parent == docs_data_dir and input_file.name != "index.json":
                paper_data["email_sent"] = True
                paper_data["email_sent_at"] = get_wib_timestamp_str()
                with open(input_file, "w", encoding="utf-8") as f:
                    json.dump(paper_data, f, indent=2, ensure_ascii=False)
                print(f"[OK] Status email_sent=true disimpan ke: {input_file}")
        except Exception as e:
            print(f"[WARN] Gagal mencatat email_sent ke {input_file}: {e}")


if __name__ == "__main__":
    main()
