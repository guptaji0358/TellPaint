// Windows child-process wrapper: spawns the Python worker with piped stdin/stdout.
// Decision ADR-002: worker is a managed child process (crash/GIL isolation), JSON-lines over stdio.
#pragma once
#ifndef _WIN32
#error "worker_process.hpp currently implements Windows only"
#endif
#include <windows.h>
#include <optional>
#include "json.hpp"
#include <stdexcept>
#include <string>

namespace af {

class WorkerProcess {
 public:
  WorkerProcess(const std::string& python, const std::string& worker_dir) {
    SECURITY_ATTRIBUTES sa{sizeof sa, nullptr, TRUE};
    HANDLE in_r, in_w, out_r, out_w;
    if (!CreatePipe(&in_r, &in_w, &sa, 0) || !CreatePipe(&out_r, &out_w, &sa, 0)) throw std::runtime_error("CreatePipe failed");
    SetHandleInformation(in_w, HANDLE_FLAG_INHERIT, 0);
    SetHandleInformation(out_r, HANDLE_FLAG_INHERIT, 0);
    STARTUPINFOA si{}; si.cb = sizeof si; si.dwFlags = STARTF_USESTDHANDLES;
    si.hStdInput = in_r; si.hStdOutput = out_w; si.hStdError = GetStdHandle(STD_ERROR_HANDLE);
    // Put only the worker dir on sys.path via a -c bootstrap (no reliance on cwd/PYTHONPATH).
    std::string cmd = "\"" + python + "\" -c \"import sys;sys.path.insert(0,r'" + worker_dir + "');import runpy;runpy.run_module('tellpaint_worker',run_name='__main__')\"";
    PROCESS_INFORMATION pi{};
    BOOL ok = CreateProcessA(nullptr, cmd.data(), nullptr, nullptr, TRUE, CREATE_NO_WINDOW, nullptr, nullptr, &si, &pi);
    CloseHandle(in_r); CloseHandle(out_w);
    if (!ok) { CloseHandle(in_w); CloseHandle(out_r); throw std::runtime_error("cannot start worker: " + python); }
    CloseHandle(pi.hThread);
    proc_ = pi.hProcess; in_ = in_w; out_ = out_r;
  }
  ~WorkerProcess() {
    if (in_) CloseHandle(in_);
    if (proc_) {
      if (WaitForSingleObject(proc_, 3000) == WAIT_TIMEOUT) TerminateProcess(proc_, 1);
      CloseHandle(proc_);
    }
    if (out_) CloseHandle(out_);
  }
  WorkerProcess(const WorkerProcess&) = delete;
  WorkerProcess& operator=(const WorkerProcess&) = delete;

  void send_line(const std::string& s) {
    std::string d = s + "\n";
    DWORD w = 0;
    if (!WriteFile(in_, d.data(), static_cast<DWORD>(d.size()), &w, nullptr) || w != d.size()) throw std::runtime_error("worker pipe write failed");
  }
  // Asks the worker to stop job `id` (worker honours it between steps).
  void send_cancel(const std::string& id) {
    send_line(Json(JObject{{"cmd", "cancel"}, {"id", id}}).dump());
  }
  // Returns nullopt on EOF (worker exited).
  std::optional<std::string> read_line() {
    for (;;) {
      auto nl = buf_.find('\n');
      if (nl != std::string::npos) { std::string l = buf_.substr(0, nl); buf_.erase(0, nl + 1); if (!l.empty() && l.back() == '\r') l.pop_back(); return l; }
      char tmp[4096]; DWORD n = 0;
      if (!ReadFile(out_, tmp, sizeof tmp, &n, nullptr) || n == 0) {
        if (buf_.empty()) return std::nullopt;
        std::string l = std::move(buf_); buf_.clear(); return l;
      }
      buf_.append(tmp, n);
    }
  }

 private:
  HANDLE proc_ = nullptr, in_ = nullptr, out_ = nullptr;
  std::string buf_;
};

}  // namespace af
