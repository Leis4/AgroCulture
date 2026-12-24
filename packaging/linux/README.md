# Сборка полного Linux-пакета

Соберите нативное приложение на Ubuntu 24.04 командой `python3 src/build.py linux`.
Используйте Rust и системные зависимости из основного README.

Возьмите CPU-архив `llama-b13604-bin-ubuntu-x64.tar.gz` из
[релиза llama.cpp b13604](https://github.com/ggml-org/llama.cpp/releases/tag/b13604).
SHA-256 архива: `67a0d80fd05b0deaaf26825eeae23508dc96aef8083047dd6e8029b0a859fd49`.
Скопируйте из него в `dist/linux/llm` файлы и ссылки `libllama.so*` и `libggml*.so*`.
Сохраните символьные ссылки (`cp -a`).

```sh
g++ -std=c++17 -O2 -shared -fPIC -fvisibility=hidden \
  src/llm/fiduce_llm.cpp -Ldist/linux/llm -Wl,-rpath,'$ORIGIN' \
  -lllama -lggml -ldl -o dist/linux/llm/libfiduce_llm.so
python3 packaging/linux/package.py --runtime dist/linux/llm --model /path/to/model.gguf
```

`--model` проверяет SHA-256 зафиксированной в проекте модели Qwen
и собирает отдельный установщик `fiduce-agro-full_1.1.1_amd64.deb` с моделью внутри.
Компактный пакет и портативная сборка содержат приложение и runtime.
Модель можно положить в пользовательский каталог из основного README.
