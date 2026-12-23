"""Robot penjaga harta karun: YOLOE-26 (kenali barang dari foto) + YOLO26n (penyusup)
+ fuzzy Sugeno (kecepatan) + ESP32.
  python penjaga.py --port COM5      (--port none = dry-run)
Awal : SPASI = ambil foto, lalu tarik kotak di barang, tekan ENTER
Jalan: r = reset alarm & simpan posisi baru | n = foto ulang | m = manual
       w a s d = gerak | x = stop | p = screenshot | q = keluar
"""
import argparse, csv, io, math, os, struct, sys, threading, time, wave
import cv2

TOL_X, TOL_Y, TOL_LUAS = 0.12, 0.12, 0.30   # toleransi kiri/kanan, atas/bawah, jarak
CONF_BARANG = 0.15                # turunkan jika barang sering tidak terdeteksi
FRAME_PINDAH, FRAME_SUSUP = 5, 2  # jumlah frame sebelum status berubah
CONF_SUSUP = 0.25                 # turunkan jika tangan sering tidak terdeteksi
DETIK_HILANG = 0.5                # lewat ini status MENCARI menjadi HILANG
JEDA_FOTO_AMAN, JEDA_FOTO = 10, 5   # detik antar foto untuk status yang sama
USB_ESP = {0x10C4, 0x1A86, 0x0403, 0x303A}
LATAR_NAMA = {"dining table", "chair", "couch", "bed", "tv", "teddy bear"}
TUBUH = ("hand", "finger", "arm", "person", "man", "woman")
LUAS_LATAR = 0.40                 # kotak lebih besar dari ini dianggap latar (kecuali tubuh)
TOMBOL = {"w": "F", "s": "B", "a": "L", "d": "R", "x": "S"}
NAMA = {"F": "MAJU", "B": "MUNDUR", "L": "KIRI", "R": "KANAN", "S": "STOP"}
ALARM = {"HILANG", "PENYUSUP"}      # BERGESER dan MENCARI hanya peringatan

def fuzzy(galat, penuh):
    besar = min(max(galat / penuh, 0.0), 1.0)
    return round((1 - besar) * 160 + besar * 240)

def posisi_luas(k, lebar, tinggi):
    x1, y1, x2, y2 = k
    return (x1 + x2) / 2 / lebar, (y1 + y2) / 2 / tinggi, (x2 - x1) * (y2 - y1) / (lebar * tinggi)

class Penjaga:
    def __init__(self, x0, y0, a0):
        self.x0, self.y0, self.a0 = x0, y0, a0
        self.geser = self.susup = 0
        self.bergeser = False          # dikunci sampai direset
        self.hilang_sejak = None
        self.arah_cari = "L"

    def update(self, barang, ada_penyusup, sekarang):
        """barang = (posisi_x, posisi_y, luas) atau None. Hasil: status, perintah, pwm."""
        # turun bertahap, supaya satu frame yang terlewat tidak langsung mereset
        self.susup = min(self.susup + 1, FRAME_SUSUP + 2) if ada_penyusup else max(self.susup - 1, 0)
        if barang is None:
            if self.hilang_sejak is None:
                self.hilang_sejak = sekarang
            lama_hilang = sekarang - self.hilang_sejak
            if lama_hilang >= DETIK_HILANG:
                self.bergeser = True
            if self.susup >= FRAME_SUSUP:      # barang tertutup oleh penyusup
                return "PENYUSUP", "S", 0
            if lama_hilang >= DETIK_HILANG:
                return "HILANG", "S", 0
            return "MENCARI", self.arah_cari, 170

        self.hilang_sejak = None
        x, y, a = barang
        dx, dy, rasio = x - self.x0, y - self.y0, a / self.a0
        keluar = abs(dx) > TOL_X or abs(dy) > TOL_Y or abs(rasio - 1) > TOL_LUAS
        self.geser = self.geser + 1 if keluar else 0
        if self.geser >= FRAME_PINDAH:
            self.bergeser = True
        elif not keluar:
            self.bergeser = False      # kembali ke posisi awal -> AMAN

        if dx < -TOL_X:
            perintah, pwm, self.arah_cari = "L", fuzzy(-dx - TOL_X, 0.3), "L"
        elif dx > TOL_X:
            perintah, pwm, self.arah_cari = "R", fuzzy(dx - TOL_X, 0.3), "R"
        elif rasio < 1 - TOL_LUAS:
            perintah, pwm = "F", fuzzy(1 - TOL_LUAS - rasio, 0.5)
        elif rasio > 1 + TOL_LUAS:
            perintah, pwm = "B", fuzzy(rasio - 1 - TOL_LUAS, 1.0)
        else:
            perintah, pwm = "S", 0

        if self.susup >= FRAME_SUSUP:      # alarm didahulukan dari peringatan
            return "PENYUSUP", perintah, pwm
        if self.bergeser:
            return "BERGESER", perintah, pwm
        return "AMAN", perintah, pwm

