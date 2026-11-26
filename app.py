from flask import Flask, render_template, request, redirect, session,jsonify, flash, url_for,current_app
from werkzeug.security import generate_password_hash, check_password_hash
from io import BytesIO
from flask import send_file
from datetime import datetime
from collections import defaultdict
import mysql.connector
import qrcode
import os
import time
import requests
import re
import random
import math
import os, time
from werkzeug.utils import secure_filename

app = Flask(__name__)


# ================= SECRET KEY =================
app.secret_key = os.getenv("SECRET_KEY", "logistik-barang")

# ================= KONEKSI DATABASE =================
def get_db_connection_azka():
    # Variabel MYSQL* disuntik otomatis oleh Railway saat layanan MySQL
    # dihubungkan ke service ini (load_dotenv tidak menimpanya).
    return mysql.connector.connect(
        host=os.getenv("MYSQLHOST", "localhost"),
        port=int(os.getenv("MYSQLPORT", "3306")),
        user=os.getenv("MYSQLUSER", "root"),
        password=os.getenv("MYSQLPASSWORD", ""),
        database=os.getenv("MYSQLDATABASE", "db_logistik_barang_azkaaa")
    )
@app.after_request
def disable_cache(response):
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return response

UPLOAD_FOLDER = 'static/proof'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
import re
import math
import time
import requests

GEOCODE_CACHE = {}

# =========================
# 🔥 EXTRACT KODE POS
# =========================
def extract_postal_code(address):
    matches = re.findall(r'\b\d{5}\b', str(address))
    return matches[-1] if matches else None


# =========================
# 🔥 DETEKSI KOTA
# =========================
def extract_city(words):
    priority_cities = {
        "jakarta", "bandung", "bekasi", "bogor", "depok",
        "tangerang", "surabaya", "medan", "semarang",
        "makassar", "palembang", "yogyakarta", "solo",
        "cirebon", "tasikmalaya", "garut", "sukabumi",
        "malang", "kediri", "serang", "cikarang",
        "purwakarta", "subang", "karawang", "cianjur"
    }

    text = " ".join(words)

    for city in priority_cities:
        if city in text:
            return city

    wilayah_keywords = ["kota", "kabupaten", "kab", "kecamatan", "kec"]

    for i, w in enumerate(words):
        if w in wilayah_keywords and i + 1 < len(words):
            nxt = words[i + 1]
            if len(nxt) > 2 and not nxt.isdigit():
                return nxt

    blacklist = {
        "rt", "rw", "nomor", "no", "blok", "gang", "jalan",
        "kampung", "desa", "perum", "komplek", "cluster",
        "ruko", "provinsi", "indonesia", "jl", "gg"
    }

    for w in reversed(words):
        if w not in blacklist and not w.isdigit() and len(w) > 2:
            return w

    return "indonesia"


# =========================
# 🔥 NORMALIZE ADDRESS
# =========================
def normalize_address(address):
    address = str(address).lower().strip()

    replacements = {
        "jl.": "jalan ",
        "jln": "jalan ",
        "jl ": "jalan ",
        "gg.": "gang ",
        "kp.": "kampung ",
        "kec.": "kecamatan ",
        "kab.": "kabupaten ",
        "prov.": "provinsi "
    }

    for k, v in replacements.items():
        address = address.replace(k, v)

    address = re.sub(r'\b\d{5}\b', lambda m: f" {m.group(0)} ", address)
    address = re.sub(r'rt\s*0*(\d+)', r'rt \1', address)
    address = re.sub(r'rw\s*0*(\d+)', r'rw \1', address)
    address = re.sub(r'no\.\s*(\d+)', r' nomor \1 ', address)
    address = re.sub(r'no\s*(\d+)', r' nomor \1 ', address)

    address = re.sub(r'(\d)([a-zA-Z])', r'\1 \2', address)
    address = re.sub(r'([a-zA-Z])(\d)', r'\1 \2', address)

    address = re.sub(r'[^a-z0-9\s,/-]', ' ', address)
    address = re.sub(r',+', ', ', address)
    address = re.sub(r'\bindonesia\b', '', address)
    address = re.sub(r'\s+', ' ', address)
    address = re.sub(r'\bjalan jalan\b', 'jalan', address)

    noise_words = {
        "dekat", "seberang", "belakang", "samping",
        "sebelah", "depan", "arah", "patokan"
    }

    words = [w for w in address.split() if w not in noise_words]
    words = words[:40]

    address = " ".join(words)
    address = re.sub(r'\s+', ' ', address)
    address = re.sub(r',\s*,+', ', ', address)

    return address.strip(" ,")


# =========================
# 🔥 DISPLAY ADDRESS
# =========================
def normalize_address_readable(address):
    address = str(address).lower().strip()

    replacements = {
        "jl.": "jalan",
        "jln": "jalan",
        "jl ": "jalan ",
        "gg.": "gang",
        "kp.": "kampung",
        "kec.": "kecamatan",
        "kab.": "kabupaten",
        "prov.": "provinsi"
    }

    for k, v in replacements.items():
        address = address.replace(k, v)

    address = re.sub(r'rt\s*0*(\d+)', r'rt \1', address)
    address = re.sub(r'rw\s*0*(\d+)', r'rw \1', address)
    address = re.sub(r',\s*', ', ', address)
    address = re.sub(r'\s+', ' ', address)

    return address.title().strip(" ,")


# =========================
# 🔥 CLEAN QUERY
# =========================
def clean_query(q):
    q = re.sub(r'\s+', ' ', q)
    q = re.sub(r',\s*,+', ', ', q)
    q = re.sub(r'\bindonesia\s*,\s*indonesia\b', 'indonesia', q)
    q = re.sub(r'\bjalan jalan\b', 'jalan', q)
    return q.strip(" ,")


# =========================
# 🔥 BUILD SMART QUERY (FINAL FIX)
# =========================
def build_geocode_queries(clean, city_guess, postal_code):
    queries = []

    core = clean.lower()

    # buang country
    core = re.sub(r'\bindonesia\b', '', core)

    # ambil postcode lalu buang dari body
    core = re.sub(r'\b\d{5}\b', '', core)

    # buang provinsi
    provinces = [
        "jawa barat", "jawa tengah", "jawa timur", "dki jakarta",
        "daerah khusus ibukota jakarta", "banten", "bali",
        "sumatera utara", "sumatera selatan"
    ]
    for p in provinces:
        core = re.sub(rf'\b{p}\b', '', core)

    # rapihin koma
    core = re.sub(r',\s*,+', ', ', core)
    core = re.sub(r'\s+', ' ', core).strip(" ,")

    # cegah city dobel
    core_no_city = re.sub(rf'\b{re.escape(city_guess)}\b', '', core).strip(" ,")
    core_no_city = re.sub(r',\s*,+', ', ', core_no_city).strip(" ,")

    core_jl = re.sub(r'\bjalan\b', 'jl', core_no_city)
    core_no_jalan = re.sub(r'\bjalan\b', '', core_no_city).strip(" ,")

    # PRIORITAS
    queries.append(clean_query(f"{core_no_city}, {city_guess}, indonesia"))
    queries.append(clean_query(f"{core_jl}, {city_guess}, indonesia"))

    if postal_code:
        queries.append(clean_query(f"{core_no_city}, {city_guess}, {postal_code}, indonesia"))
        queries.append(clean_query(f"{core_jl}, {city_guess}, {postal_code}, indonesia"))

    queries.append(clean_query(f"{core_no_jalan}, {city_guess}, indonesia"))

    # fallback kecamatan
    kec_match = re.search(r'kecamatan\s+([a-z0-9\s]+?)(?:,|$)', clean)
    if kec_match:
        kec = kec_match.group(1).strip()
        queries.append(clean_query(f"kecamatan {kec}, {city_guess}, indonesia"))

    # fallback suburb
    suburb_match = re.search(r',\s*([a-z\s]+?),\s*kecamatan', clean)
    if suburb_match:
        suburb = suburb_match.group(1).strip()
        queries.append(clean_query(f"{suburb}, {city_guess}, indonesia"))

    seen = set()
    queries = [q for q in queries if q and not (q in seen or seen.add(q))]
    return queries


# =========================
# 🔥 SCORE RESULT (FINAL FIX)
# =========================
def score_result(result, clean, postal_code, city_guess):
    score = 0

    display = str(result.get("display_name", "")).lower()
    addr = result.get("address", {})

    clean_words = [w for w in clean.split() if len(w) > 2]
    match_count = sum(1 for w in clean_words if w in display)
    score += match_count * 4

    if match_count < 3:
        score -= 25

    if postal_code and postal_code in display:
        score += 10

    city_fields = " ".join([
        str(addr.get("city", "")),
        str(addr.get("town", "")),
        str(addr.get("county", "")),
        str(addr.get("state_district", ""))
    ]).lower()

    if city_guess in city_fields:
        score += 10

    if addr.get("road"):
        score += 15
    if addr.get("house_number"):
        score += 18
    if addr.get("suburb") or addr.get("village"):
        score += 10

    generic_only = (
        not addr.get("road")
        and not addr.get("house_number")
        and not addr.get("suburb")
        and not addr.get("village")
    )

    if generic_only:
        score -= 30

    return score


# =========================
# 🔥 GEOCODE (FINAL FIX)
# =========================
def get_lat_lng_city_from_address(address):
    try:
        if not address:
            return None

        cache_key = normalize_address(address)

        if cache_key in GEOCODE_CACHE:
            return GEOCODE_CACHE[cache_key]

        readable = normalize_address_readable(address)
        clean = normalize_address(address)
        postal_code = extract_postal_code(address)
        city_guess = extract_city(clean.split())

        url = "https://nominatim.openstreetmap.org/search"
        headers = {"User-Agent": "LogisticsAzka/1.0"}

        queries = build_geocode_queries(clean, city_guess, postal_code)

        best_candidate = None
        best_score = -999

        for q in queries:
            if len(q) < 8:
                continue

            print("🔍 TRY:", {"q": q})
            time.sleep(1)

            try:
                res = requests.get(
                    url,
                    params={
                        "q": q,
                        "format": "json",
                        "limit": 5,
                        "addressdetails": 1,
                        "countrycodes": "id"
                    },
                    headers=headers,
                    timeout=12
                )

                if res.status_code != 200:
                    continue

                data = res.json()
                if not data:
                    continue

                for result in data:
                    addr = result.get("address", {})
                    if addr.get("country_code") != "id":
                        continue

                    score = score_result(result, clean, postal_code, city_guess)

                    if score > best_score:
                        best_score = score
                        best_candidate = result

                if best_score >= 45:
                    break

            except Exception:
                time.sleep(1)
                continue

        if best_candidate and best_score >= 8:
            addr = best_candidate.get("address", {})

            city = (
                addr.get("city")
                or addr.get("town")
                or addr.get("county")
                or addr.get("state_district")
                or city_guess
            )

            output = {
                "lat": float(best_candidate["lat"]),
                "lng": float(best_candidate["lon"]),
                "city": str(city).upper(),
                "postal_code": postal_code,
                "address_display": readable,
                "address_full": best_candidate.get("display_name", readable)
            }

            GEOCODE_CACHE[cache_key] = output
            return output

    except Exception as e:
        print("🔥 ERROR:", e)

    fallback_city = extract_city(normalize_address(address).split())

    return {
        "lat": None,
        "lng": None,
        "city": str(fallback_city).upper(),
        "postal_code": extract_postal_code(address),
        "address_display": normalize_address_readable(address),
        "address_full": normalize_address_readable(address)
    }


# =========================
# 🔥 HAVERSINE
# =========================
def haversine(lat1, lon1, lat2, lon2):
    try:
        if None in [lat1, lon1, lat2, lon2]:
            return 999999

        lat1, lon1, lat2, lon2 = map(float, [lat1, lon1, lat2, lon2])

        R = 6371.0
        dlat = math.radians(lat2 - lat1)
        dlon = math.radians(lon2 - lon1)

        a = (
            math.sin(dlat / 2) ** 2 +
            math.cos(math.radians(lat1)) *
            math.cos(math.radians(lat2)) *
            math.sin(dlon / 2) ** 2
        )

        return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    except Exception:
        return 999999
def safe_filename(name):
    return re.sub(r'[^a-zA-Z0-9_-]', '_', name.lower())
def get_description(status, warehouse_name, is_interisland, receiver_city="", next_warehouse_city=""):
    if status == 'PICKUP':
        return "📦 Paket telah diserahkan kepada driver"

    # SETELAH PICKUP + SCAN OUT
    if status == 'ARRIVED_AT_ORIGIN_HUB':
        next_city = next_warehouse_city or receiver_city or 'gudang selanjutnya'
        return f"🚚 Paket telah keluar dari gudang asal {warehouse_name}|{next_city}"

    if status == 'IN_TRANSIT':
        if is_interisland:
            return f"🚢 Paket sedang dalam pengiriman antar pulau dari {warehouse_name} ke {receiver_city or 'wilayah tujuan'}"
        next_city = next_warehouse_city or receiver_city or 'daerah tujuan'
        return f"🚛 Paket sedang dalam perjalanan dari {warehouse_name}|{next_city}"

    if status == 'TRANSIT_HUB':
        return f"🔄 Paket sedang transit di hub {warehouse_name}"

    if status == 'READY_FOR_DELIVERY':
        return f"📍 Paket siap dikirim ke {receiver_city or 'alamat penerima'}"

    return "-"

