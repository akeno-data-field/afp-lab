"""Compile supported ESP32 sketches using the installed Arduino CLI toolchain."""
from pathlib import Path
import argparse
import subprocess

ROOT = Path(__file__).resolve().parents[2]
FIRMWARE = ROOT / "firmware"
ATOM = "esp32:esp32:m5stack_atom"
CARDPUTER = "esp32:esp32:m5stack_cardputer:FlashSize=8M,PartitionScheme=default_8MB,PSRAM=disabled"
TARGETS = {
    "fixed": (ATOM, "fixed_node"),
    "atom-survey": (ATOM, "examples/AtomLoopbackTest"),
    "atom-survey-lite": (ATOM, "examples/AtomSurveyLite"),
    "atom-espnow-survey": (ATOM, "examples/AtomEspNowSurvey"),
    "config-atom": (ATOM, "examples/E220ReadConfig"),
    "mobile": (CARDPUTER, "mobile_node"),
    "config-cardputer": (CARDPUTER, "examples/E220ReadConfig"),
    "sx1262-rx": (CARDPUTER, "examples/CardputerSX1262Test"),
    "sx1262-mobile-messaging": (CARDPUTER, "examples/CardputerMobileMessaging"),
    "sx1262-ota": (CARDPUTER, "examples/CardputerSX1262OTA"),
    "sx1262-bench": (CARDPUTER, "examples/CardputerSX1262Bench"),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("targets", nargs="*", choices=list(TARGETS))
    parser.add_argument("--cli", default="arduino-cli")
    parser.add_argument("--config-file")
    parser.add_argument("--jobs", type=int, default=2)
    args = parser.parse_args()
    cli = [args.cli]
    if args.config_file:
        cli += ["--config-file", str(Path(args.config_file).resolve())]
    # Opt-in while RadioLib is not part of the existing survey CI toolchain.
    for target in args.targets or [name for name in TARGETS if not name.startswith("sx1262-")]:
        fqbn, sketch = TARGETS[target]
        print(f"Building {target}: {fqbn}", flush=True)
        subprocess.run(cli + ["compile", "--fqbn", fqbn,
                       "--libraries", str(FIRMWARE / "libraries"),
                       "--build-path", str(FIRMWARE / "build" / target),
                       "--warnings", "all", "--jobs", str(args.jobs),
                       str(FIRMWARE / sketch)], check=True, cwd=ROOT)


if __name__ == "__main__":
    main()
