#include <cppgc/platform.h>
#include <libplatform/libplatform.h>
#include <node.h>
#include <uv.h>

#include <cstdint>
#include <cstdio>
#include <memory>
#include <string>
#include <vector>

int main(int argc, char** argv) {
  argv = uv_setup_args(argc, argv);
  std::vector<std::string> args(argv, argv + argc);

  const uint32_t init_flags =
      node::ProcessInitializationFlags::kNoInitializeV8 |
      node::ProcessInitializationFlags::kNoInitializeNodeV8Platform |
      node::ProcessInitializationFlags::kDisableNodeOptionsEnv |
      node::ProcessInitializationFlags::kNoInitializeCppgc;

  auto init_result = node::InitializeOncePerProcess(
      args,
      static_cast<node::ProcessInitializationFlags::Flags>(init_flags));

  for (const std::string& err : init_result->errors()) {
    std::fprintf(stderr, "[smoke] init error: %s\n", err.c_str());
  }
  if (init_result->early_return() != 0) {
    return init_result->exit_code();
  }

  std::unique_ptr<node::MultiIsolatePlatform> platform =
      node::MultiIsolatePlatform::Create(2);
  v8::V8::InitializePlatform(platform.get());
  cppgc::InitializeProcess(platform->GetPageAllocator());
  v8::V8::Initialize();

  int exit_code = 0;
  {
    std::vector<std::string> errors;
    std::unique_ptr<node::CommonEnvironmentSetup> setup =
        node::CommonEnvironmentSetup::Create(
            platform.get(),
            &errors,
            init_result->args(),
            init_result->exec_args());

    if (!setup) {
      for (const std::string& err : errors) {
        std::fprintf(stderr, "[smoke] env setup error: %s\n", err.c_str());
      }
      exit_code = 1;
    } else {
      v8::Isolate* isolate = setup->isolate();
      node::Environment* env = setup->env();

      {
        v8::Locker locker(isolate);
        v8::Isolate::Scope isolate_scope(isolate);
        v8::HandleScope handle_scope(isolate);
        v8::Context::Scope context_scope(setup->context());

        v8::MaybeLocal<v8::Value> load_ret = node::LoadEnvironment(
            env,
            "const assert = require('node:assert');"
            "const crypto = require('node:crypto');"
            "assert.strictEqual(crypto.createHash('sha256').update('libnode').digest('hex').length, 64);"
            "console.log('[smoke] embedded libnode OK:', process.version, process.platform, process.arch);");

        if (load_ret.IsEmpty()) {
          exit_code = 1;
        } else {
          exit_code = node::SpinEventLoop(env).FromMaybe(1);
        }
      }

      node::Stop(env);
    }
  }

  std::printf("[smoke] libuv=%s\n", uv_version_string());

  cppgc::ShutdownProcess();
  v8::V8::Dispose();
  v8::V8::DisposePlatform();
  node::TearDownOncePerProcess();

  return exit_code;
}
