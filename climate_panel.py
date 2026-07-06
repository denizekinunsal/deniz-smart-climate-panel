# ============================================================
# DENIZ SMART CLIMATE PANEL
# Python + Flask + Arduino Nano + BME/BMP280 + LED module
#
# Bu dosya web panelini çalıştırır.
# Arduino'dan sıcaklık, nem, basınç ve sensör bilgisini okur.
# Web ekranda canlı gösterir.
# Sıcaklığa göre LED modunu Arduino'ya gönderir.
# ============================================================


# Flask web server kurmak için kullanılır.
# render_template_string: HTML kodunu ayrı dosya yapmadan Python içinde göstermemizi sağlar.
# jsonify: Python verilerini web tarafına JSON olarak göndermek için kullanılır.
from flask import Flask, render_template_string, jsonify

# serial: Python ile Arduino arasında COM port üzerinden haberleşmek için kullanılır.
import serial

# time: Arduino cevap versin diye kısa beklemeler için kullanılır.
import time

# math: nan / inf gibi geçersiz sensör değerlerini yakalamak için kullanılır.
import math


# ============================================================
# TEMEL AYARLAR
# ============================================================

# Arduino'nun bağlı olduğu port.
# Sende Arduino COM9 olarak çalışıyor.
PORT = "COM9"

# Arduino kodundaki Serial.begin(9600) ile aynı olmalı.
# Python ve Arduino aynı hızda konuşmalı.
BAUD_RATE = 9600

# 20 derecenin altı soğuk alarm.
LOW_LIMIT = 20.0

# 28 derece ve üstü sıcak alarm.
HIGH_LIMIT = 28.0


# Flask uygulamasını oluşturuyoruz.
app = Flask(__name__)


# Arduino bağlantısını burada saklıyoruz.
# Başta bağlantı yok, o yüzden None.
arduino = None

# Arduino'ya en son hangi mod gönderildi?
# Aynı modu her saniye tekrar göndermemek için kullanıyoruz.
last_sent_mode = None

# Son geçerli sıcaklık değeri.
# Sensör bir anda saçma değer verirse son doğru değeri korumak için kullanılır.
last_valid_temperature = None


# ============================================================
# ARDUINO BAĞLANTISINI KAPATMA / SIFIRLAMA
# ============================================================

def close_arduino():
    # Bu fonksiyon Arduino bağlantısını kapatır ve sıfırlar.
    # Özellikle Arduino kablosu çekilip takıldığında eski COM bağlantısı bozulabilir.
    # Böyle durumda Python eski bağlantıyı kullanmaya çalışmasın diye bağlantıyı temizliyoruz.

    global arduino
    global last_sent_mode

    try:
        if arduino is not None:
            arduino.close()
    except:
        # Kapatma sırasında hata olursa önemsemiyoruz.
        # Zaten amacımız bağlantıyı sıfırlamak.
        pass

    # Arduino nesnesini sıfırla.
    arduino = None

    # Arduino yeniden takılınca resetlenir.
    # Bu yüzden son gönderilen modu da sıfırlıyoruz.
    # Böylece tekrar bağlanınca normal/cold/hot komutu yeniden gönderilebilir.
    last_sent_mode = None


# ============================================================
# ARDUINO'YA BAĞLANMA
# ============================================================

def get_arduino():
    # Bu fonksiyon Arduino bağlantısını döndürür.
    # Eğer bağlantı zaten açıksa onu kullanır.
    # Bağlantı yoksa COM9 üzerinden yeniden bağlanmayı dener.

    global arduino

    try:
        if arduino is not None and arduino.is_open:
            return arduino
    except:
        # Eğer arduino nesnesi bozulmuşsa bağlantıyı sıfırla.
        close_arduino()

    try:
        # COM port üzerinden Arduino'ya bağlan.
        arduino = serial.Serial(PORT, BAUD_RATE, timeout=1)

        # Arduino USB üzerinden bağlanınca resetlenir.
        # Hazır olması için 2 saniye bekliyoruz.
        time.sleep(2)

        # Arduino'dan eski kalmış serial verileri temizle.
        arduino.reset_input_buffer()

        return arduino

    except Exception as error:
        # Arduino bağlı değilse veya COM port hatalıysa burası çalışır.
        print("Arduino baglanti hatasi:", error)

        # Bağlantıyı sıfırla ki sonraki denemede yeniden bağlanmayı denesin.
        close_arduino()

        return None


# ============================================================
# ARDUINO'DAN KOMUT CEVABI OKUMA
# ============================================================

def read_arduino_response(command, wait_time=0.2):
    # Bu ortak fonksiyon Arduino'ya komut gönderir ve cevabını okur.
    #
    # Örnek komutlar:
    # temp     -> sıcaklık okur
    # humidity -> nem okur
    # pressure -> basınç okur
    # sensor   -> sensör tipini okur
    #
    # Bu fonksiyonu ayrı yazdık çünkü bu dört işlem de aynı mantıkla çalışıyor:
    # Komut gönder -> kısa bekle -> cevabı oku.

    try:
        board = get_arduino()

        # Arduino bağlantısı yoksa None döndür.
        if board is None:
            return None

        # Eski verileri temizle.
        board.reset_input_buffer()

        # Komutu Arduino'ya gönder.
        # \n önemli çünkü Arduino readStringUntil('\n') ile okuyor.
        board.write((command + "\n").encode())
        board.flush()

        # Arduino'nun cevap hazırlaması için kısa bekle.
        time.sleep(wait_time)

        # Arduino'dan gelen cevabı oku.
        response = board.readline().decode(errors="ignore").strip()

        # Terminalde ne geldiğini görmek için yazdırıyoruz.
        print("Arduino", command, "cevabi:", response)

        # Boş cevap geldiyse geçersiz kabul et.
        if response == "":
            return None

        return response

    except Exception as error:
        # Kablo çekilmişse veya bağlantı bozulmuşsa buraya düşer.
        print("Arduino okuma hatasi:", error)

        # Bağlantıyı kapatıp sıfırla.
        close_arduino()

        return None


