// Fiduce Agro — минимальная C++-обёртка над llama.cpp.
// Экспортирует стабильный C ABI для Rust-ядра: загрузка модели, потоковая
// генерация с отменой, освобождение памяти. Все вычисления LLM выполняет
// llama.cpp (C++), Rust отвечает за контекст, инструменты и маршрутизацию.
#include "llama.h"
#include "ggml-backend.h"

#include <cstring>
#include <mutex>
#include <string>
#include <vector>

#if defined(_WIN32)
#define FIDUCE_API __declspec(dllexport)
#else
#define FIDUCE_API __attribute__((visibility("default")))
#endif

struct FiduceLlm {
    llama_model * model = nullptr;
    llama_context * ctx = nullptr;
    const llama_vocab * vocab = nullptr;
    int n_ctx = 0;
    std::mutex mutex;
};

#if defined(_WIN32)
#include <windows.h>
#else
#include <dlfcn.h>
#endif

static std::string own_module_dir() {
#if defined(_WIN32)
    HMODULE mod = nullptr;
    if (!GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                            reinterpret_cast<LPCSTR>(&own_module_dir), &mod) || !mod) {
        return std::string();
    }
    char buf[1024];
    DWORD n = GetModuleFileNameA(mod, buf, static_cast<DWORD>(sizeof(buf)));
    if (n > 0 && n < sizeof(buf)) {
        std::string path(buf, n);
        size_t slash = path.find_last_of("/\\");
        if (slash != std::string::npos) return path.substr(0, slash);
    }
#else
    Dl_info info;
    if (dladdr(reinterpret_cast<void *>(&own_module_dir), &info) && info.dli_fname) {
        std::string path(info.dli_fname);
        size_t slash = path.find_last_of('/');
        if (slash != std::string::npos) return path.substr(0, slash);
    }
#endif
    return std::string();
}

struct FiduceLlmConfig {
    int n_ctx;
    int n_gpu_layers;
    int n_threads;
    int n_batch;
};

using fiduce_token_cb = int (*)(const char * piece, int len, void * user);
using fiduce_cancel_cb = int (*)(void * user);

static void set_error(char * err, int err_len, const char * msg) {
    if (err && err_len > 0) {
        std::snprintf(err, static_cast<size_t>(err_len), "%s", msg ? msg : "LLM error");
    }
}

static void batch_set_tokens(llama_batch_ext * batch, const llama_token * tokens, int32_t n_tokens, llama_pos pos_0) {
    llama_batch_ext_clear(batch);
    for (int32_t i = 0; i < n_tokens; ++i) {
        const int32_t idx = llama_batch_ext_add_token(batch, 0, tokens[i]);
        const llama_pos pos = pos_0 + i;
        llama_batch_ext_set_pos(batch, idx, &pos);
    }
    llama_batch_ext_set_output_logits(batch, n_tokens - 1, true);
}

