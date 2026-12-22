package ru.rgau.fiduceagro.demo;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.print.PrintManager;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;

public final class MainActivity extends Activity {
    private static final String APP_URL = "file:///android_asset/index.html";
    private static final int SAVE_REPORT = 1;
    private WebView webView;
    private byte[] pendingExport;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        webView = new WebView(this);
        webView.getSettings().setJavaScriptEnabled(true);
        webView.getSettings().setDomStorageEnabled(true);
        webView.getSettings().setAllowFileAccess(false);
        webView.getSettings().setAllowContentAccess(false);
        webView.getSettings().setBlockNetworkLoads(true);
        webView.setWebChromeClient(new WebChromeClient());
        webView.setWebViewClient(new LocalPageClient());
        webView.addJavascriptInterface(new Files(), "FiduceFiles");
        setContentView(webView);
        webView.loadUrl(APP_URL);
    }

    private static final class LocalPageClient extends WebViewClient {
        @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            return !APP_URL.equals(request.getUrl().toString());
        }
    }

    public final class Files {
        @JavascriptInterface public void saveText(String name, String text, String type) {
            runOnUiThread(() -> chooseReportLocation(name, text, type));
        }

        @JavascriptInterface public void printReport() {
            runOnUiThread(() -> {
                PrintManager manager = getSystemService(PrintManager.class);
                if (manager == null) {
                    notifyUser("Печать недоступна на этом устройстве");
                    return;
                }
                manager.print("Fiduce Agro", webView.createPrintDocumentAdapter("Fiduce Agro"), null);
            });
        }
    }

    private void chooseReportLocation(String name, String text, String type) {
        if (pendingExport != null) return;
        if (name == null || !name.matches("fiduce-[a-z-]+-[0-9]{8}-[0-9]{4}\\.(txt|csv|json)") ||
                text == null || text.length() > 16_000_000 ||
                !("text/plain".equals(type) || "text/csv".equals(type) || "application/json".equals(type))) {
            notifyUser("Не удалось подготовить файл");
            return;
        }
        pendingExport = text.getBytes(StandardCharsets.UTF_8);
        Intent create = new Intent(Intent.ACTION_CREATE_DOCUMENT)
                .addCategory(Intent.CATEGORY_OPENABLE)
                .setType(type)
                .putExtra(Intent.EXTRA_TITLE, name);
        try {
            startActivityForResult(create, SAVE_REPORT);
        } catch (android.content.ActivityNotFoundException error) {
            pendingExport = null;
            notifyUser("Системное сохранение файлов недоступно");
        }
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request != SAVE_REPORT) return;
        byte[] export = pendingExport;
        pendingExport = null;
        if (result != RESULT_OK || data == null || data.getData() == null) return;
        if (export == null) {
            notifyUser("Повторите экспорт отчёта");
            return;
        }
        try (OutputStream output = getContentResolver().openOutputStream(data.getData(), "wt")) {
            if (output == null) throw new IOException("No output stream");
            output.write(export);
        } catch (IOException | SecurityException error) {
            notifyUser("Не удалось сохранить файл");
            return;
        }
        notifyUser("Файл сохранён");
    }

    private void notifyUser(String message) {
        Toast.makeText(this, message, Toast.LENGTH_SHORT).show();
    }
}
