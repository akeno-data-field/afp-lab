#include <AFPRadioE220.h>

#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <deque>
#include <vector>

using namespace afp;
using namespace afp::e220;

class FakeStream : public ByteStream {
 public:
  std::deque<uint8_t> rx;
  std::vector<uint8_t> tx;
  size_t capacity = 128;
  size_t shortWrite = 1000;
  int available() override { return static_cast<int>(rx.size()); }
  int read() override {
    if (rx.empty()) return -1;
    const uint8_t v = rx.front(); rx.pop_front(); return v;
  }
  size_t writable() override { return capacity; }
  size_t write(const uint8_t* bytes, size_t n) override {
    const size_t written = n < shortWrite ? n : shortWrite;
    tx.insert(tx.end(), bytes, bytes + written);
    return written;
  }
  void inject(const std::vector<uint8_t>& bytes) {
    rx.insert(rx.end(), bytes.begin(), bytes.end());
  }
};

struct Observed {
  std::vector<std::vector<uint8_t> > frames;
  std::vector<bool> rssiValid;
  std::vector<int16_t> rssi;
};
static void receive(const uint8_t* bytes, size_t n, bool valid,
                    int16_t rssi, uint64_t, void* context) {
  Observed& out = *static_cast<Observed*>(context);
  out.frames.push_back(std::vector<uint8_t>(bytes, bytes + n));
  out.rssiValid.push_back(valid);
  out.rssi.push_back(rssi);
}
static std::vector<uint8_t> frame(size_t payload = 0, uint8_t sequence = 7) {
  const uint8_t header[] = {1, 1, 0, 2, 0, 1, 0, 0, 0, sequence, 1, 0,
                            static_cast<uint8_t>(payload)};
  std::vector<uint8_t> bytes(header, header + sizeof(header));
  for (size_t i = 0; i < payload; ++i) bytes.push_back(static_cast<uint8_t>(i));
  return bytes;
}
static std::vector<uint8_t> withRssi(std::vector<uint8_t> bytes, uint8_t rssi) {
  bytes.push_back(rssi); return bytes;
}
static Profile profile(bool fixed = true, bool rssi = true, uint8_t channel = 0) {
  // Test fixture, NOT a recommendation to write this configuration to a radio.
  const uint8_t raw[] = {0, 0, 0x70, 0, channel,
                        static_cast<uint8_t>((fixed ? 0x40 : 0) | (rssi ? 0x80 : 0) | 3), 0, 0};
  Profile p; assert(p.setRegisters(raw)); return p;
}

static void testProfile() {
  Profile p;
  assert(!p.known);
  assert(!p.setRegisters(nullptr));
  p = profile();
  assert(p.known && p.baud() == 9600 && p.address() == 0);
  assert(p.airRateCode() == 0x10 && p.spreadingFactor() == 9);
  assert(p.bandwidthKhz() == 125 && p.frequencyKhz() == 920600);
  assert(p.transmitPowerDbm() == 13 && p.configuredSubpacketBytes() == 200);
  assert(p.effectiveSubpacketBytes() == 200);
  assert(profile(true, true, 15).effectiveSubpacketBytes() == 32);
  assert(profile(true, true, 14).effectiveSubpacketBytes() == 200);
  assert(p.fixedTransmission() && p.packetRssiEnabled());
  Profile q = p;
  q.raw[6] = 0xaa; q.raw[7] = 0x55;
  assert(p.matchesReadable(q));
  q.raw[4] = 1;
  assert(!p.matchesReadable(q));
  q = p; q.raw[2] = 0x63; // reserved BW code
  assert(!q.setRegisters(q.raw) && !q.known);
  q = p; q.raw[4] = 38;
  assert(!q.setRegisters(q.raw));
  q = p; q.raw[2] = 0x74; // SF10/BW125 not in JP table
  assert(!q.setRegisters(q.raw));
  q = p; q.raw[2] = 0x71; q.raw[4] = 14;
  assert(q.setRegisters(q.raw));
  assert(q.bandwidthKhz() == 250 && q.effectiveSubpacketBytes() == 32);
  q = p; q.raw[2] = 0x7a; q.raw[4] = 13; q.raw[3] = 0x81;
  assert(q.setRegisters(q.raw));
  assert(q.spreadingFactor() == 11 && q.bandwidthKhz() == 500);
  assert(q.effectiveSubpacketBytes() == 32 && q.transmitPowerDbm() == 12);
}