@app.route('/', methods=['GET', 'POST'])
@app.route('/login_azka', methods=['GET', 'POST'])
def login_azka():

    # 🔒 JIKA SUDAH LOGIN, TIDAK BOLEH BALIK KE LOGIN
    if session.get('logged_in_azka'):
        return redirect(url_for('dashboard_azka'))

    if request.method == "POST":
        username_azka = request.form['username_azka']
        password_azka = request.form['password_azka']

        conn = get_db_connection_azka()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                id_azka,
                username_azka,
                password_hash_azka,
                role_id_azka,
                warehouse_id_azka
            FROM tbl_users_azka
            WHERE username_azka = %s
        """, (username_azka,))

        user_azka = cursor.fetchone()
        cursor.close()
        conn.close()

        if not user_azka:
            flash("Username tidak ditemukan!", "danger")
            return redirect(url_for('login_azka'))

        if not check_password_hash(
            user_azka['password_hash_azka'],
            password_azka
        ):
            flash("Password salah!", "danger")
            return redirect(url_for('login_azka'))

        # 🔐 RESET SESSION TOTAL
        session.clear()

        # ✅ SESSION FINAL
        session['logged_in_azka'] = True
        session['user_id_azka'] = user_azka['id_azka']
        session['username_azka'] = user_azka['username_azka']
        session['role_id_azka'] = user_azka['role_id_azka']
        session['warehouse_id_azka'] = user_azka['warehouse_id_azka']

        insert_log_azka(
            user_azka['id_azka'],
            "Login",
            f"User {user_azka['username_azka']} berhasil login"
        )

        flash("Login berhasil!", "success")
        return redirect(url_for('dashboard_azka'))

    return render_template("login_azka.html")

@app.route('/generate_qr/<tracking_number>')
def generate_qr(tracking_number):
    # Generate QR code for the tracking number
    qr = qrcode.make(tracking_number)
    img = BytesIO()
    qr.save(img, 'PNG')
    img.seek(0)
    return send_file(img, mimetype='image/png')

@app.route('/dashboard_azka')
def dashboard_azka():
    if 'user_id_azka' not in session:
        flash("Silakan login terlebih dahulu!", "warning")
        return redirect(url_for('login_azka'))

    role_azka = session.get('role_id_azka')
    
    dashboard_map_azka = {
        1: 'admin_dashboard_azka',
        2: 'gudang_dashboard_azka',
        3: 'kurir_dashboard_azka',
        5: 'dashboard_sopir_azka'
    }

    if role_azka in dashboard_map_azka:
        return redirect(url_for(dashboard_map_azka[role_azka]))

    flash("Role tidak dikenali!", "danger")
    return redirect(url_for('login_azka'))

# ===========================
#   ADMIN DASHBOARD
# ===========================

@app.route('/admin_dashboard_azka')
def admin_dashboard_azka():
    if 'user_id_azka' not in session:
        flash("Silakan login dulu!", "warning")
        return redirect(url_for('login_azka'))

    if session.get('role_id_azka') != 1:
        flash("Akses ditolak!", "danger")
        return redirect(url_for('dashboard_azka'))

    conn_azka = get_db_connection_azka()
    cursor_azka = conn_azka.cursor(dictionary=True)
    

    tables_azka = {
        "total_users_azka": "tbl_users_azka",
        "total_warehouses_azka": "tbl_warehouses_azka",
        "total_shipment_azka": "tbl_shipment_azka",
        "total_logs_azka": "tbl_activity_logs_azka",
        "total_barang_azka": "tbl_products_azka",
    }

    totals_azka = {}
    for key_azka, table_azka in tables_azka.items():
        cursor_azka.execute(f"SELECT COUNT(*) AS total_azka FROM {table_azka}")
        totals_azka[key_azka] = cursor_azka.fetchone()['total_azka']

    # ===================== TOTAL KURIR =====================
    cursor_azka.execute("""
        SELECT COUNT(*) AS total_couriers_azka
        FROM tbl_users_azka
        WHERE role_id_azka = 3
    """)
    total_couriers_azka = cursor_azka.fetchone()['total_couriers_azka']
    cursor_azka.execute("""
        SELECT COUNT(*) AS total_driver_azka
        FROM tbl_users_azka
        WHERE role_id_azka = 5
    """)
    total_driver_azka = cursor_azka.fetchone()['total_driver_azka']

        # ===================== STATUS SHIPMENT =====================
    status_list_azka = [
        'CREATED',
        'PICKUP',
        'ARRIVED_AT_ORIGIN_HUB',
        'IN_TRANSIT',
        'SORTING',
        'READY_FOR_DELIVERY',
        'DELIVERED'
    ]


    status_count_azka = {}
    for status_azka in status_list_azka:
        cursor_azka.execute("""
            SELECT COUNT(*) AS total_azka
            FROM tbl_shipment_azka
            WHERE status_azka = %s
        """, (status_azka,))
        status_count_azka[status_azka] = cursor_azka.fetchone()['total_azka']

# ===================== LOG PAKET PER SHIPMENT (FINAL - NO DOUBLE) + ESTIMASI WAKTU =====================
    cursor_azka.execute("""
    SELECT DISTINCT
        s.id_azka AS shipment_id_azka,
        s.tracking_number_azka,
        s.status_azka,
        s.created_at_azka AS shipment_created_at,
        s.updated_at_azka AS delivered_time,

        u.username_azka AS nama_aktor_azka,

        CASE
            WHEN u.role_id_azka = 3 THEN 'KURIR'
            WHEN u.role_id_azka = 5 THEN 'DRIVER'
            WHEN u.role_id_azka = 2 THEN 'GUDANG'
            ELSE 'Administrator'
        END AS role_aktor_azka,

        CASE
            WHEN l.actions_azka IS NOT NULL THEN l.actions_azka
            ELSE CONCAT('Update paket ', s.tracking_number_azka)
        END AS deskripsi_azka,

        l.created_at_azka

    FROM tbl_activity_logs_azka l

    JOIN tbl_users_azka u
        ON l.user_id_azka = u.id_azka

    JOIN tbl_shipment_azka s
        ON l.actions_azka LIKE CONCAT('%', s.tracking_number_azka, '%')

    LEFT JOIN (
        SELECT cs1.*
        FROM tbl_courier_scans_azka cs1
        JOIN (
            SELECT courier_id_azka, MAX(scan_time_azka) AS last_scan
            FROM tbl_courier_scans_azka
            GROUP BY courier_id_azka
        ) last_cs
        ON cs1.courier_id_azka = last_cs.courier_id_azka
        AND cs1.scan_time_azka = last_cs.last_scan
    ) cs
    ON cs.courier_id_azka = u.id_azka

    WHERE l.actions_azka LIKE '%Paket%'

    ORDER BY l.created_at_azka DESC
    """)

    raw_logs_azka = cursor_azka.fetchall()

    def calculate_eta(status_azka, updated_at_azka=None, created_at_azka=None):
        """Hitung estimasi waktu berdasarkan status - DELIVERED pakai updated_at_azka dari log"""
        from datetime import datetime, timedelta
        
        now = datetime.now()
        
        if status_azka == 'DELIVERED' and updated_at_azka:
            base_date = created_at_azka or now
            
            # Estimasi total minimal 3 hari dari CREATED sampai DELIVERED
            eta_date = base_date + timedelta(days=3)
            
            if updated_at_azka > eta_date:
                return f"🛑 Delivered Late: {updated_at_azka.strftime('%d/%m/%Y %H:%M')} (ETA: {eta_date.strftime('%d/%m/%Y %H:%M')})"
            else:
                return f"✅ Delivered On-Time: {updated_at_azka.strftime('%d/%m/%Y %H:%M')} (ETA: {eta_date.strftime('%d/%m/%Y %H:%M')})"

        base_date = created_at_azka or now
        
        eta_map = {
            'CREATED': timedelta(days=2),
            'DRIVER_ASSIGNED': timedelta(days=2),
            'PICKUP': timedelta(days=1),
            'ARRIVED_AT_ORIGIN_HUB': timedelta(days=1),
            'IN_TRANSIT': timedelta(hours=12),
            'TRANSIT_HUB': timedelta(hours=6),
            'SORTING': timedelta(hours=6),
            'READY_FOR_DELIVERY': timedelta(hours=4)
        }
        
        eta_offset = eta_map.get(status_azka, timedelta(days=3))
        eta_date = base_date + eta_offset
        
        # Cek jika ETA sudah lewat
        if now > eta_date:
            return f"⏰ Terlambat: {eta_date.strftime('%d/%m/%Y %H:%M')}"
        
        return f"Est: {now.strftime('%d/%m/%Y %H:%M')} → {eta_date.strftime('%d/%m/%Y %H:%M')}"

    # ================= GROUP PER SHIPMENT + ESTIMASI =================
    shipment_logs_azka = {}

    for row in raw_logs_azka:
        sid = row['shipment_id_azka']

        if sid not in shipment_logs_azka:
            shipment_logs_azka[sid] = {
                "shipment_id_azka": sid,
                "tracking_number_azka": row['tracking_number_azka'],
                "status_azka": row['status_azka'],
                "shipment_created_at": row['shipment_created_at'],
                "delivered_time": row['delivered_time'],
                "estimated_delivery": calculate_eta(row['status_azka'], row['delivered_time'], row['shipment_created_at']),
                "logs": []
            }

        log_data = {
            "nama_aktor_azka": row['nama_aktor_azka'],
            "role_aktor_azka": row['role_aktor_azka'],
            "deskripsi_azka": row['deskripsi_azka'],
            "created_at_azka": row['created_at_azka']
        }

        # Anti double
        if log_data not in shipment_logs_azka[sid]["logs"]:
            shipment_logs_azka[sid]["logs"].append(log_data)

    shipment_logs_azka = list(shipment_logs_azka.values())
# ===================== POSISI KURIR TERKINI =====================
    cursor_azka.execute("""
        SELECT DISTINCT
            u.id_azka,
            u.username_azka,
            u.role_id_azka,
            r.nama_azka AS role_name_azka, 

            CASE 
                WHEN u.role_id_azka = 5 THEN 'DRIVER'
                WHEN u.role_id_azka = 3 THEN 'KURIR'
            END AS user_type,

            w.nama_azka AS warehouse_name_azka,
            w.address_azka,
            s.scan_type_azka,
            s.scan_time_azka,

            CASE
                WHEN s.scan_type_azka = 'OUT'
                    THEN 'DELIVERY'
                WHEN s.scan_type_azka = 'IN'
                    THEN 'WAREHOUSE'
                ELSE 'UNKNOWN'
            END AS delivery_status_azka

        FROM tbl_users_azka u

        -- ✅ JOIN ROLE
        LEFT JOIN tbl_roles_azka r
            ON u.role_id_azka = r.id_azka

        LEFT JOIN (
            -- ===== DRIVER SCAN TERAKHIR =====
            SELECT 
                ds.driver_id_azka AS user_id,
                ds.warehouse_id_azka,
                ds.scan_type_azka,
                ds.scan_time_azka
            FROM tbl_driver_scans_azka ds
            JOIN (
                SELECT driver_id_azka, MAX(scan_time_azka) last_scan
                FROM tbl_driver_scans_azka
                GROUP BY driver_id_azka
            ) x ON ds.driver_id_azka = x.driver_id_azka
            AND ds.scan_time_azka = x.last_scan

            UNION ALL

            -- ===== KURIR SCAN TERAKHIR =====
            SELECT 
                cs.courier_id_azka AS user_id,
                cs.warehouse_id_azka,
                cs.scan_type_azka,
                cs.scan_time_azka
            FROM tbl_courier_scans_azka cs
            JOIN (
                SELECT courier_id_azka, MAX(scan_time_azka) last_scan
                FROM tbl_courier_scans_azka
                GROUP BY courier_id_azka
            ) y ON cs.courier_id_azka = y.courier_id_azka
            AND cs.scan_time_azka = y.last_scan
        ) s ON u.id_azka = s.user_id

        LEFT JOIN tbl_warehouses_azka w
            ON s.warehouse_id_azka = w.id_azka

        WHERE u.role_id_azka IN (3,5)
        ORDER BY u.username_azka;
    """)

    courier_position_azka = cursor_azka.fetchall()
    # ===================== LOG SCAN KURIR (MONITORING) =====================
    cursor_azka.execute("""
        SELECT 
            u.username_azka,
            cs.scan_type_azka,
            w.nama_azka AS warehouse_name_azka,
            cs.scan_time_azka
        FROM tbl_courier_scans_azka cs
        JOIN tbl_users_azka u ON cs.courier_id_azka = u.id_azka
        LEFT JOIN tbl_warehouses_azka w ON cs.warehouse_id_azka = w.id_azka
        LEFT JOIN tbl_driver_scans_azka b ON b.driver_id_azka = u.id_azka
        ORDER BY cs.scan_time_azka DESC
        LIMIT 10
    """)
    courier_scan_logs_azka = cursor_azka.fetchall()
    # ===================== KURIR DI DALAM GUDANG =====================
    cursor_azka.execute("""
        SELECT COUNT(DISTINCT cs.courier_id_azka) AS total
        FROM tbl_courier_scans_azka cs
        JOIN (
            SELECT courier_id_azka, MAX(scan_time_azka) AS last_scan
            FROM tbl_courier_scans_azka
            GROUP BY courier_id_azka
        ) last_scan
        ON cs.courier_id_azka = last_scan.courier_id_azka
        AND cs.scan_time_azka = last_scan.last_scan
        WHERE cs.scan_type_azka = 'IN'
    """)
    courier_inside_azka = cursor_azka.fetchone()['total']

    # ===================== KURIR DI LUAR =====================
    cursor_azka.execute("""
        SELECT COUNT(DISTINCT cs.courier_id_azka) AS total
        FROM tbl_courier_scans_azka cs
        JOIN (
            SELECT courier_id_azka, MAX(scan_time_azka) AS last_scan
            FROM tbl_courier_scans_azka
            GROUP BY courier_id_azka
        ) last_scan
        ON cs.courier_id_azka = last_scan.courier_id_azka
        AND cs.scan_time_azka = last_scan.last_scan
        WHERE cs.scan_type_azka = 'OUT'
    """)
    courier_outside_azka = cursor_azka.fetchone()['total']

    conn_azka.close()

    return render_template(
    "admin_dashboard_azka.html",
    username_azka=session['username_azka'],
    **totals_azka,
    shipment_logs_azka=shipment_logs_azka,
    total_couriers_azka=total_couriers_azka,
    total_driver_azka=total_driver_azka,
    courier_inside_azka=courier_inside_azka,
    courier_outside_azka=courier_outside_azka,
    courier_scan_logs_azka=courier_scan_logs_azka,
    courier_position_azka=courier_position_azka,
)
@app.route('/laporan_azka')
def laporan_azka():

    if 'user_id_azka' not in session:
        return redirect(url_for('login_azka'))

    if session.get('role_id_azka') != 1:
        return "Forbidden", 403

    conn = get_db_connection_azka()
    cursor = conn.cursor(dictionary=True)

    # =============================
    # 1️⃣ STATUS SHIPMENT
    # =============================
    cursor.execute("""
        SELECT 
            status_azka,
            COUNT(*) AS total
        FROM tbl_shipment_azka
        GROUP BY status_azka
    """)
    shipment_status = cursor.fetchall()

    # =============================
    # 2️⃣ SHIPMENT PER GUDANG (TIDAK TERMASUK DELIVERED)
    # =============================
    cursor.execute("""
        SELECT 
            w.nama_azka,
            COUNT(s.id_azka) AS total
        FROM tbl_shipment_azka s
        JOIN tbl_warehouses_azka w 
            ON s.warehouse_id_azka = w.id_azka
        WHERE s.status_azka != 'DELIVERED'
        GROUP BY w.nama_azka
    """)
    shipment_per_warehouse = cursor.fetchall()

    # =============================
    # 3️⃣ AKTIVITAS KURIR (FIXED)
    # =============================
    cursor.execute("""
        SELECT 
            u.username_azka,
            COUNT(cs.id_azka) AS total_scan
        FROM tbl_users_azka u
        LEFT JOIN tbl_courier_scans_azka cs 
            ON u.id_azka = cs.courier_id_azka
        WHERE u.role_id_azka = 3
        GROUP BY u.username_azka
    """)
    courier_activity = cursor.fetchall()
    # =============================
    # 4️⃣ AKTIVITAS DRIVER
    # =============================
    cursor.execute("""
        SELECT 
            u.username_azka,
            COUNT(ds.id_azka) AS total_scan
        FROM tbl_users_azka u
        LEFT JOIN tbl_driver_scans_azka ds 
            ON u.id_azka = ds.driver_id_azka
        WHERE u.role_id_azka = 5
        GROUP BY u.username_azka
    """)
    driver_activity = cursor.fetchall()
    # =============================
    # 5️⃣ SHIPMENT PER KOTA TUJUAN
    # =============================
    cursor.execute("""
        SELECT 
            receiver_city_azka,
            COUNT(*) AS total
        FROM tbl_shipment_azka
        WHERE receiver_city_azka IS NOT NULL 
        AND receiver_city_azka != ''
        GROUP BY receiver_city_azka
    """)
    shipment_per_city = cursor.fetchall()
    # =============================
    # 6️⃣ TREN DELIVERED PER BULAN
    # =============================
    cursor.execute("""
        SELECT 
            DATE_FORMAT(updated_at_azka, '%Y-%m') AS bulan,
            COUNT(*) AS total
        FROM tbl_shipment_azka
        WHERE status_azka = 'DELIVERED'
        GROUP BY DATE_FORMAT(updated_at_azka, '%Y-%m')
        ORDER BY bulan ASC
    """)
    delivered_trend = cursor.fetchall()
    cursor.close()
    conn.close()

    return render_template(
        'laporan_azka.html',
        username_azka=session['username_azka'],
        shipment_status=shipment_status,
        shipment_per_warehouse=shipment_per_warehouse,
        courier_activity=courier_activity,
        driver_activity=driver_activity,
        shipment_per_city=shipment_per_city,   # tambahkan ini
        delivered_trend=delivered_trend
    )
@app.before_request
def update_last_activity():
    if 'user_id_azka' in session:
        conn = get_db_connection_azka()
        cursor = conn.cursor()
        cursor.execute("UPDATE tbl_users_azka SET last_activity = NOW() WHERE id_azka = %s", (session['user_id_azka'],))
        conn.commit()
        cursor.close()
        conn.close()

@app.route('/admin_users_azka')
def admin_users_azka():
    if 'user_id_azka' not in session or session.get('role_id_azka') != 1:
        flash("Akses ditolak!", "danger")
        return redirect(url_for('login_azka'))



    conn = get_db_connection_azka()
    cursor = conn.cursor(dictionary=True)

    # Ambil semua user
    cursor.execute("""
        SELECT u.id_azka, u.username_azka, u.email_azka,
            r.nama_azka, u.created_at_azka, u.is_active_azka,
            CASE 
                WHEN u.last_activity >= NOW() - INTERVAL 5 MINUTE THEN 1
                ELSE 0
            END AS status_online
        FROM tbl_users_azka u
        JOIN tbl_roles_azka r ON u.role_id_azka = r.id_azka
        ORDER BY u.created_at_azka DESC
    """)

    users = cursor.fetchall()

    cursor.execute("""
        SELECT id_azka, nama_azka 
        FROM tbl_roles_azka
    """)
    roles_azka = cursor.fetchall()

    
    cursor.execute("SELECT * FROM tbl_warehouses_azka")
    warehouses = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template(
        'admin_users_azka.html',
        users=users,
        roles_azka=roles_azka,
        warehouses=warehouses,   # ✅ WAJIB
        username_azka=session.get('username_azka')
    )
@app.route('/admin_users_add_azka', methods=['GET', 'POST'])
def admin_users_add_azka():
    if 'user_id_azka' not in session or session.get('role_id_azka') != 1:
        flash("Akses ditolak!", "danger")
        return redirect(url_for('login_azka'))

    conn = get_db_connection_azka()
    cursor = conn.cursor(dictionary=True)

    if request.method == 'POST':
        username_azka = request.form['username_azka']
        email_azka = request.form['email_azka']
        password_hash_azka = request.form['password_hash_azka']
        role_id_azka = request.form['role_id_azka']
        warehouse_id_azka = request.form.get('warehouse_id_azka')

        password_hash_azka = generate_password_hash(
            password_hash_azka,
            method='pbkdf2:sha256',
            salt_length=16
        )

        cursor.execute("SELECT nama_azka FROM tbl_roles_azka WHERE id_azka=%s", (role_id_azka,))
        role_data = cursor.fetchone()
        role = role_data['nama_azka'].lower() if role_data else None

        warehouse_id = None

        # ✅ hanya gudang & kurir pakai gudang
        if role in ['gudang', 'driver']:
            if not warehouse_id_azka:
                flash("Gudang wajib dipilih!", "danger")
                return redirect(url_for('admin_users_azka'))

            warehouse_id = int(warehouse_id_azka)

        # ✅ FIX placeholder
        cursor.execute("""
            INSERT INTO tbl_users_azka
            (username_azka, email_azka, password_hash_azka, role_id_azka, is_active_azka, warehouse_id_azka)
            VALUES (%s, %s, %s, %s, 1, %s)
        """, (
            username_azka,
            email_azka,
            password_hash_azka,
            role_id_azka,
            warehouse_id
        ))

        conn.commit()
        flash("User berhasil ditambahkan!", "success")

        return redirect(url_for('admin_users_azka'))

    return render_template(
        'admin_users_azka.html',
        username_azka=session.get('username_azka')
    )
@app.route('/admin_users_edit_azka/<int:id_azka>', methods=['POST'])
def admin_users_edit_azka(id_azka):
    if 'user_id_azka' not in session or session.get('role_id_azka') != 1:
        flash("Akses ditolak!", "danger")
        return redirect(url_for('login_azka'))

    username_azka = request.form['username_azka']
    email_azka = request.form['email_azka']
    role_id_azka = request.form['role_id_azka']
    is_active_azka = request.form['is_active_azka']

    conn = get_db_connection_azka()
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE tbl_users_azka
        SET username_azka=%s,
            email_azka=%s,
            role_id_azka=%s,
            is_active_azka=%s
        WHERE id_azka=%s
    """, (
        username_azka,
        email_azka,
        role_id_azka,
        is_active_azka,
        id_azka
    ))

    conn.commit()
    cursor.close()
    conn.close()

    flash("Data user berhasil diperbarui!", "success")
    return redirect(url_for('admin_users_azka'))
