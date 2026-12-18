# Cardputer Logger v0.1.4 — read-only API

Connect to AFP-SUBZERO (WPA2 password AFP-SZ-2026, change the compile-time AFP_SUBZERO_AP_PASSWORD before shared use). Default ESP32 AP address: 192.168.4.1. One station. No Internet required.

GET /api/info, /api/status, /api/measurements. All timestamps are logger monotonic milliseconds, not UTC. Sequence counts published snapshots, not individual sensor reads. Check each channel's sample_ms and valid flag; invalid measurements are null. Power uses V, A, W; temperatures use degrees Celsius. SD CSV remains the full-resolution record. The logger still automatically starts recording at boot if SD is available; S toggles recording. No remote mutation endpoints yet.

HTTP runs in a separate FreeRTOS task and copies a bounded snapshot under a short critical section. No HTTP handler accesses I2C or SD. Radio and task overhead still require hardware verification.

Acceptance: compare SD sample intervals and SAMPLE_LATE events with v0.1.3, with and without polling; check six channels, power transitions, keyboard, SD recording, Wi-Fi disconnect/reconnect, invalid channel handling and snapshot age. Do not energize DUTs solely on the basis of API connectivity.

Build with the same board and library versions as v0.1.3. Firmware compile and hardware tests pending.