# ============================================================
# ARDUINO'DAN GELEN DEĞERİ SAYIYA ÇEVİRME
# ============================================================

def parse_float_response(response):
    # Arduino'dan gelen veri metin olarak gelir.
    # Örnek: "26.8"
    # Bunu float sayıya çevirmemiz gerekir.
    #
    # Eğer cevap boşsa, nan ise veya sayıya çevrilemiyorsa None döndürür.

    if response is None:
        return None

    try:
        value = float(response)
    except ValueError:
        return None

    # nan veya sonsuz gibi geçersiz değerleri kabul etmiyoruz.
    if math.isnan(value) or math.isinf(value):
        return None

    return value


# ============================================================
# ARDUINO'YA LED MODU GÖNDERME
# ============================================================

def send_to_arduino(command):
    # Bu fonksiyon Arduino'ya LED modu gönderir.
    #
    # Kullanılan modlar:
    # normal -> LED'ler kapalı
    # cold   -> LED'ler yavaş yanıp söner
    # hot    -> LED'ler SOS alarm yapar

    try:
        board = get_arduino()

        if board is None:
            return "Arduino bagli degil"

        board.reset_input_buffer()

        # Komutu Arduino'ya gönder.
        board.write((command + "\n").encode())
        board.flush()

        # Arduino cevabı için kısa bekle.
        time.sleep(0.12)

        # Arduino cevabını oku.
        response = board.readline().decode(errors="ignore").strip()

        if response == "":
            response = "komut gonderildi: " + command

        return response

    except Exception as error:
        print("Arduino komut hatasi:", error)

        # Hata olursa bağlantıyı sıfırla.
        close_arduino()

        return "Arduino komutu gonderilemedi"


# ============================================================
# SICAKLIK OKUMA
# ============================================================

def read_temperature():
    # Arduino'dan sıcaklık okur.
    # Arduino tarafında temp komutu sensörden sıcaklığı okuyup geri gönderir.

    global last_valid_temperature

    response = read_arduino_response("temp", 0.2)
    temperature = parse_float_response(response)

    # Sıcaklık okunamadıysa None döndür.
    if temperature is None:
        return None

    # BME/BMP280 için bu proje oda sıcaklığı projesi.
    # -40 ile 85 dışındaki değerleri mantıksız kabul ediyoruz.
    if temperature < -40 or temperature > 85:
        print("Mantiksiz sicaklik yok sayildi:", temperature)
        return last_valid_temperature

    # Sensör bazen anlık saçma sıçrama yapabilir.
    # Örneğin 26'dan bir anda 70'e çıkması gerçekçi değil.
    # 15 dereceden büyük ani farkları filtreliyoruz.
    if last_valid_temperature is not None:
        difference = abs(temperature - last_valid_temperature)

        if difference > 15:
            print("Ani sicaklik ziplama yok sayildi:", temperature)
            return last_valid_temperature

    # Değer mantıklıysa son geçerli sıcaklık olarak kaydet.
    last_valid_temperature = temperature

    return temperature


# ============================================================
# NEM OKUMA
# ============================================================

def read_humidity():
    # Arduino'dan nem okur.
    #
    # BME280 sensörü nem okuyabilir.
    # BMP280 sensörü nem okuyamaz.
    # BMP280 varsa Arduino nan döndürür, biz de ekranda "Yok" gösteririz.

    response = read_arduino_response("humidity", 0.15)
    humidity = parse_float_response(response)

    if humidity is None:
        return None

    # Nem yüzdesi normalde 0 ile 100 arasında olur.
    if humidity < 0 or humidity > 100:
        return None

    return humidity


# ============================================================
# BASINÇ OKUMA
# ============================================================

def read_pressure():
    # Arduino'dan basınç okur.
    # BME280 ve BMP280 basınç okuyabilir.
    # Basınç hPa olarak gelir.

    response = read_arduino_response("pressure", 0.15)
    pressure = parse_float_response(response)

    if pressure is None:
        return None

    # hPa için mantıklı bir aralık kontrolü.
    if pressure < 300 or pressure > 1200:
        return None

    return pressure


# ============================================================
# SENSÖR ADINI OKUMA
# ============================================================

def read_sensor_name():
    # Arduino'ya hangi sensörün bulunduğunu sorar.
    # Arduino "BME280", "BMP280" veya "not found" döndürebilir.

    response = read_arduino_response("sensor", 0.1)

    if response is None:
        return "Bilinmiyor"

    if response == "BME280":
        return "BME280"

    if response == "BMP280":
        return "BMP280"

    return "Yok"


# ============================================================
# SICAKLIĞA GÖRE DURUM HESAPLAMA
# ============================================================

def calculate_alert_state(temperature):
    # Sıcaklık değerine göre sistem durumunu belirler.
    #
    # cold   -> 20°C altı
    # normal -> 20°C ile 28°C altı
    # hot    -> 28°C ve üstü

    if temperature < LOW_LIMIT:
        return "cold"

    if temperature >= HIGH_LIMIT:
        return "hot"

    return "normal"


def get_status_text(state):
    # Teknik state değerini kullanıcıya görünen yazıya çevirir.

    if state == "cold":
        return "Çok soğuk!"

    if state == "hot":
        return "Sıcaklık yüksek!"

    return "Normal"