@app.route('/admin_users_reset_password_azka/<int:id_azka>', methods=['POST'])
def admin_users_reset_password_azka(id_azka):
    if 'user_id_azka' not in session or session.get('role_id_azka') != 1:
        flash("Akses ditolak!", "danger")
        return redirect(url_for('login_azka'))

    password_hash_azka = request.form['password_hash_azka']
    password_confirm_azka = request.form['password_confirm_azka']

    if password_hash_azka != password_confirm_azka:
        flash("Password tidak cocok!", "danger")
        return redirect(url_for('admin_users_azka'))

    password_hash_azka = generate_password_hash(
        password_hash_azka,
        method='pbkdf2:sha256',
        salt_length=16
    )

    conn = get_db_connection_azka()
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE tbl_users_azka
        SET password_hash_azka=%s
        WHERE id_azka=%s
    """, (password_hash_azka, id_azka))

    conn.commit()
    cursor.close()
    conn.close()

    flash("Password berhasil di-reset!", "success")
    return redirect(url_for('admin_users_azka'))
@app.route('/admin_users_delete_azka/<int:id_azka>', methods=['POST'])
def admin_users_delete_azka(id_azka):

    if 'user_id_azka' not in session or session.get('role_id_azka') != 1:
        flash("Akses ditolak!", "danger")
        return redirect(url_for('login_azka'))

    if session.get('user_id_azka') == id_azka:
        flash("Anda tidak dapat menghapus akun sendiri!", "warning")
        return redirect(url_for('admin_users_azka'))

    conn = get_db_connection_azka()
    cursor = conn.cursor()

    try:
        # 🔥 HAPUS DATA TERKAIT DULU
        cursor.execute("DELETE FROM tbl_activity_logs_azka WHERE user_id_azka = %s", (id_azka,))
        # 🔥 TERAKHIR: HAPUS USER
        cursor.execute("DELETE FROM tbl_users_azka WHERE id_azka = %s", (id_azka,))

        conn.commit()
        flash("User dan semua data terkait berhasil dihapus!", "success")

    except Exception as e:
        conn.rollback()
        flash(f"Terjadi error: {e}", "danger")

    finally:
        cursor.close()
        conn.close()

    return redirect(url_for('admin_users_azka'))

# ===========================
#   ACTIVITY LOGS PAGE
# ===========================
def insert_log_azka(user_id, action, description):
    try:
        conn = get_db_connection_azka()
        cursor = conn.cursor()

        query = """
            INSERT INTO tbl_activity_logs_azka 
            (user_id_azka, actions_azka, reference_azka)
            VALUES (%s, %s, %s)
        """

        cursor.execute(query, (user_id, action, description))
        conn.commit()
    except Exception as e:
        print("ERROR INSERT LOG:", e)
    finally:
        cursor.close()
        conn.close()

@app.route('/activity_logs_azka')
def activity_logs_azka():
    if 'user_id_azka' not in session:
        flash("Silakan login dulu!", "warning")
        return redirect(url_for('login_azka'))

    if session.get('role_id_azka') != 1:
        flash("Akses ditolak!", "danger")
        return redirect(url_for('dashboard_azka'))

    sys_page = request.args.get('sys_page', default=1, type=int)
    act_page = request.args.get('act_page', default=1, type=int)
    ship_page = request.args.get('ship_page', default=1, type=int)

    limit = 15

    sys_offset = (sys_page - 1) * limit
    act_offset = (act_page - 1) * limit
    ship_offset = (ship_page - 1) * limit

    conn = get_db_connection_azka()
    cursor = conn.cursor(dictionary=True)

    # ================= SYSTEM LOGS =================
    cursor.execute("""
        SELECT COUNT(*) AS total
        FROM tbl_activity_logs_azka
        WHERE actions_azka IN ('Login','Logout')
    """)
    sys_total = cursor.fetchone()['total']
    sys_pages = (sys_total + limit - 1) // limit

    cursor.execute("""
        SELECT l.*, u.username_azka, r.nama_azka
        FROM tbl_activity_logs_azka l
        INNER JOIN tbl_users_azka u ON l.user_id_azka = u.id_azka
        INNER JOIN tbl_roles_azka r ON u.role_id_azka = r.id_azka
        WHERE l.actions_azka IN ('Login','Logout')
        ORDER BY l.created_at_azka DESC
        LIMIT %s OFFSET %s
    """, (limit, sys_offset))
    system_logs = cursor.fetchall()


    # ================= ACTIVITY LOGS (NON SYSTEM) =================
    cursor.execute("""
        SELECT COUNT(*) AS total
        FROM tbl_activity_logs_azka
        WHERE actions_azka NOT IN ('Login','Logout')
        AND actions_azka NOT LIKE '%Shipment%'
    """)
    act_total = cursor.fetchone()['total']
    act_pages = (act_total + limit - 1) // limit

    cursor.execute("""
        SELECT l.*, u.username_azka, r.nama_azka
        FROM tbl_activity_logs_azka l
        INNER JOIN tbl_users_azka u ON l.user_id_azka = u.id_azka
        INNER JOIN tbl_roles_azka r ON u.role_id_azka = r.id_azka
        WHERE l.actions_azka NOT IN ('Login','Logout')
        AND l.actions_azka NOT LIKE '%Shipment%'
        ORDER BY l.created_at_azka DESC
        LIMIT %s OFFSET %s
    """, (limit, act_offset))
    activity_logs = cursor.fetchall()


    # ================= SHIPMENT LOGS =================
    # ================= SHIPMENT LOGS =================
    cursor.execute("""
        SELECT COUNT(*) AS total
        FROM tbl_activity_logs_azka
        WHERE shipment_id_azka IS NOT NULL
    """)
    ship_total = cursor.fetchone()['total']
    ship_pages = (ship_total + limit - 1) // limit

    cursor.execute("""
        SELECT 
            l.id_azka,
            l.actions_azka,
            l.reference_azka,
            l.created_at_azka,

            s.tracking_number_azka,
            s.status_azka,

            driver.username_azka AS driver_name,
            courier.username_azka AS courier_name

        FROM tbl_activity_logs_azka l

        LEFT JOIN tbl_shipment_azka s 
            ON l.shipment_id_azka = s.id_azka

        LEFT JOIN tbl_users_azka driver
            ON s.driver_id_azka = driver.id_azka

        LEFT JOIN tbl_users_azka courier
            ON s.courier_id_azka = courier.id_azka

        WHERE l.shipment_id_azka IS NOT NULL
        ORDER BY l.created_at_azka DESC
        LIMIT %s OFFSET %s
    """, (limit, ship_offset))

    shipment_logs = cursor.fetchall()
    conn.close()

    return render_template(
        "activity_logs_azka.html",
        username_azka=session['username_azka'],

        system_logs=system_logs,
        activity_logs=activity_logs,
        shipment_logs=shipment_logs,

        sys_page=sys_page,
        sys_pages=sys_pages,

        act_page=act_page,
        act_pages=act_pages,

        ship_page=ship_page,
        ship_pages=ship_pages
    )
# ===========================
#   DATA BARANG 
# ===========================
@app.route('/product_azka')
def product_azka():
    if 'user_id_azka' not in session:
        flash("Silakan login dulu!", "warning")
        return redirect(url_for('login_azka'))

    if session.get('role_id_azka') not in (1, 2):
        flash("Akses ditolak!", "danger")
        return redirect(url_for('dashboard_azka'))

    conn = get_db_connection_azka()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
    SELECT
            b.id_azka,
            b.tracking_number_azka,
            b.sender_name_azka,
            b.sender_address_azka,
            b.receiver_name_azka,
            b.receiver_address_azka,
            b.qr_code_data_azka,
            a.nama_barang_azka,
            a.berat_azka,
            a.qty_azka
        FROM
            tbl_products_azka a
        INNER JOIN tbl_shipment_azka b 
            ON a.shipment_id_azka = b.id_azka
    """)
    product_azka = cursor.fetchall()


    conn.close()

    return render_template(
        "product_azka.html",
                username_azka=session['username_azka'],
        product_azka=product_azka,

    )