def luas_kotak(k):
    return max(0, k[2] - k[0]) * max(0, k[3] - k[1])

def penyusup(barang, lain):
    """True jika ada objek lain yang menyentuh zona sekitar barang."""
    x1, y1, x2, y2 = barang
    dx, dy = (x2 - x1) * 0.5, (y2 - y1) * 0.5
    zona = (x1 - dx, y1 - dy, x2 + dx, y2 + dy)
    def iris(a, b):
        return luas_kotak((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))
    for k in lain:
        i = iris(k, barang)
        iou = i / (luas_kotak(k) + luas_kotak(barang) - i + 1e-6)
        bagian_barang = i / (luas_kotak(k) + 1e-6) > 0.8
        if iou < 0.5 and not bagian_barang and iris(k, zona) > 0:
            return True
    return False

def objek_lain(model, frame):
    """Semua objek yang dikenali: daftar (kotak, nama), tanpa latar."""
    r = model.predict(frame, conf=CONF_SUSUP, verbose=False)[0]
    luas_frame = frame.shape[0] * frame.shape[1]
    hasil = []
    for k, c in zip(r.boxes.xyxy.tolist(), r.boxes.cls.tolist()):
        nama = r.names[int(c)]
        tubuh = any(t in nama.split() for t in TUBUH)
        if not tubuh and (nama in LATAR_NAMA or luas_kotak(k) > LUAS_LATAR * luas_frame):
            continue
        hasil.append((k, nama))
    return hasil

def sama(a, b):
    """Kotak yang hampir berimpit (benda yang sudah ada saat foto awal)."""
    i = luas_kotak((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))
    return i / (luas_kotak(a) + luas_kotak(b) - i + 1e-6) > 0.6

# status: (nada Hz, lama bunyi detik, jeda detik, volume 0..1)
SUARA = {
    "BERGESER": (900, 0.20, 1.5, 0.4),
    "MENCARI":  (700, 0.20, 1.5, 0.4),
    "PENYUSUP": (1800, 0.50, 0.15, 0.8),
    "HILANG":   (2500, 0.60, 0.05, 1.0),
}

