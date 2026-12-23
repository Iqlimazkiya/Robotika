// Penjaga Motor - terima "<arah><pwm>\n", contoh: F200, L180, S0
const int KIRI_A = 22, KIRI_B = 23, KIRI_EN = 21;
const int KANAN_A = 17, KANAN_B = 18, KANAN_EN = 16;
unsigned long terakhir = 0;

void roda(int a, int b, int en, int arah, int pwm) {
  digitalWrite(a, arah > 0);
  digitalWrite(b, arah < 0);
  analogWrite(en, arah == 0 ? 0 : pwm);
}

void gerak(int kiri, int kanan, int pwm) {
  roda(KIRI_A, KIRI_B, KIRI_EN, kiri, pwm);
  roda(KANAN_A, KANAN_B, KANAN_EN, kanan, pwm);
}

void setup() {
  Serial.begin(115200);
  Serial.setTimeout(20);
  int pin[] = {KIRI_A, KIRI_B, KIRI_EN, KANAN_A, KANAN_B, KANAN_EN};
  for (int p : pin) pinMode(p, OUTPUT);
  gerak(0, 0, 0);
}

void loop() {
  if (Serial.available()) {
    String s = Serial.readStringUntil('\n');
    if (s.length() > 0) {
      terakhir = millis();
      char c = s[0];
      int pwm = constrain(s.substring(1).toInt(), 0, 255);
      if      (c == 'F') gerak(1, 1, pwm);
      else if (c == 'B') gerak(-1, -1, pwm);
      else if (c == 'L') gerak(-1, 1, pwm);
      else if (c == 'R') gerak(1, -1, pwm);
      else               gerak(0, 0, 0);
    }
  }
  if (millis() - terakhir > 1000) gerak(0, 0, 0);   // pengaman
}