def get_arduino_mode(state):
    # Web tarafındaki state değerini Arduino'ya gönderilecek moda çevirir.
    # Şu an state ve Arduino komutu aynı ama ayrı fonksiyon olması düzenli.

    if state == "cold":
        return "cold"

    if state == "hot":
        return "hot"

    return "normal"


# ============================================================
# WEB SAYFASI
# HTML + CSS + JAVASCRIPT
# ============================================================

HTML_PAGE = """
<!DOCTYPE html>
<html lang="tr">
<head>
    <meta charset="UTF-8">
    <title>Deniz Smart Climate Panel</title>

    <style>
        /*
            CSS BÖLÜMÜ
            Bu bölüm panelin tüm görsel tasarımını belirler.

            Normal durumda yeşil tema kullanılır.
            Soğuk alarmda mavi tema ve yanıp sönen arka plan kullanılır.
            Sıcak alarmda kırmızı tema ve yanıp sönen arka plan kullanılır.
        */

        body {
            margin: 0;
            min-height: 100vh;
            background: #ecfdf5;
            font-family: Arial, sans-serif;
            display: flex;
            justify-content: center;
            align-items: center;
            color: #111827;
        }

        /* Soğuk alarmda dış arka plan mavi yanıp söner. */
        body.cold-warning {
            animation: coldBackground 0.8s infinite;
        }

        /* Sıcak alarmda dış arka plan kırmızı yanıp söner. */
        body.hot-warning {
            animation: hotBackground 0.8s infinite;
        }

        @keyframes coldBackground {
            0% { background: #1e3a8a; }
            50% { background: #bfdbfe; }
            100% { background: #1e3a8a; }
        }

        @keyframes hotBackground {
            0% { background: #991b1b; }
            50% { background: #fecaca; }
            100% { background: #991b1b; }
        }

        /* Ana panel kutusu. */
        .box {
            width: 690px;
            max-width: calc(100vw - 40px);
            background: #ffffff;
            border: 2px solid #86efac;
            border-radius: 28px;
            padding: 24px;
            text-align: center;
            box-shadow: 0 18px 55px rgba(22, 163, 74, 0.18);
            transition: 0.3s ease;
        }

        /* Normal durumda ana kutu yeşil vurgu alır. */
        .box.normal-box {
            border-color: #22c55e;
            box-shadow: 0 18px 55px rgba(22, 163, 74, 0.22);
        }

        /* Soğuk durumda ana kutu mavi vurgu alır. */
        .box.cold-box {
            border-color: #3b82f6;
            box-shadow: 0 18px 60px rgba(37, 99, 235, 0.30);
        }

        /* Sıcak durumda ana kutu kırmızı vurgu alır. */
        .box.hot-box {
            border-color: #ef4444;
            box-shadow: 0 18px 60px rgba(220, 38, 38, 0.30);
        }

        h1 {
            margin: 0;
            color: #064e3b;
            font-size: 30px;
            letter-spacing: 0.2px;
        }

        .subtitle {
            margin: 8px 0 18px;
            color: #15803d;
            font-weight: bold;
            font-size: 14px;
        }

        .cold-box h1,
        .cold-box .subtitle {
            color: #1e3a8a;
        }

        .hot-box h1,
        .hot-box .subtitle {
            color: #7f1d1d;
        }

        /* Büyük sıcaklık kartı. */
        .temperature-card {
            background: #f0fdf4;
            border: 2px solid #22c55e;
            border-radius: 24px;
            padding: 21px;
            margin-bottom: 13px;
            transition: 0.3s ease;
        }

        .temperature-card.normal-card {
            background: #f0fdf4;
            border-color: #22c55e;
        }

        .temperature-card.cold-card {
            background: #eff6ff;
            border-color: #3b82f6;
        }

        .temperature-card.hot-card {
            background: #fef2f2;
            border-color: #ef4444;
        }

        .temp-label {
            font-size: 14px;
            font-weight: bold;
            color: #166534;
        }

        .cold-box .temp-label {
            color: #1e3a8a;
        }

        .hot-box .temp-label {
            color: #7f1d1d;
        }

        /* Büyük sıcaklık değeri. */
        .temp-value {
            font-size: 58px;
            font-weight: bold;
            margin: 8px 0;
        }

        .temp-value.normal-temp {
            color: #16a34a;
        }

        .temp-value.cold-temp {
            color: #2563eb;
        }

        .temp-value.hot-temp {
            color: #dc2626;
        }

        /* Normal / Çok soğuk / Sıcaklık yüksek rozeti. */
        .status {
            display: inline-block;
            font-size: 18px;
            font-weight: bold;
            padding: 8px 16px;
            border-radius: 999px;
            margin-top: 4px;
        }

        .status.normal {
            color: #166534;
            background: #dcfce7;
            border: 1px solid #86efac;
        }

        .status.cold {
            color: #1e3a8a;
            background: #dbeafe;
            border: 1px solid #93c5fd;
        }

        .status.hot {
            color: #7f1d1d;
            background: #fee2e2;
            border: 1px solid #fca5a5;
        }

        /* Küçük kartların grid yapısı. */
        .mini-grid {
            display: grid;
            gap: 11px;
            margin-bottom: 12px;
        }

        .grid-2 {
            grid-template-columns: repeat(2, 1fr);
        }

        .grid-3 {
            grid-template-columns: repeat(3, 1fr);
        }

        /* Nem, basınç, en düşük, ortalama, en yüksek kartları. */
        .mini-card {
            background: #f9fffb;
            border: 1px solid #bbf7d0;
            border-radius: 18px;
            padding: 13px 11px;
            transition: 0.3s ease;
        }

        .normal-box .mini-card {
            background: #f9fffb;
            border-color: #86efac;
        }

        .cold-box .mini-card {
            background: #f8fbff;
            border-color: #bfdbfe;
        }

        .hot-box .mini-card {
            background: #fffafa;
            border-color: #fecaca;
        }

        .mini-title {
            font-size: 12px;
            color: #15803d;
            font-weight: bold;
            margin-bottom: 7px;
        }

        .cold-box .mini-title {
            color: #2563eb;
        }

        .hot-box .mini-title {
            color: #dc2626;
        }

        .mini-value {
            font-size: 22px;
            color: #111827;
            font-weight: bold;
        }

        /*
            Sistem durumu satırı.
            Arduino bağlantısı, sensör tipi ve son okuma bilgisini tek satırda gösterir.
            Bunları ayrı kart yapmadık çünkü ana veri değiller.
        */
        .system-bar {
            background: #f0fdf4;
            border: 1px solid #bbf7d0;
            border-radius: 999px;
            padding: 9px 13px;
            margin-bottom: 11px;
            color: #166534;
            font-size: 13px;
            font-weight: bold;
            line-height: 1.5;
        }

        .cold-box .system-bar {
            background: #eff6ff;
            border-color: #bfdbfe;
            color: #1e3a8a;
        }

        .hot-box .system-bar {
            background: #fef2f2;
            border-color: #fecaca;
            color: #7f1d1d;
        }

        .system-good {
            color: #16a34a;
        }

        .system-bad {
            color: #dc2626;
        }

        /*
            Grafik kartı.
            Grafik artık panel açıldığından beri yapılan tüm ölçümleri gösterir.
            Küçük tutuldu çünkü büyük grafik ekranı fazla kaplıyordu.
        */
        .chart-card {
            background: #f9fffb;
            border: 1px solid #bbf7d0;
            border-radius: 18px;
            padding: 10px;
            margin-bottom: 12px;
        }

        .cold-box .chart-card {
            background: #f8fbff;
            border-color: #bfdbfe;
        }

        .hot-box .chart-card {
            background: #fffafa;
            border-color: #fecaca;
        }

        .chart-title {
            display: flex;
            justify-content: space-between;
            align-items: center;
            color: #166534;
            font-weight: bold;
            font-size: 13px;
            margin-bottom: 6px;
        }

        .cold-box .chart-title {
            color: #1e3a8a;
        }

        .hot-box .chart-title {
            color: #7f1d1d;
        }

        .chart-subtitle {
            color: #15803d;
            font-size: 12px;
            font-weight: bold;
        }

        .cold-box .chart-subtitle {
            color: #2563eb;
        }

        .hot-box .chart-subtitle {
            color: #dc2626;
        }

        canvas {
            width: 100%;
            height: 82px;
            border-radius: 12px;
            background: #ffffff;
        }

        /* Sesli alarm butonu. */
        button {
            color: white;
            border: none;
            border-radius: 15px;
            padding: 13px;
            font-size: 15px;
            cursor: pointer;
            width: 100%;
            margin-top: 2px;
            font-weight: bold;
            transition: 0.2s ease;
        }

        .normal-box button {
            background: #16a34a;
        }

        .normal-box button:hover {
            background: #15803d;
        }

        .cold-box button {
            background: #2563eb;
        }

        .cold-box button:hover {
            background: #1d4ed8;
        }

        .hot-box button {
            background: #dc2626;
        }

        .hot-box button:hover {
            background: #991b1b;
        }

        #voiceStatus {
            margin-top: 9px;
            color: #166534;
            font-weight: bold;
            font-size: 13px;
        }

        .cold-box #voiceStatus {
            color: #1e3a8a;
        }

        .hot-box #voiceStatus {
            color: #7f1d1d;
        }

        #message {
            margin-top: 10px;
            color: #15803d;
            font-weight: bold;
            font-size: 13px;
        }

        .cold-box #message {
            color: #2563eb;
        }

        .hot-box #message {
            color: #dc2626;
        }

        /* Küçük ekranlar için responsive düzen. */
        @media (max-width: 700px) {
            .box {
                width: calc(100vw - 34px);
                padding: 20px;
            }

            .grid-2,
            .grid-3 {
                grid-template-columns: 1fr;
            }

            .temp-value {
                font-size: 46px;
            }

            .system-bar {
                border-radius: 18px;
            }
        }
    </style>
</head>

<body>
    <!-- Ana panel kutusu -->
    <div class="box normal-box" id="mainBox">
        <h1>deniz smart climate panel</h1>
        <p class="subtitle">otomatik sıcaklık takip, led ve sesli uyarı sistemi</p>

        <!-- Büyük anlık sıcaklık kartı -->
        <div class="temperature-card normal-card" id="temperatureCard">
            <div class="temp-label">Anlık sıcaklık</div>
            <div class="temp-value normal-temp" id="temperature">--.-°C</div>
            <div class="status normal" id="status">Bekleniyor...</div>
        </div>

        <!-- Nem ve basınç kartları -->
        <div class="mini-grid grid-2">
            <div class="mini-card">
                <div class="mini-title">Nem</div>
                <div class="mini-value" id="humidityValue">--</div>
            </div>

            <div class="mini-card">
                <div class="mini-title">Basınç</div>
                <div class="mini-value" id="pressureValue">--</div>
            </div>
        </div>

        <!-- Oturum boyunca hesaplanan istatistikler -->
        <div class="mini-grid grid-3">
            <div class="mini-card">
                <div class="mini-title">En düşük</div>
                <div class="mini-value" id="minValue">--</div>
            </div>

            <div class="mini-card">
                <div class="mini-title">Ortalama</div>
                <div class="mini-value" id="avgValue">--</div>
            </div>

            <div class="mini-card">
                <div class="mini-title">En yüksek</div>
                <div class="mini-value" id="maxValue">--</div>
            </div>
        </div>

        <!-- Sistem durumu satırı -->
        <div class="system-bar">
            Arduino:
            <span id="arduinoValue" class="system-bad">Bekleniyor</span>
            <span> • </span>
            Sensör:
            <span id="sensorValue">--</span>
            <span> • </span>
            Son okuma:
            <span id="lastReadValue">--</span>
        </div>

        <!-- Küçük sıcaklık grafiği -->
        <div class="chart-card">
            <div class="chart-title">
                <span>Tüm ölçümler sıcaklık trendi</span>
                <span class="chart-subtitle">panel açıldığından beri</span>
            </div>
            <canvas id="temperatureChart" width="700" height="82"></canvas>
        </div>

        <!-- Sesli alarm butonu -->
        <button id="voiceButton" onclick="toggleVoiceAlarm()">
            Sesli Alarm Sistemini Aktif Et
        </button>

        <div id="voiceStatus">
            Sesli alarm: Kapalı
        </div>

        <p id="message">Panel hazır.</p>
    </div>

    <script>
        /*
            JAVASCRIPT BÖLÜMÜ

            Bu bölüm web sayfasının canlı çalışmasını sağlar.
            Her 1 saniyede Python'dan veri alır.
            Kartları günceller.
            Grafiği çizer.
            Renkleri değiştirir.
            Sesli uyarıyı yönetir.
        */

        // Python tarafındaki limitlerle aynı tutulmalı.
        const LOW_LIMIT = 20;
        const HIGH_LIMIT = 28;

        // Sesli alarm açık mı kapalı mı?
        let voiceEnabled = false;

        // En son hangi durum sesli söylendi?
        let lastSpokenState = null;

        // En son sesli söylenen sıcaklık.
        // 10°C fark kontrolü için kullanılır.
        let lastAnnouncedTemperature = null;

        // Güncel state ve sıcaklık.
        let currentState = null;
        let currentTemperature = null;

        // Panel açıldığından beri gelen tüm sıcaklık ölçümleri burada tutulur.
        let temperatureHistory = [];

        // Oturum istatistikleri için değerler.
        let allTemperatureCount = 0;
        let allTemperatureTotal = 0;
        let allTemperatureMin = null;
        let allTemperatureMax = null;

        // Bir veri isteği bitmeden yenisi başlamasın diye kullanılır.
        let isUpdating = false;

        function speak(text) {
            // Sesli alarm kapalıysa konuşma.
            if (!voiceEnabled) {
                return;
            }

            // Önceki konuşmayı kes.
            window.speechSynthesis.cancel();

            // Tarayıcının sesli okuma sistemi.
            let speechMessage = new SpeechSynthesisUtterance(text);

            // Türkçe seslendirme.
            speechMessage.lang = "tr-TR";

            // Konuşma hızı ve tonu.
            speechMessage.rate = 0.95;
            speechMessage.pitch = 1;

            // Metni sesli oku.
            window.speechSynthesis.speak(speechMessage);
        }

        function makeVoiceText(state, temperature) {
            // Sıcaklığı Türkçe daha doğal okunsun diye 26.8 yerine 26,8 yapıyoruz.
            let tempText = temperature.toFixed(1).replace(".", ",");

            if (state === "cold") {
                return tempText + " santigrat derece. Oda çok soğuk.";
            }

            if (state === "hot") {
                return tempText + " santigrat derece. Oda fazla sıcak.";
            }

            return tempText + " santigrat derece. Oda sıcaklığı normal.";
        }

        function toggleVoiceAlarm() {
            // Sesli alarm butonuna basınca çalışır.

            let button = document.getElementById("voiceButton");
            let voiceStatus = document.getElementById("voiceStatus");

            if (voiceEnabled === false) {
                // Sesli alarmı aç.
                voiceEnabled = true;

                button.innerText = "Sesli Alarm Sistemini Kapat";
                voiceStatus.innerText = "Sesli alarm: Açık";

                // O an sıcaklık zaten okunmuşsa referans olarak kaydet.
                if (currentState !== null && currentTemperature !== null) {
                    lastSpokenState = currentState;
                    lastAnnouncedTemperature = currentTemperature;

                    // Alarm açıldığı anda zaten soğuk veya sıcak durum varsa hemen söylesin.
                    if (currentState === "cold" || currentState === "hot") {
                        speak(makeVoiceText(currentState, currentTemperature));
                    } else {
                        speak("Sesli alarm aktif edildi");
                    }
                } else {
                    speak("Sesli alarm aktif edildi");
                }

            } else {
                // Sesli alarmı kapat.
                voiceEnabled = false;

                // Eski ses referanslarını sıfırla.
                lastSpokenState = null;
                lastAnnouncedTemperature = null;

                // Konuşuyorsa sustur.
                window.speechSynthesis.cancel();

                button.innerText = "Sesli Alarm Sistemini Aktif Et";
                voiceStatus.innerText = "Sesli alarm: Kapalı";
            }
        }

        function handleVoiceAlert(state, temperature) {
            /*
                Sesli uyarının ne zaman konuşacağını belirler.

                Konuşacağı durumlar:
                1) Normalden soğuğa geçerse
                2) Normalden sıcağa geçerse
                3) Soğuk/sıcaktan normale dönerse
                4) Son söylenen sıcaklıktan 10°C veya daha fazla fark oluşursa

                Konuşmayacağı durumlar:
                - Her derece değişiminde konuşmaz
                - 15 saniyede bir tekrar etmez
                - Normal durumda sürekli konuşmaz
            */

            if (!voiceEnabled) {
                return;
            }

            if (lastSpokenState === null) {
                lastSpokenState = state;
                lastAnnouncedTemperature = temperature;
                return;
            }

            let stateChanged = state !== lastSpokenState;
            let enteredWarningArea = stateChanged && (state === "cold" || state === "hot");
            let returnedToNormal = stateChanged && state === "normal";

            let temperatureChangedEnough = false;

            if (lastAnnouncedTemperature !== null) {
                let difference = Math.abs(temperature - lastAnnouncedTemperature);

                if (difference >= 10) {
                    temperatureChangedEnough = true;
                }
            }

            if (enteredWarningArea || returnedToNormal || temperatureChangedEnough) {
                speak(makeVoiceText(state, temperature));

                lastSpokenState = state;
                lastAnnouncedTemperature = temperature;

                return;
            }

            // Konuşmasa bile son durumu güncel tut.
            lastSpokenState = state;
        }

        function updateScreenByState(state) {
            // State değerine göre ekranın renklerini değiştirir.

            let mainBox = document.getElementById("mainBox");
            let temperatureCard = document.getElementById("temperatureCard");
            let temperatureText = document.getElementById("temperature");

            // Önce eski class'ları temizle.
            document.body.classList.remove("cold-warning", "hot-warning");

            mainBox.classList.remove("normal-box", "cold-box", "hot-box");
            temperatureCard.classList.remove("normal-card", "cold-card", "hot-card");
            temperatureText.classList.remove("normal-temp", "cold-temp", "hot-temp");

            if (state === "cold") {
                // 20°C altı: mavi alarm.
                document.body.classList.add("cold-warning");
                mainBox.classList.add("cold-box");
                temperatureCard.classList.add("cold-card");
                temperatureText.classList.add("cold-temp");

            } else if (state === "hot") {
                // 28°C ve üstü: kırmızı alarm.
                document.body.classList.add("hot-warning");
                mainBox.classList.add("hot-box");
                temperatureCard.classList.add("hot-card");
                temperatureText.classList.add("hot-temp");

            } else {
                // Normal aralık: yeşil tema.
                mainBox.classList.add("normal-box");
                temperatureCard.classList.add("normal-card");
                temperatureText.classList.add("normal-temp");
            }
        }

        function formatTemperature(value) {
            // Sıcaklığı ekranda 1 ondalık basamakla gösterir.

            if (value === null || value === undefined) {
                return "--";
            }

            return value.toFixed(1) + "°C";
        }

        function formatTime(date) {
            // Son okuma zamanını saat:dakika:saniye formatında gösterir.

            return date.toLocaleTimeString("tr-TR", {
                hour: "2-digit",
                minute: "2-digit",
                second: "2-digit"
            });
        }

        function updateEnvironmentCards(data) {
            // Nem ve basınç kartlarını günceller.

            if (data.humidity === null) {
                document.getElementById("humidityValue").innerText = "Yok";
            } else {
                document.getElementById("humidityValue").innerText = data.humidity.toFixed(1) + "%";
            }

            if (data.pressure === null) {
                document.getElementById("pressureValue").innerText = "Yok";
            } else {
                document.getElementById("pressureValue").innerText = data.pressure.toFixed(1) + " hPa";
            }

            // Sensör bilgisini sistem satırında gösterir.
            document.getElementById("sensorValue").innerText = data.sensor;
        }

        function updateConnectionInfo(isConnected, sensorName = "--") {
            // Arduino bağlantı durumunu ve son okuma saatini günceller.

            let arduinoValue = document.getElementById("arduinoValue");
            let sensorValue = document.getElementById("sensorValue");
            let lastReadValue = document.getElementById("lastReadValue");

            if (isConnected) {
                arduinoValue.innerText = "Bağlı";
                arduinoValue.className = "system-good";

                sensorValue.innerText = sensorName;
                lastReadValue.innerText = formatTime(new Date());
            } else {
                arduinoValue.innerText = "Koptu";
                arduinoValue.className = "system-bad";

                sensorValue.innerText = sensorName;
                lastReadValue.innerText = "Okunamıyor";
            }
        }

        function addTemperatureToHistory(temperature) {
            /*
                Yeni sıcaklık geldiğinde çalışır.

                Bu fonksiyon iki iş yapar:
                1) En düşük / ortalama / en yüksek değerleri günceller.
                2) Grafiğe yeni sıcaklık değerini ekler.

                Burada son 60 ölçüm kullanılmıyor.
                Panel açıldığından beri yapılan tüm ölçümler kullanılıyor.
            */

            allTemperatureCount++;
            allTemperatureTotal += temperature;

            if (allTemperatureMin === null || temperature < allTemperatureMin) {
                allTemperatureMin = temperature;
            }

            if (allTemperatureMax === null || temperature > allTemperatureMax) {
                allTemperatureMax = temperature;
            }

            temperatureHistory.push({
                value: temperature,
                time: new Date()
            });

            updateStatisticCards();
            drawTemperatureChart();
        }

        function updateStatisticCards() {
            // En düşük, ortalama ve en yüksek kartlarını günceller.
            // Ortalama = toplam sıcaklık / ölçüm sayısı.

            if (allTemperatureCount === 0) {
                document.getElementById("minValue").innerText = "--";
                document.getElementById("avgValue").innerText = "--";
                document.getElementById("maxValue").innerText = "--";
                return;
            }

            let avgValue = allTemperatureTotal / allTemperatureCount;

            document.getElementById("minValue").innerText = formatTemperature(allTemperatureMin);
            document.getElementById("avgValue").innerText = formatTemperature(avgValue);
            document.getElementById("maxValue").innerText = formatTemperature(allTemperatureMax);
        }

        function getChartColor() {
            // Grafiğin çizgi rengini o anki duruma göre belirler.

            if (currentState === "cold") {
                return "#2563eb";
            }

            if (currentState === "hot") {
                return "#dc2626";
            }

            return "#16a34a";
        }

        function drawTemperatureChart() {
            /*
                Sıcaklık grafiğini çizer.

                Grafik canvas kullanılarak çiziliyor.
                Panel açıldığından beri gelen tüm ölçümler çizilir.
                20°C alt sınır mavi kesikli çizgiyle gösterilir.
                28°C üst sınır kırmızı kesikli çizgiyle gösterilir.
            */

            let canvas = document.getElementById("temperatureChart");
            let ctx = canvas.getContext("2d");

            let width = canvas.width;
            let height = canvas.height;

            // Önce grafiği temizle.
            ctx.clearRect(0, 0, width, height);

            // Grafik arka planı.
            ctx.fillStyle = "#ffffff";
            ctx.fillRect(0, 0, width, height);

            // En az iki ölçüm yoksa çizgi çizilemez.
            if (temperatureHistory.length < 2) {
                ctx.fillStyle = "#166534";
                ctx.font = "13px Arial";
                ctx.fillText("Grafik için veri bekleniyor...", 18, 48);
                return;
            }

            let paddingLeft = 42;
            let paddingRight = 16;
            let paddingTop = 10;
            let paddingBottom = 14;

            let values = temperatureHistory.map(item => item.value);

            // Grafik aralığını belirlerken hem gerçek değerleri hem de limitleri dahil ediyoruz.
            let minValue = Math.min(...values, LOW_LIMIT);
            let maxValue = Math.max(...values, HIGH_LIMIT);

            minValue = Math.floor(minValue - 1);
            maxValue = Math.ceil(maxValue + 1);

            // Grafik çok sıkışık görünmesin diye minimum dikey aralık oluşturuyoruz.
            if (maxValue - minValue < 6) {
                let center = (maxValue + minValue) / 2;
                minValue = Math.floor(center - 3);
                maxValue = Math.ceil(center + 3);
            }

            function getX(index) {
                // Ölçüm sırasına göre yatay konum hesaplar.
                let usableWidth = width - paddingLeft - paddingRight;
                return paddingLeft + (index / (temperatureHistory.length - 1)) * usableWidth;
            }

            function getY(value) {
                // Sıcaklık değerine göre dikey konum hesaplar.
                let usableHeight = height - paddingTop - paddingBottom;
                return height - paddingBottom - ((value - minValue) / (maxValue - minValue)) * usableHeight;
            }

            let range = maxValue - minValue;
            let degreeStep = 1;

            // Aralık büyürse derece çizgileri çok kalabalık olmasın diye 2'şer artır.
            if (range > 10) {
                degreeStep = 2;
            }

            ctx.lineWidth = 1;
            ctx.font = "10px Arial";

            let firstDegree = Math.ceil(minValue / degreeStep) * degreeStep;
            let lastDegree = Math.floor(maxValue / degreeStep) * degreeStep;

            // Yatay derece çizgileri.
            for (let degree = firstDegree; degree <= lastDegree; degree += degreeStep) {
                let y = getY(degree);

                ctx.strokeStyle = "rgba(34, 197, 94, 0.18)";
                ctx.setLineDash([]);

                ctx.beginPath();
                ctx.moveTo(paddingLeft, y);
                ctx.lineTo(width - paddingRight, y);
                ctx.stroke();

                ctx.fillStyle = "#15803d";
                ctx.fillText(degree + "°", 12, y + 3);
            }

            // Alt ve üst limit çizgileri kesikli çizilir.
            ctx.setLineDash([5, 4]);

            let lowY = getY(LOW_LIMIT);
            ctx.strokeStyle = "#2563eb";
            ctx.lineWidth = 1.4;
            ctx.beginPath();
            ctx.moveTo(paddingLeft, lowY);
            ctx.lineTo(width - paddingRight, lowY);
            ctx.stroke();

            let highY = getY(HIGH_LIMIT);
            ctx.strokeStyle = "#dc2626";
            ctx.lineWidth = 1.4;
            ctx.beginPath();
            ctx.moveTo(paddingLeft, highY);
            ctx.lineTo(width - paddingRight, highY);
            ctx.stroke();

            ctx.setLineDash([]);

            // Sıcaklık trend çizgisi.
            ctx.strokeStyle = getChartColor();
            ctx.lineWidth = 2.4;
            ctx.beginPath();

            temperatureHistory.forEach((item, index) => {
                let x = getX(index);
                let y = getY(item.value);

                if (index === 0) {
                    ctx.moveTo(x, y);
                } else {
                    ctx.lineTo(x, y);
                }
            });

            ctx.stroke();

            // Son ölçüm noktasını belirgin göster.
            let lastIndex = temperatureHistory.length - 1;
            let lastItem = temperatureHistory[lastIndex];

            ctx.fillStyle = getChartColor();
            ctx.beginPath();
            ctx.arc(getX(lastIndex), getY(lastItem.value), 4, 0, Math.PI * 2);
            ctx.fill();

            // Son sıcaklığı grafiğin üstüne yaz.
            ctx.fillStyle = "#064e3b";
            ctx.font = "11px Arial";
            ctx.fillText("Son: " + formatTemperature(lastItem.value), paddingLeft, 11);
        }

        function updatePanel() {
            /*
                Web panelin ana güncelleme fonksiyonu.

                Her 1 saniyede bir /temperature adresine gider.
                Python'dan JSON veri alır.
                Ekrandaki tüm değerleri günceller.
            */

            if (isUpdating) {
                return;
            }

            isUpdating = true;

            fetch("/temperature")
                .then(response => response.json())
                .then(data => {
                    if (data.temperature === null) {
                        // Arduino'dan sıcaklık okunamadıysa hata ekranı göster.
                        document.getElementById("temperature").innerText = "--.-°C";
                        document.getElementById("status").innerText = data.status;
                        document.getElementById("status").className = "status hot";
                        document.getElementById("message").innerText = data.message;

                        document.getElementById("humidityValue").innerText = "--";
                        document.getElementById("pressureValue").innerText = "--";

                        updateConnectionInfo(false, data.sensor);
                        updateScreenByState("hot");

                        return;
                    }

                    // Güncel verileri kaydet.
                    currentState = data.state;
                    currentTemperature = data.temperature;

                    // Sıcaklık kartını güncelle.
                    document.getElementById("temperature").innerText = data.temperature.toFixed(1) + "°C";
                    document.getElementById("status").innerText = data.status;
                    document.getElementById("status").className = "status " + data.state;

                    // Sistem mesajını güncelle.
                    document.getElementById("message").innerText = data.message;

                    // Diğer kartları güncelle.
                    updateEnvironmentCards(data);
                    updateConnectionInfo(true, data.sensor);

                    // Renkleri güncelle.
                    updateScreenByState(data.state);

                    // İstatistik ve grafiği güncelle.
                    addTemperatureToHistory(data.temperature);

                    // Sesli uyarı gerekiyorsa çalıştır.
                    handleVoiceAlert(data.state, data.temperature);
                })
                .catch(() => {
                    // Web bağlantı hatası.
                    document.getElementById("temperature").innerText = "--.-°C";
                    document.getElementById("status").innerText = "Site hatası";
                    document.getElementById("status").className = "status hot";
                    document.getElementById("message").innerText = "Site bağlantı hatası.";

                    document.getElementById("humidityValue").innerText = "--";
                    document.getElementById("pressureValue").innerText = "--";

                    updateConnectionInfo(false, "Bilinmiyor");
                    updateScreenByState("hot");
                })
                .finally(() => {
                    isUpdating = false;
                });
        }

        // Sayfa açılır açılmaz ilk ölçümü al.
        updatePanel();

        // Her 1 saniyede bir ölçüm al.
        setInterval(updatePanel, 1000);
    </script>
</body>
</html>
"""