static void testParser() {
  FrameParser parser(true);
  Observed out;
  const auto bytes = withRssi(frame(14), 170);
  for (size_t i = 0; i < bytes.size() - 1; ++i)
    parser.feed(bytes[i], i, receive, &out);
  assert(out.frames.empty()); // requires the RSSI trailer, not a UART read gap
  parser.feed(bytes.back(), 50, receive, &out);
  assert(out.frames.size() == 1 && out.frames[0] == frame(14));
  assert(out.rssiValid[0] && out.rssi[0] == -86);
  assert(parser.buffered() == 0);

  // Adjacent packets, a payload that contains header-like bytes, UART chunking.
  auto second = withRssi(frame(16, 8), 128);
  auto third = withRssi(frame(0, 9), 200);
  second.insert(second.end(), third.begin(), third.end());
  for (const auto byte : second) parser.feed(byte, 60, receive, &out);
  assert(out.frames.size() == 3 && out.rssi[1] == -128 && out.rssi[2] == -56);
  assert(parser.stats().frames == 3);

  // Reject an overlong header then recover at the next valid AFP version/kind.
  auto bad = frame(); bad[11] = 0xff; bad[12] = 0xff;
  for (const auto byte : bad) parser.feed(byte, 100, receive, &out);
  for (const auto byte : bytes) parser.feed(byte, 110, receive, &out);
  assert(out.frames.size() == 4 && parser.stats().invalidHeaders > 0);
  assert(parser.stats().discardedBytes >= bad.size());
  parser.feed(1, 150, receive, &out);
  parser.feed(1, 151, receive, &out);
  parser.expire(1151);
  assert(parser.buffered() == 0 && parser.stats().partialTimeouts == 1);
  for (const auto byte : bytes) parser.feed(byte, 1200, receive, &out);
  assert(out.frames.size() == 5);

  FrameParser plain(false);
  Observed plainOut;
  for (const auto byte : frame(1)) plain.feed(byte, 0, receive, &plainOut);
  assert(plainOut.frames.size() == 1 && !plainOut.rssiValid[0]);
  plain.feed(0xff, 1, receive, &plainOut);
  plain.feed(0x01, 2, receive, &plainOut);
  plain.feed(0x80, 3, receive, &plainOut);
  assert(plain.stats().discardedBytes == 3);
}

