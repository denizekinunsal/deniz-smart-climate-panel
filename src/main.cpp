// Arduino temel kütüphanesi.
#include <Arduino.h>

// I2C haberleşme için kullanıyoruz.
// BME/BMP280 sensörü SDA/SCL üzerinden çalışıyor.
#include <Wire.h>

// BME280 sensörü için kütüphane.
// BME280 sıcaklık + basınç + nem okuyabilir.
#include <Adafruit_BME280.h>

// BMP280 sensörü için kütüphane.
// BMP280 sıcaklık + basınç okuyabilir, nem okuyamaz.
#include <Adafruit_BMP280.h>


// BME280 sensör nesnesi.
Adafruit_BME280 bme;

// BMP280 sensör nesnesi.
Adafruit_BMP280 bmp;


// Hangi sensör bulunduğunu tutar.
// 0 = sensör yok
// 1 = BME280
// 2 = BMP280
int sensorType = 0;


// LED modülündeki 8 LED'in Arduino pinleri.
// LED1 D2, LED2 D3 ... LED8 D9.
int leds[] = {2, 3, 4, 5, 6, 7, 8, 9};

// Toplam LED sayısı.
int ledCount = 8;


// Arduino'nun o anki çalışma modu.
// normal = LED kapalı
// cold = yavaş yanıp sönme
// hot = SOS alarm
// manual = elle test modu
String mode = "normal";


// Animasyon hızının temel değeri.
// SOS ve blink zamanlamasında kullanılır.
unsigned long speedMs = 250;

// Son animasyon zamanını tutar.
unsigned long lastAnimTime = 0;

// Soğuk modda LED açık mı kapalı mı bilgisini tutar.
bool blinkState = false;

// SOS animasyonunda hangi adımda olduğumuzu tutar.
int sosStep = 0;


// SOS deseninin süre birimleri.
// 1 = kısa, 3 = uzun, 6 = bekleme.
int sosUnits[] = {
  1, 1, 1, 1, 1, 3,
  3, 1, 3, 1, 3, 3,
  1, 1, 1, 1, 1, 6
};


// SOS deseninde her adımda LED açık mı kapalı mı?
bool sosStates[] = {
  true, false, true, false, true, false,
  true, false, true, false, true, false,
  true, false, true, false, true, false
};


void allOff() {
  // Tüm LED'leri kapatır.
  // LED modülünde COM GND'ye bağlı olduğu için LOW = kapalı.
  for (int i = 0; i < ledCount; i++) {
    digitalWrite(leds[i], LOW);
  }
}


void allOn() {
  // Tüm LED'leri açar.
  // LED modülünde COM GND'ye bağlı olduğu için HIGH = açık.
  for (int i = 0; i < ledCount; i++) {
    digitalWrite(leds[i], HIGH);
  }
}


bool startSensor() {
  // Önce BME280 sensörünü 0x76 adresinde deniyoruz.
  if (bme.begin(0x76)) {
    sensorType = 1;
    return true;
  }

  // BME280 bazı modüllerde 0x77 adresinde olabilir.
  if (bme.begin(0x77)) {
    sensorType = 1;
    return true;
  }

  // BME bulunmazsa BMP280'i 0x76 adresinde deniyoruz.
  if (bmp.begin(0x76)) {
    sensorType = 2;
    return true;
  }

  // BMP280 bazı modüllerde 0x77 adresinde olabilir.
  if (bmp.begin(0x77)) {
    sensorType = 2;
    return true;
  }

  // Hiç sensör bulunamazsa sensorType 0 kalır.
  sensorType = 0;
  return false;
}


float readTemperature() {
  // Eğer BME280 bulunduysa BME'den sıcaklık oku.
  if (sensorType == 1) {
    return bme.readTemperature();
  }

  // Eğer BMP280 bulunduysa BMP'den sıcaklık oku.
  if (sensorType == 2) {
    return bmp.readTemperature();
  }

  // Sensör yoksa nan döndür.
  return NAN;
}


float readHumidity() {
  // Nem sadece BME280'de vardır.
  if (sensorType == 1) {
    return bme.readHumidity();
  }

  // BMP280 nem ölçemez.
  return NAN;
}


float readPressure() {
  // BME280 basınç değerini Pascal verir.
  // 100'e bölüp hPa yapıyoruz.
  if (sensorType == 1) {
    return bme.readPressure() / 100.0;
  }

  // BMP280 de basınç okuyabilir.
  if (sensorType == 2) {
    return bmp.readPressure() / 100.0;
  }

  // Sensör yoksa nan döndür.
  return NAN;
}


void startColdMode() {
  // Soğuk mod başlar.
  // LED'ler yavaş yavaş yanıp söner.
  mode = "cold";
  blinkState = false;
  lastAnimTime = 0;
  allOff();
}


void startHotMode() {
  // Sıcak mod başlar.
  // LED'ler SOS alarm deseni yapar.
  mode = "hot";
  sosStep = 0;
  lastAnimTime = 0;
  allOff();
}


void startNormalMode() {
  // Normal modda LED'ler kapanır.
  mode = "normal";
  allOff();
}