@app.route('/gudang_azka')
def gudang_azka():
    if 'user_id_azka' not in session:
        flash("Silakan login dulu!", "warning")
        return redirect(url_for('login_azka'))

    if session.get('role_id_azka') != 1:
        flash("Akses ditolak!", "danger")
        return redirect(url_for('dashboard_azka'))

    conn = get_db_connection_azka()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT 
            id_azka,
            nama_azka,
            address_azka
        FROM tbl_warehouses_azka
    """)
    gudang_azka = cursor.fetchall()

    conn.close()

    return render_template(
        "gudang_azka.html",
        username_azka=session['username_azka'],
        gudang_azka=gudang_azka
    )
@app.route('/qr_gudang_azka/<int:warehouse_id>')
def qr_gudang_azka(warehouse_id):
    conn = get_db_connection_azka()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT id_azka, nama_azka, qr_code_data_azka
        FROM tbl_warehouses_azka
        WHERE id_azka = %s
    """, (warehouse_id,))
    gudang_azka = cursor.fetchone()
    conn.close()

    if not gudang_azka:
        return "Gudang tidak ditemukan", 404

    # 🧼 nama file aman
    gudang_name = safe_filename(gudang_azka['nama_azka'])

    # 📁 folder
    base_dir = os.path.join(
        current_app.root_path,
        'static',
        'qr_gudang_azka',
        f'gudang_{warehouse_id}'
    )
    os.makedirs(base_dir, exist_ok=True)

    # 🖼️ file path pakai nama gudang
    qr_path = os.path.join(base_dir, f'{gudang_name}.png')

    # ⚙️ generate QR jika belum ada
    if not os.path.exists(qr_path):
        qr = qrcode.make(gudang_azka['qr_code_data_azka'])
        qr.save(qr_path)

    return send_file(qr_path, mimetype='image/png')
@app.route('/gudang_add_azka', methods=['POST'])
def gudang_add_azka():

    if 'user_id_azka' not in session:
        flash("Silakan login dulu!", "warning")
        return redirect(url_for('login_azka'))

    nama_azka = request.form['nama_azka']
    address_azka = request.form['address_azka']

    # 🌍 Geocoding alamat gudang
    geo = get_lat_lng_city_from_address(address_azka)

    lat = geo["lat"]
    lng = geo["lng"]
    city = geo["city"]

    if lat is None or lng is None:
        flash(
            "❌ Alamat gudang tidak ditemukan di peta. Gunakan alamat lebih lengkap.",
            "warning"
        )
        return redirect(url_for('gudang_azka'))

    conn = get_db_connection_azka()
    cursor = conn.cursor()

    try:
        conn.start_transaction()

        # INSERT GUDANG
        cursor.execute("""
            INSERT INTO tbl_warehouses_azka
            (nama_azka, address_azka, latitude_azka, longitude_azka)
            VALUES (%s, %s, %s, %s)
        """, (nama_azka, address_azka, lat, lng))

        id_azka = cursor.lastrowid
        qr_data_azka = f"GUDANG|{id_azka}"

        # UPDATE QR
        cursor.execute("""
            UPDATE tbl_warehouses_azka
            SET qr_code_data_azka = %s
            WHERE id_azka = %s
        """, (qr_data_azka, id_azka))

        conn.commit()

        insert_log_azka(
            session['user_id_azka'],
            "Tambah Gudang",
            f"Gudang {nama_azka} ditambahkan di kota {city}"
        )

        flash("Gudang berhasil ditambahkan + lokasi otomatis 📍", "success")

    except Exception as e:
        conn.rollback()
        flash("Terjadi kesalahan saat menambahkan gudang", "danger")
        print("ERROR:", e)

    finally:
        conn.close()

    return redirect(url_for('gudang_azka'))

@app.route('/gudang_edit_azka/<int:id_azka>', methods=['POST'])
def gudang_edit_azka(id_azka):

    nama_azka = request.form['nama_azka']
    address_azka = request.form['address_azka']

    conn = get_db_connection_azka()
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE tbl_warehouses_azka
        SET nama_azka=%s,
            address_azka=%s
        WHERE id_azka=%s
    """, (nama_azka, address_azka,id_azka))

    conn.commit()
    conn.close()

    flash("gudang berhasil diupdate!", "success")
    return redirect('/gudang_azka')

@app.route('/qr_paket_azka/<tracking>')
def qr_paket_azka(tracking):
    conn = get_db_connection_azka()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT qr_token_azka
        FROM tbl_shipment_azka
        WHERE tracking_number_azka=%s
    """, (tracking,))
    s = cursor.fetchone()
    conn.close()

    if not s:
        return "Paket tidak ditemukan", 404

    qr_data = f"PAKET|{s['qr_token_azka']}"

    qr = qrcode.make(qr_data)
    img = BytesIO()
    qr.save(img, 'PNG')
    img.seek(0)

    return send_file(img, mimetype='image/png')
@app.route('/shipment_azka')
def shipment_azka():
    if 'user_id_azka' not in session:
        flash("Silakan login dulu!", "warning")
        return redirect(url_for('login_azka'))

    conn = get_db_connection_azka()
    cursor = conn.cursor(dictionary=True)

    # =========================
    # 📦 DATA SHIPMENT
    # =========================
    cursor.execute("""
        SELECT
            s.id_azka,
            s.warehouse_id_azka,
            s.tracking_number_azka,
            s.sender_name_azka,
            s.sender_address_azka,
            s.receiver_name_azka,
            s.receiver_address_azka,
            s.status_azka,
            s.created_at_azka,
            s.destination_lat,
            s.destination_lng,
            s.origin_lat,
            s.origin_lng,
            s.last_lat,
            s.last_lng,
            s.current_warehouse_id_azka,
            s.qr_code_data_azka,
            u.username_azka AS courier,
            s.driver_id_azka,
            w.nama_azka AS origin_name,
            w.address_azka AS origin_address
        FROM tbl_shipment_azka s
        LEFT JOIN tbl_users_azka u
            ON s.courier_id_azka = u.id_azka
        LEFT JOIN tbl_warehouses_azka w
            ON s.warehouse_id_azka = w.id_azka
        ORDER BY s.created_at_azka DESC
        LIMIT 50
    """)
    shipments = cursor.fetchall()

    # =========================
    # 🏭 SEMUA HUB
    # =========================
    cursor.execute("""
        SELECT id_azka, nama_azka, address_azka, latitude_azka, longitude_azka
        FROM tbl_warehouses_azka
    """)
    all_hubs = cursor.fetchall()

    # =========================
    # 📏 HAVERSINE
    # =========================
    def haversine(lat1, lon1, lat2, lon2):
        from math import radians, cos, sin, asin, sqrt
        R = 6371
        dlat = radians(lat2 - lat1)
        dlon = radians(lon2 - lon1)
        a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
        return 2 * R * asin(sqrt(a))

    # =========================
    # ✅ VALIDASI KOORDINAT
    # =========================
    def is_valid_coord(lat, lng):
        try:
            return lat is not None and lng is not None and abs(float(lat)) > 0.1 and abs(float(lng)) > 0.1
        except:
            return False

    # =========================
    # 🎯 HUB TERDEKAT
    # =========================
    def get_nearest(point, hubs, exclude=set()):
        best = None
        best_dist = float('inf')

        for h in hubs:
            if not h['latitude_azka'] or not h['longitude_azka']:
                continue

            lat = float(h['latitude_azka'])
            lng = float(h['longitude_azka'])

            key = (round(lat, 4), round(lng, 4))
            if key in exclude:
                continue

            d = haversine(point[0], point[1], lat, lng)

            if d < best_dist:
                best_dist = d
                best = {
                    "lat": lat,
                    "lng": lng,
                    "name": h['nama_azka'],
                    "distance": d
                }

        return best

    # =========================
    # 🚀 NEXT HUB (SMART)
    # =========================
    def get_next_hub(current, destination, hubs, visited):
        best = None
        best_score = float('inf')

        for h in hubs:
            if not h['latitude_azka'] or not h['longitude_azka']:
                continue

            lat = float(h['latitude_azka'])
            lng = float(h['longitude_azka'])

            key = (round(lat, 4), round(lng, 4))
            if key in visited:
                continue

            d_current = haversine(current[0], current[1], lat, lng)
            d_dest = haversine(lat, lng, destination[0], destination[1])
            d_now = haversine(current[0], current[1], destination[0], destination[1])

            # jangan menjauh dari tujuan
            if d_dest > d_now:
                continue

            # hindari lompat terlalu jauh
            if d_current > 300:
                continue

            # hindari stuck di titik yg sama
            if d_current < 5:
                continue

            score = (d_current * 0.4) + (d_dest * 0.6)

            if score < best_score:
                best_score = score
                best = {
                    "lat": lat,
                    "lng": lng,
                    "name": h['nama_azka']
                }

        return best

    # =========================
    # 🔁 BUILD ROUTES
    # =========================
    for s in shipments:

        # =========================
        # 🔥 ORIGIN = WAREHOUSE
        # =========================
        origin = None
        for hub in all_hubs:
            if hub['id_azka'] == s['warehouse_id_azka']:
                origin = (float(hub['latitude_azka']), float(hub['longitude_azka']))
                break

        # fallback origin
        if not origin and is_valid_coord(s['origin_lat'], s['origin_lng']):
            origin = (float(s['origin_lat']), float(s['origin_lng']))

        # =========================
        # 🔥 DESTINATION FIX
        # =========================
        if not is_valid_coord(s['destination_lat'], s['destination_lng']):
            if s['receiver_address_azka']:
                geo = get_lat_lng_city_from_address(s['receiver_address_azka'] + ", Indonesia")
                if geo:
                    s['destination_lat'] = geo.get('lat')
                    s['destination_lng'] = geo.get('lng')

                    cursor.execute("""
                        UPDATE tbl_shipment_azka
                        SET destination_lat=%s, destination_lng=%s
                        WHERE id_azka=%s
                    """, (s['destination_lat'], s['destination_lng'], s['id_azka']))
                    conn.commit()

        if not origin or not is_valid_coord(s['destination_lat'], s['destination_lng']):
            s['routes'] = []
            s['truck_position'] = None
            continue

        destination = (float(s['destination_lat']), float(s['destination_lng']))
        routes = []
        visited = set()

        # =========================
        # 🚚 LAST DRIVER SCAN
        # =========================
        last_scan = None
        if s['driver_id_azka']:
            cursor.execute("""
                SELECT
                    ds.latitude_azka,
                    ds.longitude_azka,
                    ds.scan_type_azka,
                    ds.scan_time_azka,
                    ds.warehouse_id_azka,
                    w.nama_azka AS hub_name
                FROM tbl_driver_scans_azka ds
                LEFT JOIN tbl_warehouses_azka w
                    ON ds.warehouse_id_azka = w.id_azka
                WHERE ds.driver_id_azka = %s
                ORDER BY ds.scan_time_azka DESC
                LIMIT 1
            """, (s['driver_id_azka'],))
            last_scan = cursor.fetchone()

        # =========================
        # ORIGIN
        # =========================
        routes.append({
            "lat": origin[0],
            "lng": origin[1],
            "name": s['origin_name'] or "Origin",
            "type": "ORIGIN"
        })

        current = origin

        # =========================
        # 🔁 MULTI HUB
        # =========================
        for _ in range(10):
            next_hub = get_next_hub(current, destination, all_hubs, visited)

            if not next_hub:
                break

            key = (round(next_hub['lat'], 4), round(next_hub['lng'], 4))
            visited.add(key)

            routes.append({
                "lat": next_hub['lat'],
                "lng": next_hub['lng'],
                "name": next_hub['name'],
                "type": "HUB"
            })

            current = (next_hub['lat'], next_hub['lng'])

            if haversine(current[0], current[1], destination[0], destination[1]) < 50:
                break

        # =========================
        # LAST HUB
        # =========================
        last_hub = get_nearest(destination, all_hubs, visited)

        if last_hub:
            routes.append({
                "lat": last_hub['lat'],
                "lng": last_hub['lng'],
                "name": last_hub['name'],
                "type": "HUB_LAST"
            })

        # =========================
        # DESTINATION
        # =========================
        routes.append({
            "lat": destination[0],
            "lng": destination[1],
            "name": s['receiver_name_azka'],
            "type": "DESTINATION"
        })

        s['routes'] = routes

        # =========================
        # 🚚 TRUCK POSITION (REALTIME FIX)
        # =========================
        # =========================
        # 🚚 TRUCK POSITION (STRICT DELIVERY ONLY)
        # =========================

        if s['status_azka'] in ['ON_DELIVERY', 'OUT_FOR_DELIVERY']:

            if last_scan and is_valid_coord(last_scan['latitude_azka'], last_scan['longitude_azka']):
                # 🔥 posisi realtime driver
                s['truck_position'] = {
                    "lat": float(last_scan['latitude_azka']),
                    "lng": float(last_scan['longitude_azka']),
                    "name": last_scan['hub_name'] or "On Delivery"
                }

            elif is_valid_coord(s['last_lat'], s['last_lng']):
                # 🔥 fallback gps terakhir
                s['truck_position'] = {
                    "lat": float(s['last_lat']),
                    "lng": float(s['last_lng']),
                    "name": "Last Known Position"
                }

            else:
                # 🔥 fallback minimal → tampil di hub terakhir
                s['truck_position'] = {
                    "lat": origin[0],
                    "lng": origin[1],
                    "name": s['origin_name'] or "On Delivery"
                }

        else:
            # ❌ SEMUA STATUS SELAIN DELIVERY → TIDAK ADA TRUCK
            s['truck_position'] = None
    # =========================
    # 📦 DROPDOWN
    # =========================
    cursor.execute("""
        SELECT id_azka, nama_azka, address_azka, latitude_azka, longitude_azka
        FROM tbl_warehouses_azka
        ORDER BY nama_azka ASC
    """)
    warehouses_azka = cursor.fetchall()

    conn.close()

    return render_template(
        'shipment_azka.html',
        data_shipment_azka=shipments,
        warehouses_azka=warehouses_azka,
        username_azka=session['username_azka']
    )
