// astroforge-engine: headless Engine CLI (vertical slice).
//   astroforge-engine ops
//   astroforge-engine capabilities  --python PY --worker-dir DIR
//   astroforge-engine run REQUEST.json --workspace DIR --python PY --worker-dir DIR
// Output: JSON lines on stdout (progress/result/error). Exit: 0 ok, 1 validation, 2 runtime, 3 cancelled.
#include <fstream>
#include <iostream>
#include <sstream>
#include "json.hpp"
#include "operations.hpp"
#include "worker_process.hpp"

using namespace af;

static std::string arg(int argc, char** argv, const std::string& k, const std::string& def) {
  for (int i = 1; i + 1 < argc; ++i) if (k == argv[i]) return argv[i + 1];
  return def;
}
static int fail(int code, const std::string& kind, const std::string& msg) {
  std::cout << Json(JObject{{"event", "error"}, {"error", JObject{{"code", kind}, {"message", msg}}}}).dump() << "\n";
  return code;
}

int main(int argc, char** argv) {
  if (argc < 2) return fail(1, "validation", "usage: astroforge-engine ops|capabilities|run REQUEST.json");
  std::string cmd = argv[1];
  if (cmd == "ops") {
    JArray a;
    for (auto& o : operations()) {
      JArray req; for (auto& r : o.required) req.push_back(r);
      a.push_back(JObject{{"id", o.id}, {"tier", static_cast<int>(o.tier)}, {"required", req}});
    }
    std::cout << Json(JObject{{"operations", a}}).dump() << "\n";
    return 0;
  }
  std::string python = arg(argc, argv, "--python", "python");
  std::string wdir = arg(argc, argv, "--worker-dir", "worker");
  try {
    if (cmd == "capabilities") {
      WorkerProcess w(python, wdir);
      w.send_line(R"({"cmd":"capabilities"})");
      while (auto l = w.read_line()) { if (l->find("\"capabilities\"") != std::string::npos) { std::cout << *l << "\n"; w.send_line(R"({"cmd":"shutdown"})"); return 0; } }
      return fail(2, "runtime", "worker exited before reporting capabilities");
    }
    if (cmd != "run" || argc < 3) return fail(1, "validation", "usage: run REQUEST.json");
    std::ifstream f(argv[2], std::ios::binary);
    if (!f) return fail(1, "validation", std::string("cannot open request file: ") + argv[2]);
    std::stringstream ss; ss << f.rdbuf();
    Json req;
    try { req = Json::parse(ss.str()); } catch (const std::exception& e) { return fail(1, "validation", e.what()); }
    auto v = validate_request(req);
    if (!v.ok) return fail(1, "validation", v.message);

    JObject msg = req.obj();
    msg["cmd"] = "run";
    if (!msg.count("id")) msg["id"] = "job1";
    msg["workspace"] = arg(argc, argv, "--workspace", ".");  // Engine owns the workspace root, not the client
    WorkerProcess w(python, wdir);
    w.send_line(Json(msg).dump());
    while (auto l = w.read_line()) {
      Json ev;
      try { ev = Json::parse(*l); } catch (...) { continue; }  // ignore non-protocol noise
      auto* e = ev.find("event");
      if (!e || !e->is_string()) continue;
      if (e->str() == "ready") continue;
      std::cout << *l << "\n";
      if (e->str() == "result") { w.send_line(R"({"cmd":"shutdown"})"); return 0; }
      if (e->str() == "error") {
        w.send_line(R"({"cmd":"shutdown"})");
        auto* er = ev.find("error"); auto* c = er ? er->find("code") : nullptr;
        std::string code = c && c->is_string() ? c->str() : "";
        return code == "cancelled" ? 3 : (code == "validation" || code == "backend_unavailable") ? 1 : 2;
      }
    }
    return fail(2, "runtime", "worker exited unexpectedly");
  } catch (const std::exception& e) {
    return fail(2, "runtime", e.what());
  }
}
