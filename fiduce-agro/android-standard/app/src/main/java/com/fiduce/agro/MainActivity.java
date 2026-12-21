package com.fiduce.agro;
import android.app.Activity;
import android.os.Bundle;
import android.webkit.WebView;
import android.webkit.WebChromeClient;
public class MainActivity extends Activity {
 @Override protected void onCreate(Bundle b) {
  super.onCreate(b);
  getWindow().setStatusBarColor(0xfff1f2f3);
  getWindow().setNavigationBarColor(0xfff1f2f3);
  getWindow().getDecorView().setSystemUiVisibility(8192|16);
  WebView w = new WebView(this);
  w.getSettings().setJavaScriptEnabled(true);
  w.getSettings().setDomStorageEnabled(true);
  w.setWebChromeClient(new WebChromeClient());
  setContentView(w);
  w.loadUrl("file:///android_asset/index.html");
 }
}