def nada(hz, lama, volume):
    """Membuat file WAV di memori."""
    laju, isi = 22050, io.BytesIO()
    with wave.open(isi, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(laju)
        w.writeframes(b"".join(
            struct.pack("<h", int(volume * 32000 * math.sin(2 * math.pi * hz * i / laju)))
            for i in range(int(laju * lama))))
    return isi.getvalue()

def putar(status):
    """Thread bunyi: mengulang sesuai status terbaru, terpisah dari kecepatan kamera."""
    while True:
        sekarang = status[0]
        if sekarang not in SUARA:
            time.sleep(0.05)
            continue
        hz, lama, jeda, volume = SUARA[sekarang]
        if sys.platform == "win32":
            import winsound
            winsound.PlaySound(nada(hz, lama, volume), winsound.SND_MEMORY)
        else:
            print("\a", end="", flush=True)
            time.sleep(lama)
        akhir = time.time() + jeda
        while time.time() < akhir and status[0] == sekarang:   # status ganti -> langsung bunyi
            time.sleep(0.05)

def buka_esp(port):
    if port.lower() == "none":
        return None
    import serial
    from serial.tools import list_ports
    if port == "auto":
        cocok = [p.device for p in list_ports.comports() if p.vid in USB_ESP]
        if not cocok:
            print("ESP32 tidak ditemukan -> dry-run")
            return None
        port = cocok[0]
    try:
        esp = serial.Serial(port, 115200, timeout=0.1)
    except serial.SerialException as e:
        print(f"Gagal membuka {port} -> dry-run ({e})")
        return None
    time.sleep(2)
    print("Terhubung ke", port)
    return esp

def daftarkan_barang(cam):
    """Ambil foto, kotaki barang, ajarkan ke YOLOE. Hasil: model, (x0, y0, luas0)."""
    import numpy as np
    from ultralytics import YOLOE
    while True:
        ok, frame = cam.read()
        if not ok:
            raise SystemExit("Kamera terputus")
        layar = frame.copy()
        cv2.putText(layar, "SPASI = foto barang, q = batal", (10, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
        cv2.imshow("Penjaga", layar)
        key = cv2.waitKey(1) & 0xFF
        if key == ord("q"):
            raise SystemExit
        if key != ord(" "):
            continue
        x, y, w, h = cv2.selectROI("Penjaga", frame, showCrosshair=False)
        if w > 10 and h > 10:
            break
    cv2.imwrite("snapshots/barang_asli.jpg", frame)
    contoh = {"bboxes": np.array([[x, y, x + w, y + h]]), "cls": np.array([0])}
    model = YOLOE("yoloe-26s-seg.pt")
    model.predict(frame, refer_image=frame, visual_prompts=contoh, verbose=False)
    awal = posisi_luas((x, y, x + w, y + h), frame.shape[1], frame.shape[0])
    return model, awal

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="auto")
    ap.add_argument("--kamera", type=int, default=0)
    args = ap.parse_args()

    from ultralytics import YOLO
    os.makedirs("logs", exist_ok=True)
    os.makedirs("snapshots", exist_ok=True)
    cam = cv2.VideoCapture(args.kamera)
    if not cam.isOpened():
        raise SystemExit("Kamera tidak bisa dibuka, coba --kamera 1")
    umum = YOLO("yolo26n.pt")             # 80 kelas COCO
    from ultralytics import YOLOE
    tangan = YOLOE("yoloe-26s-seg.pt")    # khusus tangan, lewat text prompt
    tangan.set_classes(["hand"])
    esp = buka_esp(args.port)
    model, awal = daftarkan_barang(cam)
    jaga = Penjaga(*awal)
    latar = objek_lain(umum, cv2.imread("snapshots/barang_asli.jpg"))
    pengganggu_terakhir = []
    manual, perintah_manual, lama = False, "S", None
    terakhir = None                    # kotak barang terakhir yang terlihat
    foto_terakhir = {}                 # status -> waktu foto terakhir
    status_bunyi = ["AMAN"]
    threading.Thread(target=putar, args=(status_bunyi,), daemon=True).start()

    with open("logs/log_uji.csv", "a", newline="") as f:
        log = csv.writer(f)
        if f.tell() == 0:
            log.writerow(["waktu", "mode", "status", "perintah", "pwm", "posisi_x", "posisi_y", "luas", "infer_ms"])
        while True:
            ok, frame = cam.read()
            if not ok:
                break
            tinggi, lebar = frame.shape[:2]
            t0 = time.time()
            r1 = model.predict(frame, conf=CONF_BARANG, verbose=False)[0]
            lain = objek_lain(umum, frame) + objek_lain(tangan, frame)
            ms = (time.time() - t0) * 1000
            gambar = frame.copy()

            kotak = barang = None
            if len(r1.boxes):
                kotak = r1.boxes.xyxy[int(r1.boxes.conf.argmax())].tolist()
                barang = posisi_luas(kotak, lebar, tinggi)
                terakhir = kotak
            acuan = kotak or terakhir      # tetap dicek walau barang tertutup
            pengganggu = [(k, n) for k, n in lain
                          if acuan and penyusup(acuan, [k]) and not any(sama(k, l) for l, _ in latar)]
            ada_susup = bool(pengganggu)
            status, perintah, pwm = jaga.update(barang, ada_susup, time.time())

            if manual:
                perintah, pwm = perintah_manual, 0 if perintah_manual == "S" else 200
            if esp:
                esp.write(f"{perintah}{pwm}\n".encode())

            warna = ((0, 0, 255) if status in ALARM else
                     (0, 255, 255) if status != "AMAN" else (0, 255, 0))
            if kotak:
                p1, p2 = (int(kotak[0]), int(kotak[1])), (int(kotak[2]), int(kotak[3]))
                cv2.rectangle(gambar, p1, p2, warna, 3)
                cv2.putText(gambar, f"barang {float(r1.boxes.conf.max()):.2f}", (p1[0], p2[1] + 20),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, warna, 2)
            cv2.drawMarker(gambar, (int(jaga.x0 * lebar), int(jaga.y0 * tinggi)), (150, 150, 150),
                           cv2.MARKER_CROSS, 30, 1)
            if pengganggu:
                pengganggu_terakhir = pengganggu
            # tetap digambar selama status PENYUSUP, supaya muncul juga di foto
            for k, n in (pengganggu_terakhir if status == "PENYUSUP" else []):
                tengah = (int((k[0] + k[2]) / 2), int((k[1] + k[3]) / 2))
                sumbu = (int((k[2] - k[0]) / 2), int((k[3] - k[1]) / 2))
                cv2.ellipse(gambar, tengah, sumbu, 0, 0, 360, (0, 0, 255), 3)
                cv2.putText(gambar, "PENYUSUP", (int(k[0]), max(55, int(k[1]) - 8)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
            mode = "MANUAL" if manual else "AUTO"
            cv2.putText(gambar, f"{mode} | {status} | {NAMA[perintah]} {pwm} | {ms:.0f} ms",
                        (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, warna, 2)

            status_bunyi[0] = status
            if status != lama:
                print("Status:", status)
                lama = status
            jeda = JEDA_FOTO_AMAN if status == "AMAN" else JEDA_FOTO
            if time.time() - foto_terakhir.get(status, 0) >= jeda:
                cv2.imwrite(time.strftime(f"snapshots/{status}_%H%M%S.jpg"), gambar)
                foto_terakhir[status] = time.time()
            log.writerow([time.strftime("%H:%M:%S"), mode, status, NAMA[perintah], pwm,
                          round(barang[0], 2) if barang else "",
                          round(barang[1], 2) if barang else "",
                          round(barang[2], 3) if barang else "", round(ms, 1)])

            cv2.imshow("Penjaga", gambar)
            key = chr(cv2.waitKey(1) & 0xFF).lower()
            if key == "q":
                break
            if key == "m":
                manual, perintah_manual = not manual, "S"
            if manual and key in TOMBOL:
                perintah_manual = TOMBOL[key]
            if key == "p":
                cv2.imwrite(time.strftime("snapshots/foto_%H%M%S.jpg"), gambar)
            if key == "r" and barang:
                jaga, lama = Penjaga(*barang), None
            if key == "n":
                status_bunyi[0] = "AMAN"
                if esp:
                    esp.write(b"S0\n")
                model, awal = daftarkan_barang(cam)
                jaga, lama, terakhir = Penjaga(*awal), None, None
                latar = objek_lain(umum, cv2.imread("snapshots/barang_asli.jpg"))
                pengganggu_terakhir = []

    if esp:
        esp.write(b"S0\n")
        esp.close()
    cam.release()
    cv2.destroyAllWindows()

if __name__ == "__main__":
    main()