extern "C" {

FIDUCE_API void * fiduce_llm_open(const char * model_path, const char * lib_dir, const FiduceLlmConfig * cfg, char * err, int err_len) {
    if (!model_path || !cfg) {
        set_error(err, err_len, "invalid arguments");
        return nullptr;
    }
    llama_backend_init();
    // Динамические ggml-бэкенды (CPU / Vulkan) лежат рядом с моделью.
    std::string backend_dir = (lib_dir && lib_dir[0]) ? std::string(lib_dir) : own_module_dir();
    if (backend_dir.empty()) {
        std::string mpath(model_path);
        const size_t slash = mpath.find_last_of("/\\");
        if (slash != std::string::npos) backend_dir = mpath.substr(0, slash);
    }
    if (!backend_dir.empty()) {
        ggml_backend_load_all_from_path(backend_dir.c_str());
    } else {
        ggml_backend_load_all();
    }
    llama_model_params mparams = llama_model_default_params();
    mparams.n_gpu_layers = cfg->n_gpu_layers;
    llama_model * model = llama_model_load_from_file(model_path, mparams);
    if (!model) {
        set_error(err, err_len, "failed to load model");
        return nullptr;
    }
    llama_context_params cparams = llama_context_default_params();
    cparams.n_ctx = static_cast<uint32_t>(cfg->n_ctx > 0 ? cfg->n_ctx : 4096);
    const int n_batch = cfg->n_batch > 0 ? cfg->n_batch : 256;
    cparams.n_batch = static_cast<uint32_t>(n_batch);
    cparams.n_ubatch = static_cast<uint32_t>(n_batch);
    if (cfg->n_threads > 0) {
        cparams.n_threads = cfg->n_threads;
        cparams.n_threads_batch = cfg->n_threads;
    }
    llama_context * ctx = llama_init_from_model(model, cparams);
    if (!ctx) {
        llama_model_free(model);
        set_error(err, err_len, "failed to create context");
        return nullptr;
    }
    auto * h = new FiduceLlm();
    h->model = model;
    h->ctx = ctx;
    h->vocab = llama_model_get_vocab(model);
    h->n_ctx = static_cast<int>(cparams.n_ctx);
    return h;
}

FIDUCE_API void fiduce_llm_close(void * handle) {
    auto * h = static_cast<FiduceLlm *>(handle);
    if (!h) return;
    {
        std::lock_guard<std::mutex> lock(h->mutex);
        if (h->ctx) { llama_free(h->ctx); h->ctx = nullptr; }
        if (h->model) { llama_model_free(h->model); h->model = nullptr; }
        h->vocab = nullptr;
    }
    delete h;
}

FIDUCE_API int fiduce_llm_ctx_size(void * handle) {
    auto * h = static_cast<FiduceLlm *>(handle);
    return h ? h->n_ctx : 0;
}

// Возвращает: 0 — успех, 1 — отменено, <0 — ошибка.
FIDUCE_API int fiduce_llm_generate(
    void * handle,
    const char * prompt,
    int max_tokens,
    float temperature,
    int top_k,
    float top_p,
    int seed,
    const char * stop,
    fiduce_token_cb on_token,
    fiduce_cancel_cb is_cancelled,
    void * cancel_user,
    void * user
) {
    auto * h = static_cast<FiduceLlm *>(handle);
    if (!h || !prompt || !h->ctx || !h->vocab) return -1;
    std::lock_guard<std::mutex> lock(h->mutex);
    const llama_vocab * vocab = h->vocab;
    const int n_ctx = h->n_ctx;

    const int n_prompt = -llama_tokenize(vocab, prompt, static_cast<int>(std::strlen(prompt)), nullptr, 0, true, true);
    if (n_prompt <= 0) return -2;
    if (n_prompt >= n_ctx - 16) return -3;
    std::vector<llama_token> tokens(static_cast<size_t>(n_prompt));
    if (llama_tokenize(vocab, prompt, static_cast<int>(std::strlen(prompt)), tokens.data(), n_prompt, true, true) < 0) {
        return -2;
    }

    llama_memory_clear(llama_get_memory(h->ctx), true);

    auto sparams = llama_sampler_chain_default_params();
    llama_sampler * smpl = llama_sampler_chain_init(sparams);
    if (!smpl) return -4;
    if (temperature <= 0.0f) {
        llama_sampler_chain_add(smpl, llama_sampler_init_greedy());
    } else {
        if (top_k > 0) llama_sampler_chain_add(smpl, llama_sampler_init_top_k(top_k));
        if (top_p > 0.0f && top_p < 1.0f) llama_sampler_chain_add(smpl, llama_sampler_init_top_p(top_p, 1));
        llama_sampler_chain_add(smpl, llama_sampler_init_temp(temperature));
        llama_sampler_chain_add(smpl, llama_sampler_init_dist(seed));
    }

    llama_batch_ext * batch = llama_batch_ext_init(h->ctx);
    if (!batch) { llama_sampler_free(smpl); return -4; }

    const int n_batch = static_cast<int>(llama_n_batch(h->ctx));
    int rc = 0;
    for (int off = 0; off < n_prompt; off += n_batch) {
        if (is_cancelled && is_cancelled(cancel_user)) { rc = 1; break; }
        const int n = (n_prompt - off < n_batch) ? (n_prompt - off) : n_batch;
        batch_set_tokens(batch, tokens.data() + off, n, off);
        const int32_t pr = llama_process(h->ctx, LLAMA_PROCESS_TYPE_DECODE, batch);
        if (pr != 0) { rc = -5; break; }
    }

    std::string pending;
    std::string stop_s(stop ? stop : "");
    int n_pos = n_prompt;
    if (rc == 0) {
        for (int i = 0; i < max_tokens; ++i) {
            if (is_cancelled && is_cancelled(cancel_user)) { rc = 1; break; }
            llama_token id = llama_sampler_sample(smpl, h->ctx, -1);
            if (llama_vocab_is_eog(vocab, id)) break;
            char buf[256];
            int n = llama_token_to_piece(vocab, id, buf, sizeof(buf), 0, true);
            if (n < 0) { rc = -6; break; }
            if (n > 0) {
                pending.append(buf, static_cast<size_t>(n));
                // Стоп-последовательность удерживаем в буфере и не отдаём в UI.
                if (!stop_s.empty()) {
                    const size_t found = pending.find(stop_s);
                    if (found != std::string::npos) {
                        std::string emit = pending.substr(0, found);
                        if (!emit.empty() && on_token) on_token(emit.data(), static_cast<int>(emit.size()), user);
                        pending.clear();
                        break;
                    }
                    const size_t keep = stop_s.size() - 1;
                    if (pending.size() > keep) {
                        const size_t emit_n = pending.size() - keep;
                        if (on_token) on_token(pending.data(), static_cast<int>(emit_n), user);
                        pending.erase(0, emit_n);
                    }
                } else {
                    if (on_token) on_token(pending.data(), static_cast<int>(pending.size()), user);
                    pending.clear();
                }
            }
            batch_set_tokens(batch, &id, 1, n_pos);
            n_pos += 1;
            const int32_t pr = llama_process(h->ctx, LLAMA_PROCESS_TYPE_DECODE, batch);
            if (pr != 0) { rc = -5; break; }
            if (n_pos >= n_ctx - 1) break;
        }
    }
    if (rc == 0 && !pending.empty() && on_token) {
        on_token(pending.data(), static_cast<int>(pending.size()), user);
    }
    llama_batch_ext_free(batch);
    llama_sampler_free(smpl);
    return rc;
}

} // extern "C"
