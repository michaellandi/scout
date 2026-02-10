// S.C.O.U.T. — Servo-Controlled Observation Unit Tracker
// Arduino firmware for pan/tilt servo control via serial

#include <Servo.h>

Servo panServo;
Servo tiltServo;
const int panPin = 9;
const int tiltPin = 10;

const int moveDelay = 2;  // ms between each degree of movement

void smoothMove(Servo &servo, int target) {
  int current = servo.read();
  int step = (target > current) ? 1 : -1;
  while (current != target) {
    current += step;
    servo.write(current);
    delay(moveDelay);
  }
}

void setup() {
  Serial.begin(9600);
  panServo.attach(panPin);
  tiltServo.attach(tiltPin);
  panServo.write(90);
  tiltServo.write(20);
}

void loop() {
  if (Serial.available() > 0) {
    String input = Serial.readStringUntil('\n');
    input.trim();

    if (input.startsWith("POS")) {
      Serial.print("Pan: ");
      Serial.print(panServo.read());
      Serial.print("  Tilt: ");
      Serial.print(tiltServo.read());
      Serial.println(" degrees");
    } else if (input.startsWith("P")) {
      int angle = input.substring(1).toInt();
      if (angle >= 0 && angle <= 180) {
        smoothMove(panServo, angle);
        Serial.print("Pan moved to ");
        Serial.print(angle);
        Serial.println(" degrees");
      } else {
        Serial.println("Error: enter a value between 0 and 180");
      }
    } else if (input.startsWith("T")) {
      int angle = input.substring(1).toInt();
      if (angle >= 0 && angle <= 180) {
        smoothMove(tiltServo, angle);
        Serial.print("Tilt moved to ");
        Serial.print(angle);
        Serial.println(" degrees");
      } else {
        Serial.println("Error: enter a value between 0 and 180");
      }
    }
  }
}
