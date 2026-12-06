#pragma once

#include <ESP32Servo.h>
#include <SETTINGS.h>

// Clamp a command angle to the canonical SERVO_MIN_ANGLE..SERVO_MAX_ANGLE
// travel. All callers (parser included) use this before driving hardware.
int clampServoAngle(int angle);

void initServo();
void moveServo(int pin, int angle);
