# Robot Penjaga Harta Karun (YOLO + ESP32)

Robot standby menjaga satu barang yang didaftarkan lewat foto. Robot bereaksi jika barang bergeser, hilang, atau didekati penyusup.

## Metode AI

| Bagian                            | Metode                                                      |
| --------------------------------- | ----------------------------------------------------------- |
| Surveillance: mengenali barang    | YOLOE-26 visual prompt (dari foto)                          |
| Surveillance: mendeteksi penyusup | YOLO26n (objek) dan YOLOE-26 text prompt (tangan)           |
| Kendali                           | Fuzzy Sugeno untuk kecepatan motor, arah berdasarkan aturan |

## Alur

```mermaid
flowchart LR
    A[Kamera] --> B[Python di laptop]
    B --> C[Status, alarm, foto, log]
    B --> D[ESP32] --> E[Driver motor] --> F[Motor]
```

## Struktur folder

```text
├── penjaga.py
├── penjaga_motor/penjaga_motor.ino
├── README.md
├── logs/         (dibuat otomatis)
└── snapshots/    (dibuat otomatis)
```

## Instalasi

```bash
pip install -U ultralytics pyserial
```

Model diunduh otomatis saat pertama dijalankan (butuh internet).

## Upload ke ESP32

Buka `penjaga_motor.ino` di Arduino IDE, pilih board ESP32 Dev Module, Upload, lalu tutup Serial Monitor.

| Motor | IN1 | IN2 | EN  |
| ----- | --- | --- | --- |
| Kiri  | 22  | 23  | 21  |
| Kanan | 17  | 18  | 16  |

## Menjalankan

```bash
python penjaga.py
```

Port ESP32 dicari otomatis. Jika tidak ketemu, isi sesuai laptop masing-masing, contoh di sini `--port COM5`.

| Opsi          | Fungsi            |
| ------------- | ----------------- |
| `--port COM5` | pilih port manual |
| `--port none` | tanpa ESP32       |
| `--kamera 1`  | pakai kamera lain |

1. Tekan SPASI untuk mengambil foto.
2. Tarik kotak di barang, lalu ENTER.

## Tombol

| Tombol     | Fungsi                                     |
| ---------- | ------------------------------------------ |
| m          | ganti AUTO / MANUAL                        |
| w a s d, x | gerak dan stop (mode manual)               |
| r          | simpan posisi sekarang sebagai posisi awal |
| n          | foto ulang barang                          |
| p          | screenshot                                 |
| q          | keluar                                     |

## Status

| Status   | Arti                                       | Alarm        |
| -------- | ------------------------------------------ | ------------ |
| AMAN     | Barang di posisi awal                      | diam         |
| BERGESER | Posisi atau jarak barang berubah           | pelan        |
| MENCARI  | Barang baru saja tidak terlihat            | pelan        |
| HILANG   | Tidak terlihat 0,5 detik atau lebih        | keras, cepat |
| PENYUSUP | Ada tangan atau objek lain di dekat barang | keras        |

## Output

- `logs/log_uji.csv`: waktu, mode, status, perintah, pwm, posisi_x, posisi_y, luas, infer_ms.
- `snapshots/`: foto awal, foto tiap status (AMAN tiap 10 detik, lainnya tiap 5 detik), dan screenshot.

## Batasan

- Posisi awal diukur dari gambar kamera, bukan koordinat ruangan.
- Penyusup selain tangan hanya terdeteksi jika termasuk kelas COCO.
