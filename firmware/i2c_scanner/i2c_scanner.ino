#include <Wire.h>

// Neuroboard S3 (ESP32-S3) default I2C pins (ESP32-S3 has no GPIO 22)
constexpr int I2C_SDA_PIN = 4;
constexpr int I2C_SCL_PIN = 5;
constexpr uint32_t I2C_CLOCK_HZ = 100000;  // 100 kHz standard mode for breadboard bring-up
constexpr uint32_t SCAN_INTERVAL_MS = 5000;

constexpr uint8_t MPU6050_REG_WHO_AM_I = 0x75;

const char* identifyDevice(uint8_t address) {
  switch (address) {
    case 0x68:
      return "MPU6050 (AD0=LOW / default)";
    case 0x69:
      return "MPU6050 (AD0=HIGH)";
    case 0x3C:
      return "SSD1306 OLED (default)";
    case 0x3D:
      return "SSD1306 OLED (alternate)";
    default:
      return "Unknown I2C device";
  }
}

bool readWhoAmI(uint8_t address, uint8_t* outValue) {
  Wire.beginTransmission(address);
  Wire.write(MPU6050_REG_WHO_AM_I);
  if (Wire.endTransmission(false) != 0) {
    return false;
  }

  if (Wire.requestFrom((int)address, 1) != 1) {
    return false;
  }

  *outValue = Wire.read();
  return true;
}

void printHexByte(uint8_t value) {
  Serial.print("0x");
  if (value < 0x10) {
    Serial.print('0');
  }
  Serial.print(value, HEX);
}

void setup() {
  Serial.begin(115200);
  // Wait briefly for native USB CDC enumeration without blocking forever headless
  unsigned long serialWaitStart = millis();
  while (!Serial && (millis() - serialWaitStart) < 3000) {
    delay(10);
  }
  delay(200);

  Wire.begin(I2C_SDA_PIN, I2C_SCL_PIN);
  Wire.setClock(I2C_CLOCK_HZ);

  Serial.println();
  Serial.println("========================================");
  Serial.println("Stage 1: Neuroboard S3 (ESP32-S3) I2C Bus Scanner");
  Serial.print("SDA: GPIO ");
  Serial.print(I2C_SDA_PIN);
  Serial.print(" | SCL: GPIO ");
  Serial.print(I2C_SCL_PIN);
  Serial.print(" | Clock: ");
  Serial.print(I2C_CLOCK_HZ / 1000);
  Serial.println(" kHz");
  Serial.println("========================================");
}

void loop() {
  uint8_t foundCount = 0;
  bool hasImu = false;
  bool hasOled = false;

  Serial.println("\nScanning I2C addresses (0x08 - 0x77)...");

  for (uint8_t addr = 0x08; addr <= 0x77; ++addr) {
    Wire.beginTransmission(addr);
    uint8_t error = Wire.endTransmission();

    if (error == 0) {
      ++foundCount;
      Serial.print("  Found ");
      printHexByte(addr);
      Serial.print(" -> ");
      Serial.print(identifyDevice(addr));

      if (addr == 0x68 || addr == 0x69) {
        hasImu = true;
        uint8_t whoAmI = 0;
        if (readWhoAmI(addr, &whoAmI)) {
          Serial.print(" | WHO_AM_I = ");
          printHexByte(whoAmI);
          if (whoAmI == 0x68) {
            Serial.print(" (standard MPU6050)");
          } else {
            Serial.print(" (non-standard/clone ID; may affect Adafruit_MPU6050)");
          }
        } else {
          Serial.print(" | WHO_AM_I read failed");
        }
      } else if (addr == 0x3C || addr == 0x3D) {
        hasOled = true;
      }

      Serial.println();
    } else if (error == 4) {
      Serial.print("  Warning: Unknown bus error at ");
      printHexByte(addr);
      Serial.println();
    }
  }

  Serial.println("--- Scan Summary ---");
  Serial.print("Total devices found: ");
  Serial.println(foundCount);
  Serial.print("Stage 1 Check -> MPU6050: ");
  Serial.print(hasImu ? "[OK]" : "[MISSING]");
  Serial.print(" | SSD1306 OLED: ");
  Serial.println(hasOled ? "[OK]" : "[MISSING]");

  if (foundCount == 0) {
    Serial.println("Troubleshooting: No I2C devices detected. Check 3.3V power, common GND, and SDA/SCL wiring.");
  }

  delay(SCAN_INTERVAL_MS);
}
