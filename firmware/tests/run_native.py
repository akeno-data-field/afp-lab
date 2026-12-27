"""Build and run firmware host tests; optional real TinyGPSPlus parser tests."""
from pathlib import Path
import argparse
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
FW = ROOT / "firmware"
LIB = FW / "libraries"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cxx", default=os.environ.get("CXX", "g++"))
    parser.add_argument("--tinygps-source", type=Path,
                        help="Path to the installed TinyGPSPlus 1.0.3 src directory")
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    build = FW / "build" / "native"
    build.mkdir(parents=True, exist_ok=True)
    core = LIB / "AFPCore" / "src"
    survey = LIB / "AFPFieldSurvey" / "src"
    radio = LIB / "AFPRadioE220" / "src"
    mobile = LIB / "AFPCardputer" / "src"
    sx1262 = LIB / "AFPRadioSX1262" / "src"
    messaging = LIB / "AFPMobileMessaging" / "src"
    flags = ["-std=c++11", "-Wall", "-Wextra", "-Werror", "-pedantic"]
    if args.sanitize:
        flags += ["-fsanitize=address,undefined", "-fno-omit-frame-pointer", "-g"]
    for path in (core, survey, radio, sx1262, messaging):
        flags += ["-I", str(path)]
    targets = {
        "mobile_log": [],
        "mobile_sd": [],
        "mobile_gnss": [core / "AFPCore.cpp", messaging / "AFPMobileMessaging.cpp"],
        "mobile_display": [],
        "mobile_ux": [core / "AFPCore.cpp", messaging / "AFPMobileMessaging.cpp",
                      messaging / "Romaji.cpp"],
        "mobile_messaging": [core / "AFPCore.cpp", sx1262 / "AFPRadioSX1262.cpp",
                             sx1262 / "BenchPolicy.cpp", messaging / "AFPMobileMessaging.cpp",
                             messaging / "Romaji.cpp"],
        "sx1262_embedded_lock": [sx1262 / "BenchPolicy.cpp"],
        "sx1262_bench": [core / "AFPCore.cpp", sx1262 / "AFPRadioSX1262.cpp",
                          sx1262 / "BenchPolicy.cpp", sx1262 / "BenchExchange.cpp"],
        "sx1262": [core / "AFPCore.cpp", sx1262 / "AFPRadioSX1262.cpp"],
        "core": [core / "AFPCore.cpp", survey / "AFPFieldSurvey.cpp"],
        "e220": [radio / "AFPRadioE220.cpp"],
        "integration": [core / "AFPCore.cpp", survey / "AFPFieldSurvey.cpp",
                        radio / "AFPRadioE220.cpp"],
    }
    suffix = ".exe" if os.name == "nt" else ""
    for name, sources in targets.items():
        executable = build / ("test_" + name + suffix)
        target_flags = flags + (["-DARDUINO=10819"] if name == "sx1262_embedded_lock" else [])
        if name == "mobile_sd":
            target_flags += ["-I", str(FW / "tests" / "mobile_log_stubs")]
        subprocess.run([args.cxx] + target_flags + [str(p) for p in sources] +
                       [str(FW / "tests" / ("test_" + name + ".cpp")),
                        "-o", str(executable)], check=True, cwd=ROOT)
        subprocess.run([str(executable)], check=True, cwd=ROOT)
    clock = build / ("test_utc_clock" + suffix)
    subprocess.run([args.cxx] + flags + ["-I", str(mobile), str(FW / "tests" / "test_utc_clock.cpp"), "-o", str(clock)], check=True, cwd=ROOT)
    subprocess.run([str(clock)], check=True, cwd=ROOT)
    subprocess.run([sys.executable, str(FW / "tests" / "check_vectors.py"),
                    str(build / ("test_core" + suffix))], check=True, cwd=ROOT)
    if args.tinygps_source:
        gps = args.tinygps_source.resolve()
        if not (gps / "TinyGPS++.cpp").is_file():
            parser.error("--tinygps-source must contain TinyGPS++.cpp")
        executable = build / ("test_mobile" + suffix)
        sources = [core / "AFPCore.cpp", survey / "AFPFieldSurvey.cpp"]
        sources += [mobile / filename for filename in
                    ("Gnss.cpp", "SessionLogger.cpp", "CardputerUi.cpp")]
        sources += [gps / "TinyGPS++.cpp", FW / "tests" / "test_mobile.cpp"]
        # TinyGPSPlus 1.0.3 has fallthrough/unused-parameter warnings; its parser
        # is compiled unchanged. Arduino filesystem/display IO are test fakes.
        command = [args.cxx] + flags + ["-DARDUINO=10819", "-Wno-unused-parameter",
                   "-Wno-implicit-fallthrough", "-I", str(FW / "tests" / "mobile_stubs"),
                   "-I", str(mobile), "-I", str(gps)]
        subprocess.run(command + [str(p) for p in sources] + ["-o", str(executable)],
                       check=True, cwd=ROOT)
        subprocess.run([str(executable)], check=True, cwd=ROOT)
    else:
        print("Mobile service tests NOT RUN: supply --tinygps-source <TinyGPSPlus/src>.")


if __name__ == "__main__":
    main()