# ============================================================
# FLASK ROUTE'LARI
# ============================================================

@app.route("/")
def home():
    # Ana web sayfasını döndürür.
    return render_template_string(HTML_PAGE)


@app.route("/temperature")
def temperature():
    # Web sayfası her saniye bu route'a istek atar.
    # Bu fonksiyon Arduino'dan verileri alıp JSON olarak web sayfasına gönderir.

    global last_sent_mode

    try:
        # Önce sıcaklık okunur.
        temperature_value = read_temperature()

        # Sıcaklık okunamazsa sistem bağlantı hatası kabul eder.
        if temperature_value is None:
            return jsonify({
                "temperature": None,
                "humidity": None,
                "pressure": None,
                "sensor": "Yok",
                "connected": False,
                "state": "hot",
                "status": "Bağlantı hatası",
                "message": "Arduino'dan sıcaklık okunamadı."
            })

        # Sıcaklık başarılıysa diğer sensör verilerini oku.
        humidity_value = read_humidity()
        pressure_value = read_pressure()
        sensor_name = read_sensor_name()

        # Sıcaklığa göre sistem durumunu hesapla.
        state = calculate_alert_state(temperature_value)

        # Ekranda görünecek durum yazısı.
        status_text = get_status_text(state)

        # Arduino'ya gönderilecek LED modu.
        desired_mode = get_arduino_mode(state)

        message = "Sıcaklık okundu."

        # Arduino'ya aynı modu sürekli göndermiyoruz.
        # Sadece mod değiştiyse komut gönderiyoruz.
        if desired_mode != last_sent_mode:
            arduino_response = send_to_arduino(desired_mode)
            last_sent_mode = desired_mode
            message = "Arduino modu güncellendi: " + arduino_response

        # Web sayfasına JSON veri gönder.
        return jsonify({
            "temperature": temperature_value,
            "humidity": humidity_value,
            "pressure": pressure_value,
            "sensor": sensor_name,
            "connected": True,
            "state": state,
            "status": status_text,
            "message": message
        })

    except Exception as error:
        # Büyük Python hatası olursa bağlantıyı sıfırla.
        print("Temperature route hatasi:", error)
        close_arduino()

        return jsonify({
            "temperature": None,
            "humidity": None,
            "pressure": None,
            "sensor": "Yok",
            "connected": False,
            "state": "hot",
            "status": "Python hatası",
            "message": "Python tarafında hata oluştu: " + str(error)
        })


# ============================================================
# PROGRAM BAŞLANGICI
# ============================================================

if __name__ == "__main__":
    # Terminalde bilgi yazdırır.
    print("Deniz Smart Climate Panel basladi")
    print("Tarayicida ac: http://127.0.0.1:8000")

    # Flask server 8000 portunda çalışır.
    # use_reloader=False önemli çünkü Arduino bağlantısı varken Flask'ın iki kere açılmasını istemiyoruz.
    app.run(debug=False, use_reloader=False, port=8000)