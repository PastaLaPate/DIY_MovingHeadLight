#pragma once

#define HTTP_PORT 80
#define UDP_PORT 6455

// Debug: log every packet on serial. Each logged packet blocks the async
// task for milliseconds (115200 baud), so keep this OFF for shows.
// #define MH_DEBUG

// SERVOS
#define TOP_SERVO_PIN 12
#define BASE_SERVO_PIN 14

// Canonical servo travel: command angles are degrees in this range, and the
// endpoints map onto the pulse widths the servo expects. Change these
// together when swapping to a servo model with a different range.
#define SERVO_MIN_ANGLE 0
#define SERVO_MAX_ANGLE 180
#define SERVO_MIN_PULSE_US 500
#define SERVO_MAX_PULSE_US 2500

// LED Pins
#define RED_PIN 25
#define GREEN_PIN 26
#define BLUE_PIN 27

// The PWM resolution defines the canonical color domain 0..LED_MAX_VALUE.
// Command colors are in these units; normalize to 0..1 by dividing by
// LED_MAX_VALUE (the same limits are advertised at /config).
#define PWM_RESOLUTION 8
#define LED_MAX_VALUE ((1 << PWM_RESOLUTION) - 1)