@app.route('/shipment_add_azka', methods=['POST'])
def shipment_add_azka():
    tracking_number = f"AE-{int(time.time())}-{random.randint(100,999)}"

    warehouse_id = request.form['warehouse_id_azka']
    sender_name = request.form['sender_name_azka']
    sender_address = request.form['sender_address_azka']
    receiver_name = request.form['receiver_name_azka']
    receiver_address = request.form['receiver_address_azka']
    nama_barang = request.form['nama_barang_azka']
    berat = request.form['berat_azka']
    qty = request.form['qty_azka']

    conn = get_db_connection_azka()
    cursor = conn.cursor(dictionary=True)

    try:
        conn.start_transaction()

        # =============================
        # ORIGIN WAREHOUSE
        # =============================
        cursor.execute("""
            SELECT id_azka, nama_azka, latitude_azka, longitude_azka
            FROM tbl_warehouses_azka
            WHERE id_azka = %s
        """, (warehouse_id,))
        wh = cursor.fetchone()

        if not wh:
            raise Exception("Gudang asal tidak ditemukan")

        origin_wh_id = wh['id_azka']
        origin_wh_name = wh['nama_azka']
        origin_lat = float(wh['latitude_azka'])
        origin_lng = float(wh['longitude_azka'])

        # =============================
        # GEOCODE SENDER
        # =============================
        geo_sender = get_lat_lng_city_from_address(sender_address)

        if not geo_sender or geo_sender.get("lat") is None or geo_sender.get("lng") is None:
            raise Exception("Gagal membaca alamat pengirim. Pastikan alamat pengirim lengkap.")

        sender_lat = float(geo_sender["lat"])
        sender_lng = float(geo_sender["lng"])
        sender_city = geo_sender.get("city", "UNKNOWN")

        # alamat asli user (JANGAN ditimpa hasil nominatim)
        sender_address_full = normalize_address_readable(sender_address)

        # optional debug
        sender_geocode_label = geo_sender.get("geocode_label")

        # =============================
        # GEOCODE RECEIVER
        # =============================
        geo_dest = get_lat_lng_city_from_address(receiver_address)

        if not geo_dest or geo_dest.get("lat") is None or geo_dest.get("lng") is None:
            raise Exception("Gagal membaca alamat penerima. Pastikan alamat penerima lengkap.")

        dest_lat = float(geo_dest["lat"])
        dest_lng = float(geo_dest["lng"])
        dest_city = geo_dest.get("city", "UNKNOWN")

        # alamat asli user (JANGAN ditimpa hasil nominatim)
        receiver_address_full = normalize_address_readable(receiver_address)

        # optional debug
        receiver_geocode_label = geo_dest.get("geocode_label")

        # =============================
        # CARI GUDANG TUJUAN TERDEKAT
        # =============================
        cursor.execute("""
            SELECT id_azka, nama_azka, latitude_azka, longitude_azka
            FROM tbl_warehouses_azka
            WHERE latitude_azka IS NOT NULL
              AND longitude_azka IS NOT NULL
        """)
        warehouses = cursor.fetchall()

        nearest_wh = None
        min_dist = 999999

        for w in warehouses:
            try:
                w_lat = float(w['latitude_azka'])
                w_lng = float(w['longitude_azka'])

                dist = haversine(dest_lat, dest_lng, w_lat, w_lng)

                if dist < min_dist:
                    min_dist = dist
                    nearest_wh = w
            except Exception:
                continue

        if not nearest_wh:
            raise Exception("Gudang tujuan terdekat tidak ditemukan")

        destination_wh_id = nearest_wh['id_azka']
        destination_wh_name = nearest_wh['nama_azka']
        destination_wh_lat = float(nearest_wh['latitude_azka'])
        destination_wh_lng = float(nearest_wh['longitude_azka'])

        # =============================
        # INSERT SHIPMENT
        # =============================
        cursor.execute("""
            INSERT INTO tbl_shipment_azka (
                tracking_number_azka,
                sender_name_azka,
                sender_address_azka,
                sender_city_azka,
                sender_lat,
                sender_lng,
                receiver_name_azka,
                receiver_address_azka,
                receiver_city_azka,
                warehouse_id_azka,
                destination_warehouse_id_azka,
                current_warehouse_id_azka,
                origin_lat,
                origin_lng,
                destination_lat,
                destination_lng,
                last_lat,
                last_lng,
                status_azka
            ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'CREATED')
        """, (
            tracking_number,
            sender_name,
            sender_address_full,   # simpan alamat asli user
            sender_city,
            sender_lat,
            sender_lng,
            receiver_name,
            receiver_address_full, # simpan alamat asli user
            dest_city,
            origin_wh_id,
            destination_wh_id,
            origin_wh_id,
            origin_lat,
            origin_lng,
            dest_lat,
            dest_lng,
            origin_lat,
            origin_lng
        ))

        shipment_id = cursor.lastrowid

        # =============================
        # INSERT ROUTE
        # =============================
        routes = [
            (shipment_id, sender_city, sender_lat, sender_lng, "SENDER"),
            (shipment_id, origin_wh_name, origin_lat, origin_lng, "ORIGIN"),
            (shipment_id, destination_wh_name, destination_wh_lat, destination_wh_lng, "DESTINATION"),
            (shipment_id, dest_city, dest_lat, dest_lng, "RECEIVER")
        ]

        cursor.executemany("""
            INSERT INTO tbl_shipment_route_azka
            (shipment_id_azka, city_azka, lat_azka, lng_azka, status_azka)
            VALUES (%s,%s,%s,%s,%s)
        """, routes)

        # =============================
        # QR CODE
        # =============================
        qr_data = f"PAKET|{shipment_id}|{tracking_number}"

        cursor.execute("""
            UPDATE tbl_shipment_azka
            SET qr_code_data_azka = %s
            WHERE id_azka = %s
        """, (qr_data, shipment_id))

        qr_folder = "static/qr_paket"
        os.makedirs(qr_folder, exist_ok=True)

        qr_img = qrcode.make(qr_data)
        qr_path = f"{qr_folder}/{tracking_number}.png"
        qr_img.save(qr_path)

        # =============================
        # INSERT PRODUCT
        # =============================
        cursor.execute("""
            INSERT INTO tbl_products_azka
            (shipment_id_azka, nama_barang_azka, berat_azka, qty_azka)
            VALUES (%s,%s,%s,%s)
        """, (
            shipment_id,
            nama_barang,
            berat,
            qty
        ))

        # =============================
        # ACTIVITY LOG
        # =============================
        cursor.execute("""
            INSERT INTO tbl_activity_logs_azka
            (user_id_azka, actions_azka, created_at_azka)
            VALUES (%s,%s,NOW())
        """, (
            session['user_id_azka'],
            f"📦 Shipment dibuat {tracking_number} dari {origin_wh_name} ke {destination_wh_name}"
        ))

        conn.commit()
        flash("Shipment AUTO ROUTING berhasil dibuat 🚚🔥", "success")

    except Exception as e:
        conn.rollback()
        print("ERROR shipment_add_azka:", e)
        flash(str(e), "danger")

    finally:
        cursor.close()
        conn.close()

    return redirect(url_for('shipment_azka'))
@app.route('/shipment_delete_azka/<int:shipment_id>', methods=['POST'])
def shipment_delete_azka(shipment_id):

    if 'user_id_azka' not in session:
        return "Unauthorized", 401

    if session.get('role_id_azka') != 1:
        return "Forbidden", 403

    conn = get_db_connection_azka()
    cursor = conn.cursor(dictionary=True)

    try:
        conn.start_transaction()

        # 🔒 LOCK DATA
        cursor.execute("""
            SELECT status_azka, tracking_number_azka
            FROM tbl_shipment_azka
            WHERE id_azka = %s
            FOR UPDATE
        """, (shipment_id,))
        shipment = cursor.fetchone()

        if not shipment:
            raise Exception("Shipment tidak ditemukan ❌")

        forbidden_status = [
            'DRIVER_ASSIGNED',
            'PICKUP',
            'ARRIVED_AT_ORIGIN_HUB',
            'IN_TRANSIT',
            'SORTING',
            'OUT_FOR_DELIVERY',
            'ON_THE_WAY'
        ]

        if shipment['status_azka'] in forbidden_status:
            raise Exception("Shipment sudah diproses, tidak bisa dihapus ❌")

        # =============================
        # LOG DULU (SEBELUM DELETE)
        # =============================
        cursor.execute("""
            INSERT INTO tbl_activity_logs_azka
            (user_id_azka, shipment_id_azka, actions_azka, reference_azka, created_at_azka)
            VALUES (%s,%s,%s,%s,NOW())
        """, (
            session['user_id_azka'],
            shipment_id,
            "DELETE_SHIPMENT",
            shipment['tracking_number_azka']
        ))

        # =============================
        # HAPUS FILE QR
        # =============================
        qr_path = f"static/qr_paket/{shipment['tracking_number_azka']}.png"
        if os.path.exists(qr_path):
            os.remove(qr_path)

        # =============================
        # HAPUS SHIPMENT (CASCADE)
        # =============================
        cursor.execute("""
            DELETE FROM tbl_shipment_azka 
            WHERE id_azka=%s
        """, (shipment_id,))

        conn.commit()
        flash("Shipment berhasil dihapus 🗑️", "success")

    except Exception as e:
        conn.rollback()
        flash(str(e), "danger")

    finally:
        conn.close()

    return redirect(url_for('shipment_azka'))
