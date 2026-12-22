/* Мост автономного HTML-интерфейса Fiduce Agro с Rust-ядром (Tauri 2).
 * Регистрирует только реальные команды desktop-сборки. В браузере
 * window.AgroNative отсутствует, и интерфейс работает на встроенном
 * JS-резерве (детерминированный мгновенный режим).
 */
(function () {
  var tauri = window.__TAURI__;
  var invoke = tauri && tauri.core && tauri.core.invoke;
  if (!invoke) return;
  function listenEvent(name, cb) {
    if (!tauri.event || !tauri.event.listen) return Promise.resolve(function () {});
    return tauri.event.listen(name, function (e) { cb(e.payload || {}); });
  }
  window.AgroNative = {
    available: true,
    load: function () { return invoke('load_state'); },
    commit: function (state) { return invoke('commit_state', { state: state }); },
    ask: function (state, question) { return invoke('ask_advisor', { state: state, question: question }); },
    askLlm: function (state, question, requestId) {
      return invoke('ask_advisor_llm', { state: state, question: question, requestId: requestId || '' });
    },
    cancelLlm: function () { return invoke('llm_cancel'); },
    llmStatus: function () { return invoke('llm_status'); },
    onLlmToken: function (cb) { return listenEvent('llm-token', cb); },
    onLlmProgress: function (cb) { return listenEvent('llm-progress', cb); },
    reset: function () { return invoke('reset_demo'); },
    importState: function (json) { return invoke('import_state', { json: json }); },
    info: function () { return invoke('app_info'); }
  };
})();
