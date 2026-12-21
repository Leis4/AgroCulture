/* Мост между HTML-интерфейсом Fiduce Agro и Rust-ядром (Tauri 2).
 * Подключается только в desktop-сборке. В обычном браузере объект
 * window.AgroNative отсутствует, и интерфейс работает на встроенном
 * JS-резерве (для предпросмотра и визуальных тестов).
 */
(function () {
  var tauri = window.__TAURI__;
  var invoke = tauri && tauri.core && tauri.core.invoke;
  if (!invoke) return;
  window.AgroNative = {
    available: true,
    load: function () { return invoke('load_state'); },
    commit: function (state) { return invoke('commit_state', { state: state }); },
    ask: function (state, question) { return invoke('ask_advisor', { state: state, question: question }); },
    reset: function () { return invoke('reset_demo'); },
    importState: function (json) { return invoke('import_state', { json: json }); },
    info: function () { return invoke('app_info'); }
  };
})();
