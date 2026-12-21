"""Подготовка сгенерированного Tauri Android-проекта к release-сборке.

Tauri CLI генерирует `platforms/windows/gen/android` во временную (игнорируемую
git) папку. Скрипт идемпотентно:
1. добавляет signingConfigs.release из переменных окружения
   FIDUCE_KEYSTORE / FIDUCE_KEY_ALIAS / FIDUCE_KEYSTORE_PASSWORD / FIDUCE_KEY_PASSWORD;
2. убирает разрешение INTERNET из итогового манифеста (приложение офлайн).

Запуск: python scripts/prepare_android.py
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
GRADLE = ROOT / "platforms/windows/gen/android/app/build.gradle.kts"
MANIFEST = ROOT / "platforms/windows/gen/android/app/src/main/AndroidManifest.xml"


def patch_gradle() -> None:
    text = GRADLE.read_text(encoding="utf-8")
    if "fiduceStore" in text:
        return
    marker = "android {\n    compileSdk = 36"
    insert = '''val fiduceStore = System.getenv("FIDUCE_KEYSTORE") ?: ""
val fiduceAlias = System.getenv("FIDUCE_KEY_ALIAS") ?: "fiduce"
val fiduceStorePass = System.getenv("FIDUCE_KEYSTORE_PASSWORD") ?: ""
val fiduceKeyPass = System.getenv("FIDUCE_KEY_PASSWORD") ?: ""

android {
    signingConfigs {
        if (fiduceStore.isNotEmpty()) {
            create("release") {
                storeFile = file(fiduceStore)
                storePassword = fiduceStorePass
                keyAlias = fiduceAlias
                keyPassword = fiduceKeyPass
            }
        }
    }
    compileSdk = 36'''
    if marker not in text:
        raise SystemExit("prepare_android: не найден блок android { compileSdk = 36 }")
    text = text.replace(marker, insert, 1)
    marker2 = '        getByName("release") {\n            optimization {'
    repl2 = '''        getByName("release") {
            if (fiduceStore.isNotEmpty()) {
                signingConfig = signingConfigs.getByName("release")
            }
            optimization {'''
    if marker2 not in text:
        raise SystemExit("prepare_android: не найден buildTypes.release")
    text = text.replace(marker2, repl2, 1)
    GRADLE.write_text(text, encoding="utf-8", newline="\n")


def patch_manifest() -> None:
    text = MANIFEST.read_text(encoding="utf-8")
    if "xmlns:tools" not in text:
        text = text.replace(
            '<manifest xmlns:android="http://schemas.android.com/apk/res/android">',
            '<manifest xmlns:android="http://schemas.android.com/apk/res/android" '
            'xmlns:tools="http://schemas.android.com/tools">',
            1,
        )
    if 'tools:node="remove"' not in text:
        old = '    <uses-permission android:name="android.permission.INTERNET" />\n'
        new = '    <uses-permission android:name="android.permission.INTERNET" tools:node="remove" />\n'
        if old not in text:
            raise SystemExit("prepare_android: не найдено разрешение INTERNET")
        text = text.replace(old, new, 1)
    MANIFEST.write_text(text, encoding="utf-8", newline="\n")


def main() -> int:
    if not GRADLE.exists() or not MANIFEST.exists():
        print("prepare_android: нет gen/android — сначала выполните `tauri android init`")
        return 1
    patch_gradle()
    patch_manifest()
    print("prepare_android: signing + offline manifest готовы")
    return 0


if __name__ == "__main__":
    sys.exit(main())