void updateColdMode() {
  // Soğuk mod animasyonu.
  // Tüm LED'ler yavaşça açılıp kapanır.
  unsigned long now = millis();

  if (lastAnimTime == 0 || now - lastAnimTime >= speedMs * 3) {
    blinkState = !blinkState;

    if (blinkState) {
      allOn();
    } else {
      allOff();
    }

    lastAnimTime = now;
  }
}


void updateHotMode() {
  // Sıcak mod animasyonu.
  // SOS ritmine göre LED'leri yakar söndürür.
  unsigned long now = millis();
  unsigned long duration = sosUnits[sosStep] * speedMs;

  if (lastAnimTime == 0 || now - lastAnimTime >= duration) {
    if (sosStates[sosStep]) {
      allOn();
    } else {
      allOff();
    }

    lastAnimTime = now;
    sosStep++;

    // SOS deseni bitince başa döner.
    if (sosStep >= 18) {
      sosStep = 0;
    }
  }
}


void updateAnimation() {
  // Arduino loop içinde sürekli çağrılır.
  // O anki moda göre LED animasyonunu günceller.
  if (mode == "cold") {
    updateColdMode();
  } else if (mode == "hot") {
    updateHotMode();
  }
}


void printFloatValue(float value) {
  // Sensör değeri okunamadıysa nan yazdırır.
  if (isnan(value)) {
    Serial.println("nan");
  } else {
    // Değeri 1 ondalık basamakla gönderir.
    Serial.println(value, 1);
  }
}


void handleCommand(String command) {
  // Python'dan gelen komutu temizliyoruz.
  command.trim();

  if (command == "temp") {
    // Python sıcaklık istediğinde burası çalışır.
    float temperature = readTemperature();
    printFloatValue(temperature);
  }

  else if (command == "humidity") {
    // Nem değeri istenirse burası çalışır.
    // BMP280 varsa nan döner.
    float humidity = readHumidity();
    printFloatValue(humidity);
  }

  else if (command == "pressure") {
    // Basınç değeri istenirse burası çalışır.
    float pressure = readPressure();
    printFloatValue(pressure);
  }

  else if (command == "sensor") {
    // Hangi sensör bağlı bilgisini gönderir.
    if (sensorType == 1) {
      Serial.println("BME280");
    } else if (sensorType == 2) {
      Serial.println("BMP280");
    } else {
      Serial.println("not found");
    }
  }

  else if (command == "cold") {
    // Python 15 derecenin altını algılarsa cold gönderir.
    // Arduino LED'leri mavi yapamaz çünkü LED modülü tek renk.
    // Ama LED'leri yavaş yanıp söndürür.
    startColdMode();
    Serial.println("cold mode");
  }

  else if (command == "hot") {
    // Python 28 derece ve üstünü algılarsa hot gönderir.
    // Arduino SOS alarm animasyonu başlatır.
    startHotMode();
    Serial.println("hot mode");
  }

  else if (command == "normal") {
    // 15-28 arası normal mod.
    // LED'ler kapanır.
    startNormalMode();
    Serial.println("normal mode");
  }

  else if (command == "all_on") {
    // Test için tüm LED'leri açar.
    mode = "manual";
    allOn();
    Serial.println("all on");
  }

  else if (command == "all_off") {
    // Test için tüm LED'leri kapatır.
    startNormalMode();
    Serial.println("all off");
  }

  else if (command == "sos") {
    // Test için SOS animasyonunu başlatır.
    startHotMode();
    Serial.println("sos test");
  }

  else if (command == "blink") {
    // Test için blink animasyonunu başlatır.
    startColdMode();
    Serial.println("blink test");
  }

  else if (command.startsWith("speed_")) {
    // Animasyon hızını değiştirmek için kullanılır.
    // Örnek: speed_150
    speedMs = command.substring(6).toInt();

    // Çok hızlı olmasın diye alt sınır.
    if (speedMs < 50) {
      speedMs = 50;
    }

    // Çok yavaş olmasın diye üst sınır.
    if (speedMs > 1000) {
      speedMs = 1000;
    }

    Serial.println("speed ok");
  }

  else {
    // Bilinmeyen komut gelirse.
    Serial.println("unknown command");
  }
}


void setup() {
  // Seri haberleşmeyi başlatır.
  Serial.begin(9600);

  // Serial okuma bekleme süresi.
  Serial.setTimeout(20);

  // LED pinlerini çıkış olarak ayarlıyoruz.
  for (int i = 0; i < ledCount; i++) {
    pinMode(leds[i], OUTPUT);
    digitalWrite(leds[i], LOW);
  }

  // I2C haberleşmeyi başlatır.
  Wire.begin();

  // Sensörü başlatmayı dener.
  bool sensorStarted = startSensor();

  // Sensör durumunu Serial Monitor'e yazar.
  if (sensorStarted) {
    if (sensorType == 1) {
      Serial.println("BME280 ready");
    } else if (sensorType == 2) {
      Serial.println("BMP280 ready");
    }
  } else {
    Serial.println("BME/BMP280 not found");
  }
}


void loop() {
  // Python'dan komut geldiyse oku.
  if (Serial.available() > 0) {
    String command = Serial.readStringUntil('\n');
    handleCommand(command);
  }

  // LED animasyonlarını sürekli güncelle.
  // delay kullanmadığımız için Arduino komut almaya devam edebilir.
  updateAnimation();
}