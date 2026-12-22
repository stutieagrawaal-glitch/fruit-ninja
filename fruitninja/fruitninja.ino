
#include <Wire.h>

#define BUTTON_PIN 4
#define BUZZER_PIN 18
#define MPU_ADDR 0x68

bool lastButtonState = HIGH;
unsigned long lastButtonTime = 0;

int16_t readWord() {
  int16_t highByte = Wire.read();
  int16_t lowByte = Wire.read();
  return (int16_t)((highByte << 8) | lowByte);
}

void setup() {
  Serial.begin(115200);

  pinMode(BUTTON_PIN, INPUT_PULLUP);
  pinMode(BUZZER_PIN, OUTPUT);

  Wire.begin(21, 22);

  // Wake sensor
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(0x6B);
  Wire.write(0x01);
  Wire.endTransmission();

  delay(100);

  // Accelerometer: +/- 8g
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(0x1C);
  Wire.write(0x10);
  Wire.endTransmission();

  // Gyroscope: +/- 500 degrees/sec
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(0x1B);
  Wire.write(0x08);
  Wire.endTransmission();

  Serial.println("ESP32 READY!");
}

void loop() {
  // Read 14 sensor bytes
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(0x3B);
  Wire.endTransmission(false);

  Wire.requestFrom(MPU_ADDR, 14);

  if (Wire.available() == 14) {
    int16_t ax = readWord();
    int16_t ay = readWord();
    int16_t az = readWord();

    readWord(); // Temperature

    int16_t gx = readWord();
    int16_t gy = readWord();
    int16_t gz = readWord();

    bool buttonState = digitalRead(BUTTON_PIN);

    Serial.print("D,");
    Serial.print(ax); Serial.print(",");
    Serial.print(ay); Serial.print(",");
    Serial.print(az); Serial.print(",");
    Serial.print(gx); Serial.print(",");
    Serial.print(gy); Serial.print(",");
    Serial.print(gz); Serial.print(",");
    Serial.println(buttonState == LOW ? 1 : 0);

    if (lastButtonState == HIGH &&
        buttonState == LOW &&
        millis() - lastButtonTime > 250) {
      lastButtonTime = millis();
    }

    lastButtonState = buttonState;
  }

  // Receive buzzer command from Python
  if (Serial.available()) {
    String command = Serial.readStringUntil('\n');
    command.trim();

    if (command == "BEEP") {
      tone(BUZZER_PIN, 1200, 120);
    }
  }

  delay(20);
}