@app.route('/admin_scan_driver_assignment_azka', methods=['POST'])
def admin_scan_driver_assignment_azka():

    if 'user_id_azka' not in session:
        return jsonify({"message": "Unauthorized"}), 401

    if session.get('role_id_azka') != 1:
        return jsonify({"message": "Forbidden"}), 403

    shipment_id = request.form.get('shipment_id')
    driver_qr = request.form.get('driver_qr')

    if not shipment_id or not driver_qr:
        return jsonify({"message": "Data tidak lengkap"}), 400

    conn = get_db_connection_azka()
    cursor = conn.cursor(dictionary=True)

    try:
        conn.start_transaction()

        # ================= PARSE QR =================
        if "SOPIR|" in driver_qr:
            driver_id = driver_qr.split("|")[1]
        else:
            driver_id = driver_qr.strip()

        # ================= LOCK DRIVER =================
        cursor.execute("""
            SELECT id_azka, username_azka
            FROM tbl_users_azka
            WHERE id_azka = %s
            AND role_id_azka = 5
            FOR UPDATE
        """, (driver_id,))
        driver = cursor.fetchone()

        if not driver:
            conn.rollback()
            return jsonify({"message": "Driver tidak ditemukan"}), 404

        # ================= LOCK SHIPMENT =================
        cursor.execute("""
            SELECT id_azka, tracking_number_azka, status_azka, warehouse_id_azka
            FROM tbl_shipment_azka
            WHERE id_azka = %s
            FOR UPDATE
        """, (shipment_id,))
        shipment = cursor.fetchone()

        if not shipment:
            conn.rollback()
            return jsonify({"message": "Shipment tidak ditemukan"}), 404

        if shipment['status_azka'] != 'CREATED':
            conn.rollback()
            return jsonify({
                "message": "Shipment sudah diproses, tidak bisa assign driver"
            }), 400

        # ================= CEK DRIVER AKTIF =================
        cursor.execute("""
            SELECT s.warehouse_id_azka, w.nama_azka
            FROM tbl_shipment_azka s
            LEFT JOIN tbl_warehouses_azka w
                ON s.warehouse_id_azka = w.id_azka
            WHERE s.driver_id_azka = %s
            AND s.status_azka NOT IN ('DELIVERED', 'CANCELLED')
            LIMIT 1
        """, (driver['id_azka'],))
        active_shipment = cursor.fetchone()

        # ================= VALIDASI GUDANG =================
        if active_shipment:
            if active_shipment['warehouse_id_azka'] != shipment['warehouse_id_azka']:
                conn.rollback()
                return jsonify({
                    "message": f"Driver sedang aktif di gudang {active_shipment['nama_azka']}, tidak bisa assign ke gudang berbeda"
                }), 400

        # ================= ASSIGN DRIVER =================
        cursor.execute("""
            UPDATE tbl_shipment_azka
            SET driver_id_azka = %s,
                status_azka = 'DRIVER_ASSIGNED'
            WHERE id_azka = %s
        """, (driver['id_azka'], shipment_id))

        # ================= LOG =================
        cursor.execute("""
            INSERT INTO tbl_activity_logs_azka
            (user_id_azka, shipment_id_azka, actions_azka, created_at_azka)
            VALUES (%s,%s,%s,NOW())
        """, (
            session['user_id_azka'],
            shipment_id,
            f"Driver {driver['username_azka']} assigned ke paket {shipment['tracking_number_azka']}"
        ))

        conn.commit()

        return jsonify({
            "message": f"Driver {driver['username_azka']} berhasil ditugaskan"
        })

    except Exception as e:
        conn.rollback()
        return jsonify({"message": str(e)}), 500

    finally:
        cursor.close()
        conn.close()
# ===========================
#   GUDANG DASHBOARD
# ===========================
from collections import defaultdict
from flask import session, flash, redirect, url_for, render_template

@app.route('/gudang_dashboard_azka')
def gudang_dashboard_azka():
    if 'user_id_azka' not in session:
        flash("Silakan login dulu!", "warning")
        return redirect(url_for('login_azka'))

    if session.get('role_id_azka') not in (1, 2):
        flash("Akses ditolak!", "danger")
        return redirect(url_for('dashboard_azka'))

    conn = get_db_connection_azka()
    cursor = conn.cursor(dictionary=True)

    user_id = session['user_id_azka']

    # ================= AMBIL WAREHOUSE USER =================
    cursor.execute("""
        SELECT warehouse_id_azka
        FROM tbl_users_azka
        WHERE id_azka = %s
    """, (user_id,))
    user_data = cursor.fetchone()

    if not user_data:
        conn.close()
        flash("User tidak memiliki gudang!", "danger")
        return redirect(url_for('dashboard_azka'))

    warehouse_id = user_data['warehouse_id_azka']

    # ================= SHIPMENT SORTING =================
    cursor.execute("""
        SELECT
            tracking_number_azka,
            receiver_name_azka,
            receiver_address_azka,
            receiver_city_azka,
            status_azka,
            updated_at_azka
        FROM tbl_shipment_azka
        WHERE status_azka = 'SORTING'
        AND current_warehouse_id_azka = %s
        ORDER BY receiver_city_azka ASC, updated_at_azka DESC
    """, (warehouse_id,))
    rows = cursor.fetchall()

    # ================= SEMUA BARANG =================
    cursor.execute("""
        SELECT
            s.tracking_number_azka,
            p.nama_barang_azka AS item_name_azka,
            s.receiver_name_azka,
            s.receiver_address_azka,
            s.receiver_city_azka,
            s.status_azka,
            s.updated_at_azka
        FROM tbl_shipment_azka s
        LEFT JOIN tbl_products_azka p 
            ON s.id_azka = p.shipment_id_azka
        WHERE s.status_azka IN (
            'ARRIVED_AT_ORIGIN_HUB',
            'ARRIVED_AT_DEST_HUB',
            'SORTING',
            'TRANSIT_HUB'
        )
        AND s.current_warehouse_id_azka = %s
        ORDER BY s.updated_at_azka DESC
    """, (warehouse_id,))
    semua_barang = cursor.fetchall()

    # ================= GROUP BY KOTA =================
    data_per_kota = defaultdict(list)
    for r in rows:
        kota = r['receiver_city_azka'] or 'TIDAK DIKETAHUI'
        data_per_kota[kota].append(r)

    # ================= SHIPMENT SCAN =================
    cursor.execute("""
        SELECT id_azka, tracking_number_azka, status_azka
        FROM tbl_shipment_azka
        WHERE status_azka IN ('TRANSIT_HUB', 'ARRIVED_AT_DEST_HUB')
        AND current_warehouse_id_azka = %s
    """, (warehouse_id,))
    shipment_scan_list_azka = cursor.fetchall()

    conn.close()

    return render_template(
        'gudang_dashboard_azka.html',
        username_azka=session['username_azka'],
        data_per_kota=data_per_kota,
        shipment_scan_list_azka=shipment_scan_list_azka,
        semua_barang=semua_barang
    )
@app.route('/scan_driver_hub_azka', methods=['POST'])
def scan_driver_hub_azka():

    if 'user_id_azka' not in session:
        return jsonify({"status": "danger", "message": "Unauthorized"}), 401

    data = request.get_json()
    qr_driver = data.get('qr_driver')
    qr_paket = data.get('qr_paket')

    if not qr_driver or not qr_paket:
        return jsonify({"status": "danger", "message": "QR tidak lengkap"})

    try:
        # ===== PARSE DRIVER =====
        driver_parts = qr_driver.split("|")
        if driver_parts[0] != "DRIVER":
            raise ValueError("QR driver tidak valid")

        driver_id = int(driver_parts[1])

        # ===== PARSE PAKET =====
        paket_parts = qr_paket.split("|")
        if paket_parts[0] != "PAKET":
            raise ValueError("QR paket tidak valid")

        shipment_id = int(paket_parts[1])
        tracking = paket_parts[2]

    except:
        return jsonify({"status": "danger", "message": "Format QR salah"})

    conn = get_db_connection_azka()
    cursor = conn.cursor(dictionary=True)

    # cek paket
    cursor.execute("""
        SELECT status_azka
        FROM tbl_shipment_azka
        WHERE id_azka=%s
    """, (shipment_id,))
    shipment = cursor.fetchone()

    if not shipment:
        conn.close()
        return jsonify({"status": "danger", "message": "Paket tidak ditemukan"})

    if shipment['status_azka'] != 'WAITING_DRIVER':
        conn.close()
        return jsonify({
            "status": "warning",
            "message": "Paket belum siap dikirim"
        })

    # update ke transit antar gudang
    cursor.execute("""
        UPDATE tbl_shipment_azka
        SET status_azka='IN_TRANSIT'
        WHERE id_azka=%s
    """, (shipment_id,))

    cursor.execute("""
        INSERT INTO tbl_activity_logs_azka
        (user_id_azka, actions_azka, created_at_azka)
        VALUES (%s,%s,NOW())
    """, (
        session['user_id_azka'],
        f"🚛 Paket {tracking} dibawa driver ke gudang berikutnya"
    ))

    conn.commit()
    conn.close()

    return jsonify({
        "status": "success",
        "message": f"🚛 Paket {tracking} dikirim ke gudang berikutnya"
    })
@app.route('/scan_kurir_ready_delivery_azka', methods=['POST'])
def scan_kurir_ready_delivery_azka():

    if 'user_id_azka' not in session:
        return jsonify({"status": "danger", "message": "Unauthorized"}), 401

    if session.get('role_id_azka') not in (1, 2):
        return jsonify({"status": "danger", "message": "Forbidden"}), 403

    data = request.get_json()
    qr_kurir = data.get('qr_kurir')

    if not qr_kurir:
        return jsonify({"status": "danger", "message": "QR kurir wajib"}), 400

    try:
        kurir_id = int(qr_kurir.split("|")[1])
    except:
        return jsonify({"status": "danger", "message": "QR tidak valid"}), 400

    conn = get_db_connection_azka()
    cursor = conn.cursor(dictionary=True)

    try:
        conn.start_transaction()

        # ================= VALIDASI KURIR =================
        cursor.execute("""
            SELECT id_azka FROM tbl_users_azka
            WHERE id_azka=%s AND role_id_azka=3
        """, (kurir_id,))
        if not cursor.fetchone():
            conn.rollback()
            return jsonify({"status": "danger", "message": "Kurir tidak valid"})

        # ================= AMBIL WAREHOUSE =================
        cursor.execute("""
            SELECT warehouse_id_azka
            FROM tbl_users_azka
            WHERE id_azka=%s
        """, (session['user_id_azka'],))
        warehouse = cursor.fetchone()

        warehouse_id = warehouse['warehouse_id_azka']

        # ================= AMBIL SEMUA PAKET SORTING =================
        cursor.execute("""
            SELECT id_azka, tracking_number_azka
            FROM tbl_shipment_azka
            WHERE status_azka='SORTING'
            AND current_warehouse_id_azka=%s
            LIMIT 20
            FOR UPDATE
        """, (warehouse_id,))

        shipments = cursor.fetchall()

        if not shipments:
            conn.rollback()
            return jsonify({
                "status": "danger",
                "message": "Tidak ada paket siap kirim"
            })

        shipment_ids = [s['id_azka'] for s in shipments]

        # ================= UPDATE STATUS =================
        cursor.execute(f"""
            UPDATE tbl_shipment_azka
            SET status_azka='READY_FOR_DELIVERY',
                courier_id_azka=%s,
                updated_at_azka=NOW()
            WHERE id_azka IN ({','.join(['%s']*len(shipment_ids))})
        """, [kurir_id] + shipment_ids)

        # ================= LOG =================
        for s in shipments:
            cursor.execute("""
                INSERT INTO tbl_activity_logs_azka
                (user_id_azka, shipment_id_azka, actions_azka, reference_azka)
                VALUES (%s,%s,%s,%s)
            """, (
                kurir_id,
                s['id_azka'],
                f"Paket {s['tracking_number_azka']} siap diantar oleh kurir menuju tujuan",
                s['tracking_number_azka']
            ))

        conn.commit()

        return jsonify({
            "status": "success",
            "message": f"{len(shipments)} paket berhasil diberikan ke kurir"
        })

    except Exception as e:
        conn.rollback()
        print(e)
        return jsonify({"status": "danger", "message": "Server error"}), 500

    finally:
        cursor.close()
        conn.close()
