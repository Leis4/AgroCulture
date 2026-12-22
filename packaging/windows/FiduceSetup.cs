// Fiduce Agro 1.1.1 — автономный Windows-установщик (single-file bootstrapper + ZIP payload).
// Совместим с .NET Framework 4.x (C# 5), собирается штатным csc.exe.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("Fiduce Agro 1.1.1 Setup")]
[assembly: AssemblyDescription("Автономный установщик Fiduce Agro 1.1.1 с локальной LLM Qwen2.5")]
[assembly: AssemblyCompany("Fiduce Agro")]
[assembly: AssemblyProduct("Fiduce Agro")]
[assembly: AssemblyVersion("1.1.1.0")]
[assembly: AssemblyFileVersion("1.1.1.0")]

namespace FiduceAgro.Setup
{
    internal static class Installer
    {
        private const string PayloadMagic = "FIDUCE01";
        private const int FooterSize = 16;
        private const string AppExe = "FiduceAgro.exe";
        private const string WebView2Installer = @"redist\MicrosoftEdgeWebView2RuntimeInstallerX64.exe";

        public static string DefaultInstallDir()
        {
            return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                Path.Combine("Programs", "FiduceAgro"));
        }

        public static void Install(string installDir, Action<int, string> progress, bool silent)
        {
            if (String.IsNullOrWhiteSpace(installDir))
                installDir = DefaultInstallDir();
            installDir = Path.GetFullPath(Environment.ExpandEnvironmentVariables(installDir.Trim().Trim('"')));

            Report(progress, 0, "Подготовка к установке…");
            long payloadBytes = ReadPayloadLength();
            long needed = payloadBytes + (64L << 20);
            string root = Path.GetPathRoot(installDir);
            if (!String.IsNullOrEmpty(root))
            {
                try
                {
                    DriveInfo di = new DriveInfo(root);
                    if (di.AvailableFreeSpace < needed)
                        throw new IOException("Недостаточно свободного места на диске " + root +
                            ". Требуется не менее " + (needed / (1024 * 1024)) + " МБ.");
                }
                catch (ArgumentException) { }
            }

            Directory.CreateDirectory(installDir);
            string installerDir = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
            string redistSource = Path.Combine(installerDir, WebView2Installer);

            Report(progress, 1, "Распаковка Fiduce Agro, библиотек и локальной модели…");
            ExtractPayload(installDir, delegate(long done, long total, string name)
            {
                int pct = total > 0 ? (int)Math.Min(86, 2 + (done * 84 / total)) : 5;
                Report(progress, pct, "Установка: " + name);
            });

            // Если установщик WebView2 лежит рядом с Setup (обычный случай — он включён в payload),
            // он уже распакован в installDir\redist. Если запущен из папки — проверим и рядом.
            string redistExe = Path.Combine(installDir, WebView2Installer);
            if (!File.Exists(redistExe) && File.Exists(redistSource))
                redistExe = redistSource;

            Report(progress, 88, "Проверка WebView2 Runtime…");
            EnsureWebView2(redistExe, progress);

            Report(progress, 94, "Создание ярлыков…");
            string exePath = Path.Combine(installDir, AppExe);
            if (!File.Exists(exePath))
                throw new FileNotFoundException("После распаковки не найден " + AppExe, exePath);
            CreateShortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),
                "Fiduce Agro.lnk"), exePath, installDir);
            CreateShortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs),
                "Fiduce Agro.lnk"), exePath, installDir);

            Report(progress, 100, "Готово");
        }

        private static void Report(Action<int, string> progress, int pct, string text)
        {
            if (progress != null) progress(pct, text);
        }

        private static long ReadPayloadLength()
        {
            using (FileStream fs = new FileStream(Assembly.GetExecutingAssembly().Location, FileMode.Open, FileAccess.Read, FileShare.Read))
            {
                if (fs.Length < FooterSize) throw new InvalidDataException("Повреждён установщик: нет payload.");
                fs.Seek(-FooterSize, SeekOrigin.End);
                byte[] footer = new byte[FooterSize];
                ReadExact(fs, footer, 0, FooterSize);
                string magic = Encoding.ASCII.GetString(footer, 0, 8);
                if (magic != PayloadMagic) throw new InvalidDataException("Повреждён установщик: неверная метка payload.");
                long len = BitConverter.ToInt64(footer, 8);
                if (len <= 0 || len + FooterSize > fs.Length) throw new InvalidDataException("Повреждён установщик: неверный размер payload.");
                return len;
            }
        }

        private static void ExtractPayload(string dest, Action<long, long, string> progress)
        {
            string self = Assembly.GetExecutingAssembly().Location;
            using (FileStream fs = new FileStream(self, FileMode.Open, FileAccess.Read, FileShare.Read))
            {
                fs.Seek(-FooterSize, SeekOrigin.End);
                byte[] footer = new byte[FooterSize];
                ReadExact(fs, footer, 0, FooterSize);
                if (Encoding.ASCII.GetString(footer, 0, 8) != PayloadMagic)
                    throw new InvalidDataException("Повреждён установщик: неверная метка payload.");
                long zipLen = BitConverter.ToInt64(footer, 8);
                long zipOffset = fs.Length - FooterSize - zipLen;
                if (zipOffset < 0) throw new InvalidDataException("Повреждён установщик: смещение payload.");

                using (SubStream sub = new SubStream(fs, zipOffset, zipLen))
                using (ZipArchive zip = new ZipArchive(sub, ZipArchiveMode.Read, false))
                {
                    long total = 0;
                    foreach (ZipArchiveEntry e in zip.Entries) total += e.Length;
                    long done = 0;
                    string destRoot = Path.GetFullPath(dest);
                    if (!destRoot.EndsWith(Path.DirectorySeparatorChar.ToString())) destRoot += Path.DirectorySeparatorChar;
                    byte[] buffer = new byte[1 << 20];
                    long lastReport = 0;
                    foreach (ZipArchiveEntry e in zip.Entries)
                    {
                        string rel = e.FullName.Replace('/', Path.DirectorySeparatorChar);
                        if (String.IsNullOrEmpty(rel) || rel.EndsWith(Path.DirectorySeparatorChar.ToString())) continue;
                        string path = Path.GetFullPath(Path.Combine(destRoot, rel));
                        if (!path.StartsWith(destRoot, StringComparison.OrdinalIgnoreCase))
                            throw new InvalidDataException("Недопустимый путь в установочном пакете: " + e.FullName);
                        string parent = Path.GetDirectoryName(path);
                        if (!String.IsNullOrEmpty(parent)) Directory.CreateDirectory(parent);
                        using (Stream input = e.Open())
                        using (FileStream output = new FileStream(path, FileMode.Create, FileAccess.Write, FileShare.None, 1 << 20))
                        {
                            int n;
                            while ((n = input.Read(buffer, 0, buffer.Length)) > 0)
                            {
                                output.Write(buffer, 0, n);
                                done += n;
                                if (done - lastReport >= (8L << 20))
                                {
                                    lastReport = done;
                                    if (progress != null) progress(done, total, e.FullName);
                                }
                            }
                        }
                        if (progress != null) progress(done, total, e.FullName);
                    }
                }
            }
        }

        private static void ReadExact(Stream stream, byte[] buffer, int offset, int count)
        {
            int read = 0;
            while (read < count)
            {
                int n = stream.Read(buffer, offset + read, count - read);
                if (n <= 0) throw new EndOfStreamException();
                read += n;
            }
        }

        public static bool IsWebView2Installed()
        {
            string[] names = { "pv", "name" };
            RegistryHive[] hives = { RegistryHive.LocalMachine, RegistryHive.CurrentUser };
            RegistryView[] views = { RegistryView.Registry64, RegistryView.Registry32 };
            string[] keys = {
                @"SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}",
                @"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
            };
            foreach (RegistryHive hive in hives)
            {
                foreach (RegistryView view in views)
                {
                    try
                    {
                        using (RegistryKey baseKey = RegistryKey.OpenBaseKey(hive, view))
                        {
                            foreach (string keyName in keys)
                            {
                                using (RegistryKey k = baseKey.OpenSubKey(keyName))
                                {
                                    if (k == null) continue;
                                    object pv = k.GetValue("pv");
                                    string s = pv == null ? "" : pv.ToString().Trim();
                                    if (!String.IsNullOrEmpty(s) && s != "0.0.0.0") return true;
                                }
                            }
                        }
                    }
                    catch { }
                }
            }
            try
            {
                string dir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86),
                    @"Microsoft\EdgeWebView\Application");
                if (Directory.Exists(dir))
                {
                    foreach (string sub in Directory.GetDirectories(dir))
                    {
                        if (Path.GetFileName(sub).Equals("SetupMetrics", StringComparison.OrdinalIgnoreCase)) continue;
                        if (File.Exists(Path.Combine(sub, "msedgewebview2.exe"))) return true;
                    }
                }
            }
            catch { }
            return false;
        }

        private static void EnsureWebView2(string redistExe, Action<int, string> progress)
        {
            if (IsWebView2Installed()) return;
            if (!File.Exists(redistExe))
            {
                // Без WebView2 приложение на современных Windows 10/11 обычно всё равно работает,
                // если runtime установлен в системе. Не прерываем установку из-за отсутствия файла.
                return;
            }
            Report(progress, 90, "Установка WebView2 Runtime (автономно)…");
            bool ok = RunWebView2(redistExe, false);
            if (!ok && !IsWebView2Installed())
                ok = RunWebView2(redistExe, true);
            if (!ok && !IsWebView2Installed())
                throw new InvalidOperationException("Не удалось установить WebView2 Runtime. Установите " + redistExe + " вручную и повторите.");
        }

        private static bool RunWebView2(string exe, bool elevate)
        {
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo(exe, "/silent /install");
                psi.UseShellExecute = elevate;
                if (elevate) psi.Verb = "runas";
                psi.CreateNoWindow = !elevate;
                psi.WindowStyle = ProcessWindowStyle.Hidden;
                using (Process p = Process.Start(psi))
                {
                    if (!p.WaitForExit(300000)) { try { p.Kill(); } catch { } return false; }
                    return p.ExitCode == 0 || IsWebView2Installed();
                }
            }
            catch { return false; }
        }

        private static void CreateShortcut(string lnkPath, string target, string workDir)
        {
            try
            {
                string parent = Path.GetDirectoryName(lnkPath);
                if (!String.IsNullOrEmpty(parent)) Directory.CreateDirectory(parent);
                Type shellType = Type.GetTypeFromProgID("WScript.Shell");
                if (shellType == null) return;
                dynamic shell = Activator.CreateInstance(shellType);
                dynamic link = shell.CreateShortcut(lnkPath);
                link.TargetPath = target;
                link.WorkingDirectory = workDir;
                link.IconLocation = target + ",0";
                link.Description = "Fiduce Agro 1.1.1 — локальный агропомощник";
                link.Save();
            }
            catch { }
        }
    }

    internal sealed class SubStream : Stream
    {
        private readonly Stream inner;
        private readonly long start;
        private readonly long length;
        private long pos;

        public SubStream(Stream inner, long start, long length)
        {
            this.inner = inner;
            this.start = start;
            this.length = length;
            this.pos = 0;
        }

        public override bool CanRead { get { return true; } }
        public override bool CanSeek { get { return true; } }
        public override bool CanWrite { get { return false; } }
        public override long Length { get { return length; } }
        public override long Position { get { return pos; } set { Seek(value, SeekOrigin.Begin); } }
        public override void Flush() { }

        public override int Read(byte[] buffer, int offset, int count)
        {
            long remain = length - pos;
            if (remain <= 0) return 0;
            if (count > remain) count = (int)remain;
            inner.Position = start + pos;
            int n = inner.Read(buffer, offset, count);
            if (n > 0) pos += n;
            return n;
        }

        public override long Seek(long offset, SeekOrigin origin)
        {
            long target;
            if (origin == SeekOrigin.Begin) target = offset;
            else if (origin == SeekOrigin.Current) target = pos + offset;
            else target = length + offset;
            if (target < 0) target = 0;
            if (target > length) target = length;
            pos = target;
            return pos;
        }

        public override void SetLength(long value) { throw new NotSupportedException(); }
        public override void Write(byte[] buffer, int offset, int count) { throw new NotSupportedException(); }
    }

    internal sealed class InstallForm : Form
    {
        private readonly TextBox pathBox;
        private readonly Button browseButton;
        private readonly Button installButton;
        private readonly Button cancelButton;
        private readonly CheckBox launchBox;
        private readonly ProgressBar progress;
        private readonly Label status;
        private bool busy;

        public InstallForm()
        {
            Text = "Fiduce Agro 1.1.1 — Установка";
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            MinimizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            ClientSize = new Size(680, 330);
            BackColor = Color.FromArgb(244, 246, 243);
            Font = new Font("Segoe UI", 9.5f);

            Label title = new Label();
            title.Text = "Fiduce Agro 1.1.1";
            title.Font = new Font("Segoe UI", 18f, FontStyle.Bold);
            title.ForeColor = Color.FromArgb(31, 77, 44);
            title.AutoSize = true;
            title.Location = new Point(24, 20);
            Controls.Add(title);

            Label subtitle = new Label();
            subtitle.Text = "Автономный установщик: приложение, WebView2, llama.cpp/GGML, C++ runtime и локальная модель Qwen2.5 1.5B.";
            subtitle.AutoSize = false;
            subtitle.Size = new Size(630, 44);
            subtitle.Location = new Point(26, 64);
            Controls.Add(subtitle);

            Label dirLabel = new Label();
            dirLabel.Text = "Папка установки:";
            dirLabel.AutoSize = true;
            dirLabel.Location = new Point(26, 124);
            Controls.Add(dirLabel);

            pathBox = new TextBox();
            pathBox.Text = Installer.DefaultInstallDir();
            pathBox.Location = new Point(28, 148);
            pathBox.Size = new Size(530, 28);
            Controls.Add(pathBox);

            browseButton = new Button();
            browseButton.Text = "Обзор…";
            browseButton.Location = new Point(566, 146);
            browseButton.Size = new Size(88, 30);
            browseButton.Click += delegate
            {
                using (FolderBrowserDialog dlg = new FolderBrowserDialog())
                {
                    dlg.Description = "Выберите папку для установки Fiduce Agro";
                    dlg.SelectedPath = pathBox.Text;
                    if (dlg.ShowDialog(this) == DialogResult.OK) pathBox.Text = dlg.SelectedPath;
                }
            };
            Controls.Add(browseButton);

            Label note = new Label();
            note.Text = "Установка выполняется без прав администратора в папку пользователя. Модель и библиотеки уже включены — интернет не требуется.";
            note.AutoSize = false;
            note.Size = new Size(630, 40);
            note.ForeColor = Color.FromArgb(80, 90, 82);
            note.Location = new Point(26, 190);
            Controls.Add(note);

            launchBox = new CheckBox();
            launchBox.Text = "Запустить Fiduce Agro после установки";
            launchBox.Checked = true;
            launchBox.AutoSize = true;
            launchBox.Location = new Point(28, 238);
            Controls.Add(launchBox);

            progress = new ProgressBar();
            progress.Location = new Point(28, 270);
            progress.Size = new Size(626, 16);
            progress.Minimum = 0;
            progress.Maximum = 100;
            Controls.Add(progress);

            status = new Label();
            status.Text = "Готово к установке";
            status.AutoSize = false;
            status.Size = new Size(520, 24);
            status.Location = new Point(28, 294);
            Controls.Add(status);

            installButton = new Button();
            installButton.Text = "Установить";
            installButton.Location = new Point(472, 288);
            installButton.Size = new Size(112, 32);
            installButton.Click += delegate { StartInstall(); };
            Controls.Add(installButton);

            cancelButton = new Button();
            cancelButton.Text = "Отмена";
            cancelButton.Location = new Point(592, 288);
            cancelButton.Size = new Size(80, 32);
            cancelButton.Click += delegate { Close(); };
            Controls.Add(cancelButton);

            FormClosing += delegate(object sender, FormClosingEventArgs e)
            {
                if (busy)
                {
                    e.Cancel = true;
                    MessageBox.Show(this, "Идёт установка. Дождитесь завершения.", "Fiduce Agro", MessageBoxButtons.OK, MessageBoxIcon.Information);
                }
            };
        }

        private void StartInstall()
        {
            if (busy) return;
            string dir = pathBox.Text.Trim();
            if (String.IsNullOrEmpty(dir))
            {
                MessageBox.Show(this, "Укажите папку установки.", "Fiduce Agro", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }
            busy = true;
            installButton.Enabled = false;
            browseButton.Enabled = false;
            pathBox.Enabled = false;
            cancelButton.Enabled = false;
            launchBox.Enabled = false;
            progress.Value = 0;
            status.Text = "Подготовка…";

            Thread thread = new Thread(delegate()
            {
                try
                {
                    Installer.Install(dir, delegate(int pct, string text)
                    {
                        try
                        {
                            BeginInvoke((Action)delegate
                            {
                                int v = Math.Max(0, Math.Min(100, pct));
                                progress.Value = v;
                                status.Text = text;
                            });
                        }
                        catch { }
                    }, false);
                    BeginInvoke((Action)delegate
                    {
                        string exe = Path.Combine(Path.GetFullPath(dir), "FiduceAgro.exe");
                        bool launch = launchBox.Checked;
                        busy = false;
                        cancelButton.Text = "Закрыть";
                        cancelButton.Enabled = true;
                        MessageBox.Show(this, "Fiduce Agro 1.1.1 установлен.\n\nЯрлык создан на рабочем столе и в меню «Пуск».",
                            "Установка завершена", MessageBoxButtons.OK, MessageBoxIcon.Information);
                        Close();
                        if (launch)
                        {
                            try { Process.Start(new ProcessStartInfo(exe, "") { WorkingDirectory = Path.GetDirectoryName(exe) }); }
                            catch { }
                        }
                    });
                }
                catch (Exception ex)
                {
                    BeginInvoke((Action)delegate
                    {
                        busy = false;
                        installButton.Enabled = true;
                        browseButton.Enabled = true;
                        pathBox.Enabled = true;
                        cancelButton.Enabled = true;
                        launchBox.Enabled = true;
                        status.Text = "Ошибка установки";
                        MessageBox.Show(this, "Не удалось установить Fiduce Agro:\n\n" + ex.Message + "\n\n" + ex.GetType().Name,
                            "Fiduce Agro", MessageBoxButtons.OK, MessageBoxIcon.Error);
                    });
                }
            });
            thread.IsBackground = true;
            thread.Start();
        }
    }

    internal static class Program
    {
        [STAThread]
        private static int Main(string[] args)
        {
            bool silent = false;
            string dir = null;
            for (int i = 0; i < args.Length; i++)
            {
                string a = args[i];
                if (a.Equals("/S", StringComparison.OrdinalIgnoreCase) || a.Equals("/SILENT", StringComparison.OrdinalIgnoreCase))
                    silent = true;
                else if (a.StartsWith("/D=", StringComparison.OrdinalIgnoreCase))
                    dir = a.Substring(3).Trim('"');
                else if (a.Equals("/D", StringComparison.OrdinalIgnoreCase) && i + 1 < args.Length)
                    dir = args[++i];
            }
            if (silent)
            {
                try
                {
                    Installer.Install(dir, null, true);
                    return 0;
                }
                catch (Exception ex)
                {
                    try
                    {
                        string log = Path.Combine(Path.GetTempPath(), "FiduceAgro-Setup-error.log");
                        File.WriteAllText(log, ex.ToString(), Encoding.UTF8);
                    }
                    catch { }
                    return 1;
                }
            }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new InstallForm());
            return 0;
        }
    }
}
