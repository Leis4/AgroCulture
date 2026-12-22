package ru.rgau.fiduceagro

import android.app.ProgressDialog
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.widget.Toast
import androidx.activity.enableEdgeToEdge
import java.io.File
import java.io.FileOutputStream

class MainActivity : TauriActivity() {
  override fun onCreate(savedInstanceState: Bundle?) {
    enableEdgeToEdge()
    super.onCreate(savedInstanceState)
    prepareBundledModel()
  }

  /**
   * FULL-сборка кладёт Qwen GGUF в assets/llm/model.gguf. При первом запуске
   * копируем его в filesDir/llm/model.gguf, где Rust-ядро автоматически находит
   * модельный пакет. В обычной (не FULL) сборке ассета нет — метод ничего не делает.
   */
  private fun prepareBundledModel() {
    val assetPath = "llm/model.gguf"
    val sizePath = "llm/model.size"
    val targetDir = File(filesDir, "llm")
    val target = File(targetDir, "model.gguf")
    val expected: Long = try {
      assets.open(sizePath).bufferedReader().use { it.readText().trim().toLong() }
    } catch (_: Exception) {
      return
    }
    if (expected <= 0L) return
    if (target.isFile && target.length() == expected) return

    val dialog = ProgressDialog(this).apply {
      setTitle("Fiduce Agro")
      setMessage("Подготовка локальной модели Qwen…")
      setProgressStyle(ProgressDialog.STYLE_HORIZONTAL)
      max = 100
      setCancelable(false)
      show()
    }
    Thread {
      val main = Handler(Looper.getMainLooper())
      var copied = 0L
      var lastPct = -1
      val tmp = File(targetDir, "model.gguf.part")
      try {
        targetDir.mkdirs()
        assets.open(assetPath).use { input ->
          FileOutputStream(tmp).use { output ->
            val buf = ByteArray(1 shl 20)
            while (true) {
              val n = input.read(buf)
              if (n <= 0) break
              output.write(buf, 0, n)
              copied += n
              val pct = ((copied * 100L) / expected).toInt().coerceIn(0, 100)
              if (pct != lastPct) {
                lastPct = pct
                main.post { dialog.progress = pct }
              }
            }
            output.fd.sync()
          }
        }
        if (target.exists()) target.delete()
        if (!tmp.renameTo(target)) {
          tmp.copyTo(target, overwrite = true)
          tmp.delete()
        }
        if (target.length() != expected) {
          throw IllegalStateException("Размер модели не совпадает")
        }
      } catch (e: Exception) {
        tmp.delete()
        main.post {
          Toast.makeText(
            applicationContext,
            "Не удалось подготовить локальную модель: " + (e.message ?: "ошибка"),
            Toast.LENGTH_LONG
          ).show()
        }
      } finally {
        main.post {
          try {
            dialog.dismiss()
          } catch (_: Exception) {
          }
        }
      }
    }.start()
  }
}