static void testAdapter() {
  FakeStream io;
  const auto bytes = frame(11);
  Adapter unknown(io);
  assert(unknown.maxFrameBytes() == 0);
  assert(unknown.trySend(bytes.data(), bytes.size(), 0xffff, 0) == RadioSendResult::Error);
  assert(io.tx.empty());
  io.inject({0x99});
  unknown.poll(0, nullptr);
  assert(io.rx.size() == 1); // Unknown framing must not silently discard bytes.
  io.rx.clear();
  Adapter radio(io, profile(true, true, 15));
  assert(radio.maxFrameBytes() == 29);
  assert(radio.trySend(bytes.data(), bytes.size(), 0xffff, 0) == RadioSendResult::Accepted);
  assert(io.tx.size() == bytes.size() + 3);
  assert(io.tx[0] == 255 && io.tx[1] == 255 && io.tx[2] == 15);
  assert(radio.trySend(bytes.data(), bytes.size(), 0xffff, 5000) == RadioSendResult::Busy);
  // UART serialization is included before the configured guard interval.
  assert(radio.trySend(bytes.data(), bytes.size(), 0xffff, 5029) == RadioSendResult::Accepted);
  assert(radio.stats().txSubmitted == 2);

  io.inject(withRssi(frame(0), 180));
  const size_t before = io.rx.size();
  assert(radio.trySend(bytes.data(), bytes.size(), 0xffff, 12000) == RadioSendResult::Busy);
  assert(io.rx.size() == before); // TX never clears incoming replies
  Observed out;
  radio.poll(12000, receive, &out);
  assert(out.frames.size() == 1 && out.rssi[0] == -76);
  assert(radio.trySend(bytes.data(), bytes.size(), 0xffff, 12099) == RadioSendResult::Busy);
  assert(radio.trySend(bytes.data(), bytes.size(), 0xffff, 12100) == RadioSendResult::Accepted);
  assert(io.rx.empty());

  const auto tooLarge = frame(17);
  assert(radio.trySend(tooLarge.data(), tooLarge.size(), 0xffff, 20000) == RadioSendResult::Error);
  io.capacity = 1;
  assert(radio.trySend(bytes.data(), bytes.size(), 0xffff, 20000) == RadioSendResult::Busy);
  io.capacity = 128;
  io.shortWrite = 2;
  assert(radio.trySend(bytes.data(), bytes.size(), 0xffff, 20000) == RadioSendResult::Error);
  assert(radio.trySend(bytes.data(), bytes.size(), 0xffff, 20001) == RadioSendResult::Busy);

  FakeStream plainIo;
  Adapter plain(plainIo, profile(false, false));
  assert(plain.trySend(bytes.data(), bytes.size(), 0xffff, 0) == RadioSendResult::Accepted);
  assert(plainIo.tx == bytes);
  plainIo.inject(frame());
  plain.poll(1000, receive, &out);
  assert(!out.rssiValid.back());
}

static void testConfigReader() {
  FakeStream io;
  ConfigReader reader(io);
  assert(!reader.start(0, false) && io.tx.empty());
  assert(reader.start(0, true));
  assert(io.tx == std::vector<uint8_t>({0xc1, 0, 8}));
  assert(!reader.start(1, true));
  io.inject({0xc1, 0, 8, 0, 0});
  reader.poll(10);
  assert(reader.status() == ReadStatus::Waiting && reader.bytesReceived() == 5);
  io.inject({0x70, 0, 0, 0xc3, 0, 0});
  reader.poll(20);
  assert(reader.status() == ReadStatus::Complete);
  Profile p;
  assert(reader.getProfile(p) && p.packetRssiEnabled());
  assert(reader.start(100, true));
  reader.poll(1600);
  assert(reader.status() == ReadStatus::Timeout);
  assert(!reader.getProfile(p));
  assert(reader.start(2000, true));
  io.inject({0xc1, 0, 7});
  reader.poll(2010);
  assert(reader.status() == ReadStatus::InvalidReply);
  io.inject({0x99});
  assert(!reader.start(3000, true));
  assert(io.rx.size() == 1); // no hidden drain on retry
  io.rx.clear();
  io.shortWrite = 1;
  assert(!reader.start(4000, true));
  assert(reader.status() == ReadStatus::WriteError);
  io.shortWrite = 1000;
  io.capacity = 2;
  assert(!reader.start(5000, true));
  assert(reader.status() == ReadStatus::WriteError);
  io.capacity = 128;
  assert(reader.start(6000, true));
  io.inject({0xc1, 0, 8, 0, 0, 0x70, 0, 0, 0xc3, 0, 0});
  reader.poll(7500); // Deadline passed: do not trust a late/stale reply.
  assert(reader.status() == ReadStatus::Timeout && !reader.getProfile(p));
  assert(io.rx.size() == 11);
}

int main() {
  testProfile();
  testParser();
  testAdapter();
  testConfigReader();
  puts("E220 tests passed (profiles, framing, pacing, no-RX-discard, readback).");
  return 0;
}
