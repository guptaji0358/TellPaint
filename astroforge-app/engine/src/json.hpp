// Minimal strict JSON value/parser/serializer (RFC 8259 subset: no comments, depth-limited).
#pragma once
#include <cctype>
#include <cstdint>
#include <cstdio>
#include <map>
#include <memory>
#include <stdexcept>
#include <string>
#include <variant>
#include <vector>

namespace af {

struct Json;
using JArray = std::vector<Json>;
using JObject = std::map<std::string, Json>;

struct Json {
  std::variant<std::nullptr_t, bool, double, std::string, JArray, JObject> v{nullptr};
  Json() = default;
  Json(std::nullptr_t) {}
  Json(bool b) : v(b) {}
  Json(double d) : v(d) {}
  Json(int i) : v(static_cast<double>(i)) {}
  Json(const char* s) : v(std::string(s)) {}
  Json(std::string s) : v(std::move(s)) {}
  Json(JArray a) : v(std::move(a)) {}
  Json(JObject o) : v(std::move(o)) {}

  bool is_object() const { return std::holds_alternative<JObject>(v); }
  bool is_string() const { return std::holds_alternative<std::string>(v); }
  bool is_number() const { return std::holds_alternative<double>(v); }
  const JObject& obj() const { return std::get<JObject>(v); }
  const std::string& str() const { return std::get<std::string>(v); }
  double num() const { return std::get<double>(v); }
  const Json* find(const std::string& k) const {
    if (!is_object()) return nullptr;
    auto it = obj().find(k);
    return it == obj().end() ? nullptr : &it->second;
  }
  std::string dump() const;
  static Json parse(const std::string& s);
};

namespace detail {
inline void dump_str(std::string& o, const std::string& s) {
  o += '"';
  for (unsigned char c : s) {
    switch (c) {
      case '"': o += "\\\""; break;
      case '\\': o += "\\\\"; break;
      case '\n': o += "\\n"; break;
      case '\r': o += "\\r"; break;
      case '\t': o += "\\t"; break;
      default:
        if (c < 0x20) { char b[8]; snprintf(b, sizeof b, "\\u%04x", c); o += b; }
        else o += static_cast<char>(c);
    }
  }
  o += '"';
}
struct Parser {
  const std::string& s; size_t i = 0; int depth = 0;
  [[noreturn]] void fail(const char* m) const { throw std::runtime_error(std::string("json: ") + m + " at " + std::to_string(i)); }
  void ws() { while (i < s.size() && (s[i]==' '||s[i]=='\t'||s[i]=='\n'||s[i]=='\r')) ++i; }
  char peek() { ws(); if (i >= s.size()) fail("unexpected end"); return s[i]; }
  void expect(char c) { if (peek() != c) fail("unexpected character"); ++i; }
  static void utf8(std::string& o, unsigned cp) {
    if (cp < 0x80) o += char(cp);
    else if (cp < 0x800) { o += char(0xC0 | cp >> 6); o += char(0x80 | (cp & 0x3F)); }
    else if (cp < 0x10000) { o += char(0xE0 | cp >> 12); o += char(0x80 | ((cp >> 6) & 0x3F)); o += char(0x80 | (cp & 0x3F)); }
    else { o += char(0xF0 | cp >> 18); o += char(0x80 | ((cp >> 12) & 0x3F)); o += char(0x80 | ((cp >> 6) & 0x3F)); o += char(0x80 | (cp & 0x3F)); }
  }
  unsigned hex4() {
    if (i + 4 > s.size()) fail("bad \\u escape");
    unsigned v = 0;
    for (int k = 0; k < 4; ++k) {
      char c = s[i++]; v <<= 4;
      if (c >= '0' && c <= '9') v |= c - '0'; else if (c >= 'a' && c <= 'f') v |= c - 'a' + 10;
      else if (c >= 'A' && c <= 'F') v |= c - 'A' + 10; else fail("bad hex digit");
    }
    return v;
  }
  std::string string() {
    expect('"'); std::string o;
    for (;;) {
      if (i >= s.size()) fail("unterminated string");
      unsigned char c = s[i++];
      if (c == '"') return o;
      if (c < 0x20) fail("control character in string");
      if (c != '\\') { o += char(c); continue; }
      if (i >= s.size()) fail("bad escape");
      char e = s[i++];
      switch (e) {
        case '"': o += '"'; break; case '\\': o += '\\'; break; case '/': o += '/'; break;
        case 'b': o += '\b'; break; case 'f': o += '\f'; break; case 'n': o += '\n'; break;
        case 'r': o += '\r'; break; case 't': o += '\t'; break;
        case 'u': {
          unsigned cp = hex4();
          if (cp >= 0xD800 && cp < 0xDC00) {
            if (i + 2 > s.size() || s[i] != '\\' || s[i+1] != 'u') fail("lone surrogate");
            i += 2; unsigned lo = hex4();
            if (lo < 0xDC00 || lo > 0xDFFF) fail("bad surrogate pair");
            cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00);
          } else if (cp >= 0xDC00 && cp <= 0xDFFF) fail("lone surrogate");
          utf8(o, cp); break;
        }
        default: fail("bad escape");
      }
    }
  }
  Json value() {
    if (++depth > 64) fail("nesting too deep");
    char c = peek(); Json r;
    if (c == '{') {
      ++i; JObject o;
      if (peek() == '}') ++i;
      else for (;;) {
        std::string k = string(); expect(':');
        if (o.count(k)) fail("duplicate key");
        o.emplace(std::move(k), value());
        char d = peek(); ++i;
        if (d == '}') break;
        if (d != ',') fail("expected , or }");
      }
      r = Json(std::move(o));
    } else if (c == '[') {
      ++i; JArray a;
      if (peek() == ']') ++i;
      else for (;;) {
        a.push_back(value());
        char d = peek(); ++i;
        if (d == ']') break;
        if (d != ',') fail("expected , or ]");
      }
      r = Json(std::move(a));
    } else if (c == '"') r = Json(string());
    else if (s.compare(i, 4, "true") == 0) { i += 4; r = Json(true); }
    else if (s.compare(i, 5, "false") == 0) { i += 5; r = Json(false); }
    else if (s.compare(i, 4, "null") == 0) { i += 4; r = Json(nullptr); }
    else if (c == '-' || (c >= '0' && c <= '9')) {
      size_t st = i; if (s[i] == '-') ++i;
      if (i >= s.size() || !isdigit((unsigned char)s[i])) fail("bad number");
      if (s[i] == '0') ++i; else while (i < s.size() && isdigit((unsigned char)s[i])) ++i;
      if (i < s.size() && s[i] == '.') { ++i; if (i >= s.size() || !isdigit((unsigned char)s[i])) fail("bad number"); while (i < s.size() && isdigit((unsigned char)s[i])) ++i; }
      if (i < s.size() && (s[i] == 'e' || s[i] == 'E')) { ++i; if (i < s.size() && (s[i]=='+'||s[i]=='-')) ++i; if (i >= s.size() || !isdigit((unsigned char)s[i])) fail("bad number"); while (i < s.size() && isdigit((unsigned char)s[i])) ++i; }
      r = Json(std::stod(s.substr(st, i - st)));
    } else fail("unexpected token");
    --depth; return r;
  }
};
}  // namespace detail

inline Json Json::parse(const std::string& s) {
  detail::Parser p{s};
  Json r = p.value(); p.ws();
  if (p.i != s.size()) p.fail("trailing characters");
  return r;
}

inline std::string Json::dump() const {
  std::string o;
  struct V {
    std::string& o;
    void operator()(std::nullptr_t) { o += "null"; }
    void operator()(bool b) { o += b ? "true" : "false"; }
    void operator()(double d) {
      char b[40];
      if (d == static_cast<double>(static_cast<long long>(d))) snprintf(b, sizeof b, "%lld", static_cast<long long>(d));
      else snprintf(b, sizeof b, "%.17g", d);
      o += b;
    }
    void operator()(const std::string& s) { detail::dump_str(o, s); }
    void operator()(const JArray& a) { o += '['; bool f = true; for (auto& e : a) { if (!f) o += ','; f = false; o += e.dump(); } o += ']'; }
    void operator()(const JObject& m) { o += '{'; bool f = true; for (auto& [k, e] : m) { if (!f) o += ','; f = false; detail::dump_str(o, k); o += ':'; o += e.dump(); } o += '}'; }
  };
  std::visit(V{o}, v);
  return o;
}
}  // namespace af
