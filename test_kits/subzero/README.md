# AFP Sub-zero v0.1.3

Cardputer_Logger: upload this sketch only. AtomLite_DUT is unchanged from v0.1.2.
Arduino IDE: same board and libraries as v0.1.2; no additional library.

- CH0-2: INA226 1A; CH3: INA226 10A (unchanged).
- CH4: KMeter-ISO for DUT1; CH5: KMeter-ISO for DUT4.
- KMeter-ISO U133-V11, address 0x66, register 0x20 fault, 0x00 probe, 0x10 internal; signed little-endian int32 /100. This is not the non-ISO protocol.
- Read every 1 second (target); power remains 100 ms target. A fault or read failure is shown as invalid, never as a valid zero.
- T4/T5: probe temperature and module internal temperature (not calibrated ambient temperature).
- SD optional; if installed, temperature.csv is stored with power.csv and events.csv. Both power and temperature use the same session-relative clock.
- Power off both systems before changing cables. Press R or send r over serial to rescan. Start with probe plugged in; warm with fingers, release, and compare. Test both channels. Unplug probe as a fault test and reconnect; do not short pins.
- For a cold check, keep electronics and connectors dry, cool only probe tip with ice water if appropriate for probe; confirm negative readings later with a suitable cold source.
- No ESP32 compilation or hardware test performed. Fault register semantics based on ESPHome driver; nonzero status is treated conservatively as invalid.

References: https://docs.m5stack.com/en/unit/Unit_KMeter-ISO ; https://api-docs-dev.esphome.io/kmeteriso_8cpp_source
