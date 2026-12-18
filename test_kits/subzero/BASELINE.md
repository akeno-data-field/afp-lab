# Sub-zero test kit baseline

Imported without source changes: Cardputer Logger v0.1.3, AtomLite DUT v0.1.2 (bundled with v0.1.3), DC310S controller v0.1.1.

The original README describes firmware setup. Python controller requires pyserial. Its current cycle command requires explicit --arm and verifies 5 V / 0.5 A, OVP 6 V / OCP 0.6 A; review these settings for the four-DUT configuration before energizing. The controller does not currently expose an independent ON command.

CH4 and CH5 were originally assigned to DUT1 and DUT4; confirm probe placement before changing the test plan. The DUT heartbeat and serial self-check are not wired to the logger. Current signatures alone do not prove self-check success.

Keep raw experiment logs outside version control. Future changes should preserve standalone SD logging and local controls.