@app.route('/scan_sortir_azka', methods=['POST'])
def scan_sortir_azka():

    if 'user_id_azka' not in session:
        return jsonify({"status": "danger", "message": "Unauthorized"}), 401

    data = request.get_json()
    raw_qr = data.get('qr_paket')  # samakan dengan frontend

    if not raw_qr:
        return jsonify({
            "status": "danger",
            "message": "❌ QR kosong"
        })

    try:
        raw_qr = raw_qr.strip().replace("\n", "").replace("\r", "").replace("\ufeff", "")

        parts = [x.strip() for x in raw_qr.split("|")]

        if len(parts) != 3 or parts[0].upper() != "PAKET":
            raise ValueError("QR Paket tidak valid")

        shipment_id = int(parts[1])
        tracking = parts[2]

    except Exception as e:
        print("ERROR PARSE:", raw_qr)
        print("DETAIL:", str(e))
        return jsonify({
            "status": "danger",
            "message": "❌ Format QR tidak valid"
        })

    conn = get_db_connection_azka()
    conn.autocommit = False
    cursor = conn.cursor(dictionary=True)

    # Lock data
    cursor.execute("""
        SELECT id_azka, status_azka
        FROM tbl_shipment_azka
        WHERE id_azka=%s AND tracking_number_azka=%s
        FOR UPDATE
    """, (shipment_id, tracking))

    shipment = cursor.fetchone()

    if not shipment:
        conn.close()
        return jsonify({
            "status": "danger",
            "message": "❌ Paket tidak ditemukan"
        })

    if shipment['status_azka'] == 'SORTING':
        conn.close()
        return jsonify({
            "status": "warning",
            "message": "⚠️ Paket sudah disortir"
        })

    if shipment['status_azka'] != 'TRANSIT_HUB':
        conn.close()
        return jsonify({
            "status": "danger",
            "message": "❌ Paket belum masuk gudang"
        })

    cursor.execute("""
        UPDATE tbl_shipment_azka
        SET status_azka='SORTING'
        WHERE id_azka=%s
    """, (shipment_id,))

    cursor.execute("""
        INSERT INTO tbl_activity_logs_azka
        (user_id_azka, actions_azka, created_at_azka)
        VALUES (%s,%s,NOW())
    """, (
        session.get('user_id_azka'),
        f"📦 Paket sedang di sortir | {tracking}"
    ))

    conn.commit()
    conn.close()

    return jsonify({
        "status": "success",
        "message": f"✅ Paket {tracking} masuk sortir",
        "reload": False
    })
@app.route('/gudang_lokasi_azka')
def gudang_lokasi_azka():
    if 'user_id_azka' not in session:
        flash("Silakan login dulu!", "warning")
        return redirect(url_for('login_azka'))

    if session.get('role_id_azka') not in (1, 2):

        flash("Akses ditolak!", "danger")
        return redirect(url_for('dashboard_azka'))

    conn = get_db_connection_azka()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT id_azka, code_azka, description_azka
        FROM tbl_locations_azka
    """)

    lokasi_azka = cursor.fetchall()
    conn.close()

    return render_template("gudang_lokasi_azka.html",
                           username_azka=session['username_azka'],
                           lokasi_azka=lokasi_azka)



@app.route('/kurir_dashboard_azka')
def kurir_dashboard_azka():
    # ================= CEK LOGIN =================
    if 'user_id_azka' not in session:
        return redirect(url_for('login_azka'))

    # ================= CEK ROLE KURIR (3) =================
    if session.get('role_id_azka') != 3:
        flash("Akses ditolak", "danger")
        return redirect(url_for('dashboard_azka'))

    conn_azka = get_db_connection_azka()
    cursor_azka = conn_azka.cursor(dictionary=True)

    try:
        user_id = session['user_id_azka']

        # ================= DATA KURIR =================
        cursor_azka.execute("""
            SELECT id_azka, username_azka
            FROM tbl_users_azka
            WHERE id_azka = %s
        """, (user_id,))
        kurir_azka = cursor_azka.fetchone()

        # Jika user tidak ditemukan
        if not kurir_azka:
            flash("Data kurir tidak ditemukan.", "danger")
            return redirect(url_for('login_azka'))

        # ================= SCAN TERAKHIR =================
        cursor_azka.execute("""
            SELECT cs.*, w.nama_azka
            FROM tbl_courier_scans_azka cs
            LEFT JOIN tbl_warehouses_azka w 
                ON cs.warehouse_id_azka = w.id_azka
            WHERE cs.courier_id_azka = %s
            ORDER BY cs.scan_time_azka DESC
            LIMIT 1
        """, (user_id,))
        last_scan_azka = cursor_azka.fetchone()

    finally:
        cursor_azka.close()
        conn_azka.close()

    return render_template(
        'kurir_dashboard_azka.html',
        kurir_azka=kurir_azka,
        last_scan_azka=last_scan_azka
    )

@app.route('/qr_kurir_azka/<int:courier_id_azka>')
def qr_kurir_azka(courier_id_azka):
    if 'user_id_azka' not in session:
        return redirect(url_for('login_azka'))

    conn_azka = get_db_connection_azka()
    cursor_azka = conn_azka.cursor(dictionary=True)

    cursor_azka.execute("""
        SELECT id_azka, username_azka
        FROM tbl_users_azka
        WHERE id_azka = %s AND role_id_azka = 3
    """, (courier_id_azka,))
    kurir_azka = cursor_azka.fetchone()
    conn_azka.close()

    if not kurir_azka:
        return "Kurir tidak ditemukan", 404

    qr_data_azka = f"KURIR|{kurir_azka['id_azka']}|{kurir_azka['username_azka']}"

    qr_azka = qrcode.make(qr_data_azka)

    folder_azka = "static/qr_kurir"
    os.makedirs(folder_azka, exist_ok=True)

    file_path_azka = f"{folder_azka}/kurir_{kurir_azka['id_azka']}.png"
    qr_azka.save(file_path_azka)

    return send_file(file_path_azka, mimetype='image/png')
@app.route('/scan_kurir_azka', methods=['POST'])
def scan_kurir_azka():

    if 'user_id_azka' not in session:
        return jsonify({"message": "Unauthorized"}), 401

    if session.get('role_id_azka') != 3:
        return jsonify({"message": "Forbidden"}), 403

    courier_id = session['user_id_azka']
    scan_type = request.form.get('scan_type_azka')
    warehouse_id = request.form.get('warehouse_id_azka')
    package_code = request.form.get('package_code')

    conn = get_db_connection_azka()
    cursor = conn.cursor(dictionary=True)

    try:
        conn.start_transaction()

        # =====================================================
        # ===================== OUT ===========================
        # =====================================================
        if scan_type == "OUT":

            if not package_code:
                return jsonify({"message": "QR paket wajib"}), 400

            shipment_id = int(package_code)

            cursor.execute("""
                SELECT *
                FROM tbl_shipment_azka
                WHERE id_azka=%s
                FOR UPDATE
            """, (shipment_id,))
            shipment = cursor.fetchone()

            if not shipment:
                conn.rollback()
                return jsonify({"message": "Paket tidak ditemukan"}), 404

            if shipment['status_azka'] != 'READY_FOR_DELIVERY':
                conn.rollback()
                return jsonify({
                    "message": f"Paket belum siap diantar (status: {shipment['status_azka']})"
                }), 400

            if shipment['courier_id_azka'] and shipment['courier_id_azka'] != courier_id:
                conn.rollback()
                return jsonify({"message": "Paket sudah diambil kurir lain"}), 400

            cursor.execute("""
                UPDATE tbl_shipment_azka
                SET 
                    status_azka='ON_THE_WAY',
                    courier_id_azka=%s,
                    current_warehouse_id_azka=NULL,
                    updated_at_azka=NOW()
                WHERE id_azka=%s
            """, (courier_id, shipment_id))

            cursor.execute("""
                INSERT INTO tbl_courier_scans_azka
                (courier_id_azka, shipment_id_azka, scan_type_azka, scan_time_azka)
                VALUES (%s,%s,'OUT',NOW())
            """, (courier_id, shipment_id))

            cursor.execute("""
                INSERT INTO tbl_activity_logs_azka
                (user_id_azka, shipment_id_azka, actions_azka, reference_azka)
                VALUES (%s,%s,%s,%s)
            """, (
                courier_id,
                shipment_id,
                f"Paket {shipment['tracking_number_azka']} sedang diantar oleh kurir",
                shipment['tracking_number_azka']
            ))

            conn.commit()

            return jsonify({"message": "Paket dibawa kurir (ON THE WAY)"}), 200

        # =====================================================
        # ================= DELIVERED =========================
        # =====================================================
        elif scan_type == "PACKAGE":

            if not package_code:
                return jsonify({"message": "QR paket tidak valid"}), 400

            shipment_id = int(package_code)

            cursor.execute("""
                SELECT *
                FROM tbl_shipment_azka
                WHERE id_azka=%s
                FOR UPDATE
            """, (shipment_id,))
            shipment = cursor.fetchone()

            if not shipment:
                conn.rollback()
                return jsonify({"message": "Paket tidak ditemukan"}), 404

            if shipment['courier_id_azka'] != courier_id:
                conn.rollback()
                return jsonify({"message": "Bukan milik kurir ini"}), 403

            if shipment['status_azka'] != 'ON_THE_WAY':
                conn.rollback()
                return jsonify({
                    "message": f"Status paket masih {shipment['status_azka']}"
                }), 400

            # ================= FOTO WAJIB =================
            photo = request.files.get('photo')

            if not photo:
                conn.rollback()
                return jsonify({"message": "Foto bukti wajib"}), 400

            filename = secure_filename(f"{shipment_id}_{int(time.time())}.jpg")
            filepath = os.path.join(UPLOAD_FOLDER, filename)
            photo.save(filepath)

            # ================= UPDATE =================
            cursor.execute("""
                UPDATE tbl_shipment_azka
                SET 
                    status_azka='DELIVERED',
                    courier_id_azka=NULL,
                    proof_image_azka=%s,
                    updated_at_azka=NOW()
                WHERE id_azka=%s
            """, (filename, shipment_id))

            cursor.execute("""
                INSERT INTO tbl_courier_scans_azka
                (courier_id_azka, shipment_id_azka, scan_type_azka, scan_time_azka)
                VALUES (%s,%s,'DELIVERED',NOW())
            """, (courier_id, shipment_id))

            cursor.execute("""
                INSERT INTO tbl_activity_logs_azka
                (user_id_azka, shipment_id_azka, actions_azka, reference_azka)
                VALUES (%s,%s,%s,%s)
            """, (
                courier_id,
                shipment_id,
                f"Paket {shipment['tracking_number_azka']} diterima oleh {shipment['receiver_name_azka']} (dengan bukti foto)",
                shipment['tracking_number_azka']
            ))

            conn.commit()
            return jsonify({"message": "Paket berhasil diserahkan + foto tersimpan"}), 200

        # =====================================================
        # ================= RETURN ============================
        # =====================================================
        elif scan_type == "RETURN":

            if not warehouse_id:
                return jsonify({"message": "Scan gudang wajib"}), 400

            warehouse_id = int(warehouse_id)

            cursor.execute("""
                SELECT id_azka FROM tbl_users_azka
                WHERE id_azka=%s FOR UPDATE
            """, (courier_id,))
            if not cursor.fetchone():
                conn.rollback()
                return jsonify({"message": "Kurir tidak valid"}), 400

            cursor.execute("""
                SELECT id_azka FROM tbl_warehouses_azka
                WHERE id_azka=%s FOR UPDATE
            """, (warehouse_id,))
            if not cursor.fetchone():
                conn.rollback()
                return jsonify({"message": "Gudang tidak valid"}), 400

            cursor.execute("""
                SELECT warehouse_id_azka
                FROM tbl_courier_scans_azka
                WHERE courier_id_azka=%s AND scan_type_azka='OUT'
                ORDER BY scan_time_azka DESC
                LIMIT 1 FOR UPDATE
            """, (courier_id,))
            last_out = cursor.fetchone()

            if not last_out:
                conn.rollback()
                return jsonify({"message": "Kurir belum mengambil paket"}), 400

            if last_out['warehouse_id_azka'] != warehouse_id:
                conn.rollback()
                return jsonify({"message": "Harus kembali ke gudang asal"}), 400

            cursor.execute("""
                SELECT tracking_number_azka
                FROM tbl_shipment_azka
                WHERE courier_id_azka=%s
                AND status_azka NOT IN ('DELIVERED','CANCELLED')
                FOR UPDATE
            """, (courier_id,))
            active = cursor.fetchall()

            if active:
                paket_list = ", ".join([p['tracking_number_azka'] for p in active])
                conn.rollback()
                return jsonify({"message": f"Masih membawa paket: {paket_list}"}), 400

            cursor.execute("""
                INSERT INTO tbl_courier_scans_azka
                (courier_id_azka, warehouse_id_azka, scan_type_azka, scan_time_azka)
                VALUES (%s,%s,'RETURN',NOW())
            """, (courier_id, warehouse_id))

            cursor.execute("""
                INSERT INTO tbl_activity_logs_azka
                (user_id_azka, shipment_id_azka, actions_azka, created_at_azka)
                VALUES (%s,NULL,%s,NOW())
            """, (courier_id, "Kurir kembali ke gudang"))

            conn.commit()

            return jsonify({"message": "Kurir berhasil kembali ke gudang"}), 200

    except Exception as e:
        conn.rollback()
        print("SCAN ERROR:", e)
        return jsonify({"message": "Terjadi kesalahan server"}), 500

    finally:
        cursor.close()
        conn.close()
@app.route('/scan_kurir_masuk_gudang_azka', methods=['POST'])
def scan_kurir_masuk_gudang_azka():

    if 'user_id_azka' not in session:
        return 'Unauthorized', 401

    qr_data = request.form.get('qr_data_azka')
    if not qr_data:
        return 'QR tidak terbaca', 400

    # 🔍 PARSE QR → KURIR|id|username
    try:
        prefix, kurir_id, kurir_username = qr_data.split('|')
        if prefix != 'KURIR':
            return 'QR tidak valid', 400
    except:
        return 'Format QR salah', 400

    conn = get_db_connection_azka()
    cursor = conn.cursor(dictionary=True)

    try:
        # ✅ CEK KURIR (USER ROLE = 3)
        cursor.execute("""
            SELECT id_azka, username_azka
            FROM tbl_users_azka
            WHERE id_azka = %s AND role_id_azka = 3
        """, (kurir_id,))
        kurir = cursor.fetchone()

        if not kurir:
            return 'Kurir tidak ditemukan', 404

        # ✅ SIMPAN LOG MASUK GUDANG
        cursor.execute("""
            INSERT INTO tbl_scan_kurir_masuk_gudang_azka
            (kurir_id_azka, waktu_scan_azka, status_scan_azka, keterangan_azka)
            VALUES (%s, NOW(), 'masuk', 'Scan QR Kurir')
        """, (kurir['id_azka'],))

        conn.commit()

        return f"Kurir {kurir['username_azka']} berhasil masuk gudang", 200

    except Exception as e:
        conn.rollback()
        return f"Server error: {str(e)}", 500

    finally:
        cursor.close()
        conn.close()

@app.route('/qr_sopir_azka/<int:driver_id_azka>')
def qr_sopir_azka(driver_id_azka):

    if 'user_id_azka' not in session:
        return redirect(url_for('login_azka'))

    conn = get_db_connection_azka()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT id_azka, username_azka
        FROM tbl_users_azka
        WHERE id_azka=%s AND role_id_azka=5
    """, (driver_id_azka,))

    sopir = cursor.fetchone()
    conn.close()

    if not sopir:
        return "Sopir tidak ditemukan", 404

    qr_data = f"SOPIR|{sopir['id_azka']}|{sopir['username_azka']}"

    qr = qrcode.make(qr_data)

    folder = "static/qr_sopir"
    os.makedirs(folder, exist_ok=True)

    file_path = f"{folder}/sopir_{sopir['id_azka']}.png"
    qr.save(file_path)

    return send_file(file_path, mimetype='image/png')
