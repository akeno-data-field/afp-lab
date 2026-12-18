# Stage 2: recording control (logger v0.1.5)

Boot in LIVE; no session is created until S or POST start. Existing CSV format is unchanged. Only the measurement loop accesses SD. HTTP requests use a one-entry request queue and a one-entry reply queue. POST endpoints have empty bodies:

- `/api/recording/start`: start or return current recording.
- `/api/recording/stop`: write STOP, flush, close or return current stopped state.
- `/api/marker`: append MARK while recording; not idempotent.

200 returns status after processing, 409 indicates failure, 503 queue busy, 504 outcome unknown (check status before retrying; do not blindly retry marker). Arduino File flush/close do not provide a durable-write acknowledgement. STOP is a normal termination marker, not proof against physical SD failure. Missing STOP indicates incomplete/unconfirmed termination. Do not use keyboard controls concurrently with automated test.

## Acceptance

Connect Mac to AFP-SUBZERO, then `python3 check_logger.py --recording`. This creates a test session, checks duplicate start/stop, samples and marker acknowledgement, and returns to LIVE. Default recording duration 60 seconds. No DUT power control. Existing `--offline --sd SZ.zip --session SZ0005` remains supported. For the new session verify START, MARK, STOP in events.csv and run offline audit. Separately verify reboot without recording creates no folder, Wi-Fi loss does not stop recording, and forced reset leaves incomplete session identifiable. Compare sample intervals with Stage 1. Compile/upload using the same Arduino environment as Stage 1.
