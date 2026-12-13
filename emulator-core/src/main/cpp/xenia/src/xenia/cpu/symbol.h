/**
 ******************************************************************************
 * Xenia : Xbox 360 Emulator Research Project                                 *
 ******************************************************************************
 * Copyright 2020 Ben Vanik. All rights reserved.                             *
 * Released under the BSD license - see LICENSE in the root for more details. *
 ******************************************************************************
 */

#ifndef XENIA_CPU_SYMBOL_H_
#define XENIA_CPU_SYMBOL_H_

#include <atomic>
#include <cstdint>
#include <string>

namespace xe {
namespace cpu {

class Module;

class Symbol {
 public:
  enum class Type {
    kFunction,
    kVariable,
  };

  enum class Status {
    kNew,
    kDeclaring,
    kDeclared,
    kDefining,
    kDefined,
    kFailed,
  };

  Symbol(Type type, Module* module, uint32_t address)
      : type_(type), module_(module), address_(address) {}
  virtual ~Symbol() = default;

  Type type() const { return type_; }
  Module* module() const { return module_; }
  Status status() const { return status_.load(std::memory_order_acquire); }
  void set_status(Status value) {
    status_.store(value, std::memory_order_release);
  }
  uint32_t address() const { return address_; }

  const std::string& name() const { return name_; }
  void set_name(const std::string_view value) { name_ = value; }

 protected:
  Type type_ = Type::kVariable;
  Module* module_ = nullptr;
  // Declaration and definition complete outside the module lock.
  std::atomic<Status> status_{Status::kDefining};
  uint32_t address_ = 0;

  std::string name_;
};

}  // namespace cpu
}  // namespace xe

#endif  // XENIA_CPU_SYMBOL_H_
