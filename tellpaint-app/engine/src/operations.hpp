// Engine-owned operation registry: the single place that defines what operations exist.
// GUI/CLI/AI adapters project from this; they never talk to model code.
#pragma once
#include <optional>
#include <string>
#include <vector>
#include "json.hpp"
// ADR-001: operation definitions come from contracts/operations.json via the generated header.
#include "operations_generated.hpp"

namespace af {

using Tier = generated::Tier;
using OpDescriptor = generated::OpSpec;

inline const std::vector<OpDescriptor>& operations() { return generated::operation_specs(); }

struct ValidationResult {
  bool ok = true;
  std::string message;
};

// Lexical path check; the worker re-checks after canonicalisation (defence in depth).
inline bool path_is_safe(const std::string& p) {
  if (p.empty()) return false;
  if (p.find('\0') != std::string::npos) return false;
  size_t i = 0;
  while (i <= p.size()) {
    size_t j = p.find_first_of("/\\", i);
    std::string seg = p.substr(i, j == std::string::npos ? std::string::npos : j - i);
    if (seg == "..") return false;
    if (j == std::string::npos) break;
    i = j + 1;
  }
  // absolute paths / drive letters are not allowed in requests
  if (p[0] == '/' || p[0] == '\\' || (p.size() > 1 && p[1] == ':')) return false;
  return true;
}

inline ValidationResult validate_request(const Json& req, int max_tier = 1) {
  if (!req.is_object()) return {false, "request must be a JSON object"};
  auto* op = req.find("op");
  if (!op || !op->is_string()) return {false, "missing string field: op"};
  const OpDescriptor* d = nullptr;
  for (auto& o : operations()) if (o.id == op->str()) d = &o;
  if (!d) return {false, "unknown operation: " + op->str()};
  if (static_cast<int>(d->tier) > max_tier) return {false, "operation requires higher permission tier"};
  auto* params = req.find("params");
  if (!params || !params->is_object()) return {false, "missing object field: params"};
  for (auto& k : d->required) {
    auto* v = params->find(k);
    if (!v || !v->is_string() || v->str().empty()) return {false, "missing required param: " + k};
  }
  for (const auto& k : generated::path_params()) {
    if (auto* v = params->find(k)) {
      if (!v->is_string() || !path_is_safe(v->str())) return {false, std::string("unsafe or invalid path in param: ") + k};
    }
  }
  return {};
}

}  // namespace af
