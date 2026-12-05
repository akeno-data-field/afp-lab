"""Compare a built native core test binary with the existing Python wire codec."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from afp_lab.afp import Packet, DATA, ACK  # noqa: E402


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python firmware/tests/check_vectors.py /path/to/test_core")
    executable = str(Path(sys.argv[1]).resolve())
    expected = [
        Packet(DATA, 0x1234, 0xABCD, 0x01020304, 4, bytes([0, 255, 1, 128, 127])),
        Packet(ACK, 1, 2, 0xFFFFFFFF, 1),
        Packet(DATA, 2, 1, 0, 1, bytes(range(187))),
    ]
    actual = subprocess.check_output([executable, "--vectors"], text=True).splitlines()
    assert actual == [packet.encode().hex() for packet in expected]
    for hex_bytes, packet in zip(actual, expected):
        assert Packet.decode(bytes.fromhex(hex_bytes)) == packet
    # Python -> native -> identical bytes, including binary application data.
    cases = expected + [Packet(DATA, 65534, 3, 0xAABBCCDD, 0, "実測".encode()),
                        Packet(ACK, 5, 6, 789, 2, b"optional")]
    for packet in cases:
        raw = packet.encode().hex()
        decoded = subprocess.check_output([executable, "--roundtrip", raw], text=True).strip()
        assert decoded == raw
    for invalid in (b"", b"\1", bytes(13), expected[0].encode()[:-1],
                    expected[0].encode() + b"\0"):
        result = subprocess.run([executable, "--roundtrip", invalid.hex()], capture_output=True)
        assert result.returncode == 2
    print("Python/C++ wire codec: 3 native vectors, 5 Python roundtrips, 5 malformed inputs passed")


if __name__ == "__main__":
    main()
