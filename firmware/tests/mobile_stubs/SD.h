#pragma once
#include <Arduino.h>
#include <SPI.h>
#include <map>
#include <memory>
#include <set>
#include <string>

#define FILE_WRITE "w"
static const int CARD_NONE=0;
struct FakeFileData { std::string data; int flushes=0; };
extern bool fakeWriteFailure, fakeFlushFailure, fakeMountFailure;
extern std::map<std::string, std::shared_ptr<FakeFileData> > fakeFiles;
extern std::set<std::string> fakeDirectories;

class File {
 public:
  File() : opened_(false), error_(0) {}
  explicit File(std::shared_ptr<FakeFileData> data) : data_(data), opened_(true), error_(0) {}
  explicit operator bool() const { return opened_; }
  size_t write(const uint8_t* data, size_t size) {
    if (!opened_ || fakeWriteFailure) { error_=1; return 0; }
    data_->data.append(reinterpret_cast<const char*>(data),size); return size;
  }
  void flush() { if (opened_) ++data_->flushes; if (fakeFlushFailure) error_=1; }
  void close() { opened_=false; }
  int getWriteError() { return error_; }
 private:
  std::shared_ptr<FakeFileData> data_;
  bool opened_;
  int error_;
};

class SDClass {
 public:
  bool begin(int, SPIClass&, uint32_t) { return !fakeMountFailure; }
  int cardType() { return fakeMountFailure ? CARD_NONE : 1; }
  void end() {}
  bool exists(const char* path) { return fakeDirectories.count(path) || fakeFiles.count(path); }
  bool mkdir(const char* path) { return fakeDirectories.insert(path).second; }
  File open(const char* path, const char*) {
    if (fakeMountFailure) return File();
    auto data = std::make_shared<FakeFileData>(); fakeFiles[path] = data; return File(data);
  }
};
extern SDClass SD;