@app.route('/scan_sopir_azka', methods=['POST'])
def scan_sopir_azka():

    if 'user_id_azka' not in session:
        return {"message": "Unauthorized"}, 401
    if session.get('role_id_azka') != 5:
        return {"message": "Forbidden"}, 403

    driver_id = session['user_id_azka']

    data = request.get_json(silent=True) or {}
    scan_type_azka = data.get('scan_type_azka')
    warehouse_id_azka = data.get('warehouse_id_azka')
    package_id_azka = data.get('package_id_azka')

    if scan_type_azka not in ['IN','OUT','RETURN','DROP']:
        return {"message":"Scan type tidak valid"}, 400

    if scan_type_azka == 'DROP':
        if not package_id_azka:
            return {"message":"Package wajib untuk DROP"}, 400
    else:
        if not warehouse_id_azka:
            return {"message":"Warehouse wajib"}, 400
        try:
            warehouse_id_azka = int(warehouse_id_azka)
        except:
            return {"message": "Warehouse tidak valid"}, 400

    conn = get_db_connection_azka()
    cursor = conn.cursor(dictionary=True)

    try:
        conn.start_transaction()

        # =============================
        # VALIDASI DRIVER
        # =============================
        cursor.execute("""
            SELECT warehouse_id_azka
            FROM tbl_users_azka
            WHERE id_azka=%s
        """, (driver_id,))
        driver = cursor.fetchone()
        if not driver:
            raise Exception("Driver tidak ditemukan")
        driver_wh = driver['warehouse_id_azka']
        if not driver_wh:
            raise Exception("Driver belum punya gudang")

        # =============================
        # LAST SCAN
        # =============================
        cursor.execute("""
            SELECT scan_type_azka, warehouse_id_azka
            FROM tbl_driver_scans_azka
            WHERE driver_id_azka=%s
            ORDER BY scan_time_azka DESC
            LIMIT 1 FOR UPDATE
        """, (driver_id,))
        last_scan = cursor.fetchone()

        # =============================
        # VALIDASI FLOW (skip warehouse untuk DROP)
        # =============================
        if scan_type_azka != 'DROP':
            if not last_scan:
                if scan_type_azka != 'IN':
                    raise Exception("Scan pertama wajib IN")
                if driver_wh != warehouse_id_azka:
                    raise Exception("Harus di gudang asal")
            else:
                last = last_scan['scan_type_azka']
                last_wh = last_scan['warehouse_id_azka']

                if last == 'IN' and scan_type_azka != 'OUT':
                    raise Exception("Setelah IN wajib OUT")
                if last == 'OUT' and scan_type_azka not in ['IN','DROP']:
                    raise Exception("Setelah OUT hanya IN/RETURN/DROP")
                if scan_type_azka == 'OUT' and (last != 'IN' or last_wh != warehouse_id_azka):
                    raise Exception("OUT hanya setelah IN dan di gudang sama")
        # =============================
        # DATA GUDANG (skip untuk DROP)
        # =============================
        wh = None
        if scan_type_azka != 'DROP':
            cursor.execute("""
                SELECT id_azka, nama_azka, latitude_azka, longitude_azka
                FROM tbl_warehouses_azka
                WHERE id_azka=%s
            """, (warehouse_id_azka,))
            wh = cursor.fetchone()
            if not wh:
                raise Exception("Gudang tidak ditemukan")

        # =============================
        # LOGIKA SCAN
        # =============================
        if scan_type_azka == 'IN':
            cursor.execute("""
                SELECT id_azka, tracking_number_azka, destination_warehouse_id_azka, status_azka
                FROM tbl_shipment_azka
                WHERE driver_id_azka=%s
                AND status_azka IN ('PICKUP','ON_DELIVERY','DRIVER_ASSIGNED')
                FOR UPDATE
            """, (driver_id,))
            shipments = cursor.fetchall()
            for s in shipments:
                if s['status_azka'] == 'DRIVER_ASSIGNED':
                    new_status = 'PICKUP'

                elif s['status_azka'] == 'ON_DELIVERY':
                    # ❗ JANGAN langsung TRANSIT_HUB
                    new_status = 'ON_DELIVERY'

                else:
                    new_status = s['status_azka']
                cursor.execute("""
                    UPDATE tbl_shipment_azka
                    SET status_azka=%s, current_warehouse_id_azka=%s
                    WHERE id_azka=%s
                """, (new_status, warehouse_id_azka, s['id_azka']))
                action_msg = f"📦 Paket Diambil Driver | {s['tracking_number_azka']}" if new_status=='PICKUP' else \
                             f"📦 Paket Tiba di {wh['nama_azka']} | {s['tracking_number_azka']}"
                cursor.execute("INSERT INTO tbl_activity_logs_azka (user_id_azka, actions_azka, created_at_azka) VALUES (%s,%s,NOW())",
                               (driver_id, action_msg))

        elif scan_type_azka == 'OUT':
            cursor.execute("""
                SELECT id_azka, tracking_number_azka
                FROM tbl_shipment_azka
                WHERE driver_id_azka=%s
                AND status_azka IN ('PICKUP','ON_DELIVERY')
                FOR UPDATE
            """, (driver_id,))
            shipments = cursor.fetchall()
            for s in shipments:
                cursor.execute("UPDATE tbl_shipment_azka SET status_azka='ON_DELIVERY' WHERE id_azka=%s", (s['id_azka'],))
                cursor.execute("INSERT INTO tbl_activity_logs_azka (user_id_azka, actions_azka, created_at_azka) VALUES (%s,%s,NOW())",
                               (driver_id, f"🚚Paket Berangkat dari {wh['nama_azka']} | {s['tracking_number_azka']}"))

        elif scan_type_azka == 'DROP':

            # =============================
            # AMBIL DATA PAKET
            # =============================
            cursor.execute("""
                SELECT id_azka, tracking_number_azka, destination_warehouse_id_azka, driver_id_azka, status_azka
                FROM tbl_shipment_azka
                WHERE id_azka=%s
                FOR UPDATE
            """, (package_id_azka,))
            shipment = cursor.fetchone()

            if not shipment:
                raise Exception("Paket tidak ditemukan")

            # =============================
            # VALIDASI DRIVER
            # =============================
            if shipment['driver_id_azka'] != driver_id:
                raise Exception("Paket bukan tanggung jawab driver ini")

            # =============================
            # VALIDASI STATUS
            # =============================
            if shipment['status_azka'] != 'ON_DELIVERY':
                raise Exception(f"Tidak bisa DROP, status sekarang: {shipment['status_azka']}")

            # =============================
            # VALIDASI FLOW (WAJIB SUDAH IN)
            # =============================
            if not last_scan or last_scan['scan_type_azka'] != 'IN':
                raise Exception("DROP hanya bisa setelah IN (sampai gudang)")

            # =============================
            # VALIDASI GUDANG TUJUAN
            # =============================
            if last_scan['warehouse_id_azka'] != shipment['destination_warehouse_id_azka']:
                raise Exception("DROP harus di gudang tujuan paket")

            # =============================
            # UPDATE STATUS
            # =============================
            cursor.execute("""
                UPDATE tbl_shipment_azka
                SET status_azka='TRANSIT_HUB',
                    current_warehouse_id_azka=destination_warehouse_id_azka,
                    driver_id_azka=NULL
                WHERE id_azka=%s
            """, (package_id_azka,))

            # =============================
            # LOG
            # =============================
            cursor.execute("""
                INSERT INTO tbl_activity_logs_azka (user_id_azka, actions_azka, created_at_azka)
                VALUES (%s, %s, NOW())
            """, (driver_id, f"📍 Paket tiba di gudang tujuan | {shipment['tracking_number_azka']}"))

            conn.commit()
            return {"message": "DROP berhasil"}

        # =============================
        # SIMPAN SCAN (IN/OUT/RETURN)
        # =============================
        cursor.execute("""
            INSERT INTO tbl_driver_scans_azka
            (driver_id_azka, warehouse_id_azka, scan_type_azka, latitude_azka, longitude_azka, scan_time_azka)
            VALUES (%s,%s,%s,%s,%s,NOW())
        """, (driver_id, warehouse_id_azka, scan_type_azka, wh['latitude_azka'], wh['longitude_azka']))

        conn.commit()
        return {"message": f"{scan_type_azka} berhasil"}

    except Exception as e:
        conn.rollback()
        print("ERROR:", e)
        return {"message": str(e)}, 400

    finally:
        conn.close()
@app.route('/dashboard_sopir_azka')
def dashboard_sopir_azka():
    if 'user_id_azka' not in session:
        return redirect(url_for('login_azka'))

    if session.get('role_id_azka') != 5:
        flash("Akses ditolak", "danger")
        return redirect(url_for('dashboard_azka'))

    conn = get_db_connection_azka()
    cursor = conn.cursor(dictionary=True)

    # 👤 Data kurir
    cursor.execute("""
        SELECT id_azka, username_azka
        FROM tbl_users_azka
        WHERE id_azka = %s
    """, (session['user_id_azka'],))
    kurir_azka = cursor.fetchone()

    # Scan terakhir
    cursor.execute("""
        SELECT cs.*, w.nama_azka
        FROM tbl_driver_scans_azka cs
        LEFT JOIN tbl_warehouses_azka w 
            ON cs.warehouse_id_azka = w.id_azka
        WHERE cs.driver_id_azka = %s
        ORDER BY cs.scan_time_azka DESC
        LIMIT 1
    """, (session['user_id_azka'],))
    last_scan_azka = cursor.fetchone()

    cursor.execute("""
        SELECT 
            a.created_at_azka,
            a.actions_azka,
            b.username_azka
        FROM tbl_activity_logs_azka a
        INNER JOIN tbl_users_azka b 
            ON a.user_id_azka = b.id_azka
        WHERE a.user_id_azka = %s
        AND a.actions_azka LIKE '%%|%%'
        ORDER BY a.created_at_azka DESC
        LIMIT 50
    """, (session['user_id_azka'],))
    riwayat_pengiriman = cursor.fetchall()

    cursor.execute("""
        SELECT COUNT(*) as total
        FROM tbl_shipment_azka
        WHERE driver_id_azka = %s
        AND status_azka NOT IN ('DELIVERED','READY_FOR_DELIVERY')
    """, (session['user_id_azka'],))
    shipment_active = cursor.fetchone()['total']
    # Ambil hanya paket yang sedang dibawa kurir
    cursor.execute("""
        SELECT 
            s.id_azka, 
            s.tracking_number_azka, 
            s.status_azka,

            p.nama_barang_azka,
            p.berat_azka,
            p.qty_azka AS jumlah_azka,

            w.nama_azka AS tujuan_gudang

        FROM tbl_shipment_azka s

        LEFT JOIN tbl_products_azka p
            ON REPLACE(s.qr_code_data_azka, 'PAKET|', '') = p.shipment_id_azka

        LEFT JOIN tbl_warehouses_azka w
            ON s.destination_warehouse_id_azka = w.id_azka

        WHERE s.driver_id_azka = %s
        AND s.status_azka IN ('PICKUP','ON_DELIVERY')

        ORDER BY s.id_azka ASC
    """, (session['user_id_azka'],))
    paket_dibawa = cursor.fetchall()
    conn.close()
    return render_template(
        'dashboard_sopir_azka.html',
        kurir_azka=kurir_azka,
        last_scan_azka=last_scan_azka,
        riwayat_pengiriman=riwayat_pengiriman,
        shipment_active=shipment_active,
        paket_dibawa=paket_dibawa
    )


@app.route('/logout_azka')
def logout_azka():

    # 📝 CATAT LOG SEBELUM SESSION DIHAPUS
    if session.get('logged_in_azka'):
        insert_log_azka(
            session.get('user_id_azka'),
            "Logout",
            f"User {session.get('username_azka')} berhasil logout"
        )

    # 🔐 HAPUS SEMUA SESSION
    session.clear()

    flash("Berhasil logout!", "success")
    return redirect(url_for('login_azka'))

if __name__ == "__main__":
    app.run(debug=True)
