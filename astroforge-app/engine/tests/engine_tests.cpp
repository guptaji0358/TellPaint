#include <cstdlib>
#include <iostream>
#include "../src/json.hpp"
#include "../src/operations.hpp"
using namespace af;
static int fails = 0;
#define CHECK(c) do { if (!(c)) { std::cerr << "FAIL " << __LINE__ << ": " #c "\n"; ++fails; } } while (0)
static bool throws(const std::string& s) { try { Json::parse(s); } catch (const std::exception&) { return true; } return false; }
static bool valid(const std::string& s, int tier = 1) { return validate_request(Json::parse(s), tier).ok; }

int main() {
  // JSON
  auto j = Json::parse(R"({"a":[1,2.5,true,null,"x\n\u00e9\ud83d\ude00"],"b":{"c":-3e2}})");
  CHECK(j.find("b")->find("c")->num() == -300);
  CHECK(Json::parse(j.dump()).dump() == j.dump());          // roundtrip
  CHECK(std::get<JArray>(j.find("a")->v)[4].str() == "x\n\xc3\xa9\xf0\x9f\x98\x80");
  CHECK(throws("{"));  CHECK(throws("[1,]"));  CHECK(throws("{\"a\":1,\"a\":2}"));
  CHECK(throws("01"));  CHECK(throws("\"\\ud800\""));  CHECK(throws("{} x"));  CHECK(throws("\"a\nb\""));
  CHECK(throws(std::string(100, '[') + std::string(100, ']')));   // depth bomb
  CHECK(Json("q\"\\\x01").dump() == "\"q\\\"\\\\\\u0001\"");

  // Validation
  CHECK(valid(R"({"op":"image.generate","params":{"prompt":"a cat"}})"));
  CHECK(!valid(R"({"op":"image.generate","params":{}})"));
  CHECK(!valid(R"({"op":"image.generate","params":{"prompt":""}})"));
  CHECK(!valid(R"({"op":"nope","params":{}})"));
  CHECK(!valid(R"({"params":{}})"));
  CHECK(!valid(R"({"op":"image.inpaint","params":{"image":"a.png"}})"));            // mask missing
  CHECK(valid(R"({"op":"image.inpaint","params":{"image":"a.png","mask":"m.png"}})"));
  CHECK(!valid(R"({"op":"image.upscale","params":{"image":"../x.png"}})"));
  CHECK(!valid(R"({"op":"image.upscale","params":{"image":"a/../../x.png"}})"));
  CHECK(!valid(R"({"op":"image.upscale","params":{"image":"C:\\x.png"}})"));
  CHECK(!valid(R"({"op":"image.upscale","params":{"image":"/etc/x.png"}})"));
  CHECK(!valid(R"({"op":"image.upscale","params":{"image":"a.png","out_dir":"..\\o"}})"));
  CHECK(!valid(R"({"op":"image.upscale","params":{"image":"a.png"}})", -1));       // tier gate
  CHECK(!validate_request(Json::parse("[]")).ok);
  std::cout << (fails ? "FAILED\n" : "engine tests passed\n");
  return fails ? 1 : 0;
}
