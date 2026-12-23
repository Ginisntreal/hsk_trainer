using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace HSKTrainerLauncher
{
    internal static class Program
    {
        private const string AppUrl = "http://127.0.0.1:8000";
        private const string HealthUrl = "http://127.0.0.1:8000/api/health";

        [STAThread]
        private static void Main(string[] args)
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);

            bool noBrowser = false;
            foreach (string arg in args)
            {
                if (string.Equals(arg, "--no-browser", StringComparison.OrdinalIgnoreCase))
                {
                    noBrowser = true;
                }
            }

            // Nếu server đã chạy sẵn trên cổng 8000 -> mở luôn cửa sổ App rồi thoát (Single-instance)
            if (IsServerHealthy(1200))
            {
                if (!noBrowser)
                {
                    OpenAppWindow(preferAppMode: true);
                }
                return;
            }

            Application.Run(new TrayAppContext(noBrowser));
        }

        internal static bool IsServerHealthy(int timeoutMs = 1500)
        {
            try
            {
                HttpWebRequest req = (HttpWebRequest)WebRequest.Create(HealthUrl);
                req.Method = "GET";
                req.Timeout = timeoutMs;
                req.ReadWriteTimeout = timeoutMs;
                using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
                {
                    return resp.StatusCode == HttpStatusCode.OK;
                }
            }
            catch
            {
                return false;
            }
        }

        internal static void OpenAppWindow(bool preferAppMode)
        {
            if (preferAppMode)
            {
                string browserExe = FindChromiumBrowser();
                if (!string.IsNullOrEmpty(browserExe))
                {
                    try
                    {
                        ProcessStartInfo psi = new ProcessStartInfo
                        {
                            FileName = browserExe,
                            Arguments = string.Format("--app={0} --new-window --start-maximized --window-size=1366,860", AppUrl),
                            WindowStyle = ProcessWindowStyle.Maximized,
                            UseShellExecute = false
                        };
                        Process.Start(psi);
                        return;
                    }
                    catch
                    {
                        // Fallback sang trình duyệt mặc định
                    }
                }
            }

            try
            {
                Process.Start(new ProcessStartInfo
                {
                    FileName = AppUrl,
                    UseShellExecute = true
                });
            }
            catch (Exception ex)
            {
                MessageBox.Show(
                    "Không thể tự mở trình duyệt. Hãy truy cập thủ công: " + AppUrl + "\n\nChi tiết: " + ex.Message,
                    "HSK Trainer",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Warning
                );
            }
        }

        private static string FindChromiumBrowser()
        {
            string localAppData = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            string[] candidates = new string[]
            {
                @"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                @"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                @"C:\Program Files\Google\Chrome\Application\chrome.exe",
                @"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                Path.Combine(localAppData, @"Google\Chrome\Application\chrome.exe")
            };

            foreach (string path in candidates)
            {
                if (File.Exists(path))
                {
                    return path;
                }
            }
            return null;
        }
    }

    internal sealed class TrayAppContext : ApplicationContext
    {
        private readonly string _baseDir;
        private readonly string _logPath;
        private readonly bool _noBrowser;
        private readonly NotifyIcon _trayIcon;
        private readonly object _logLock = new object();
        private Process _serverProcess;
        private bool _isShuttingDown;

        public TrayAppContext(bool noBrowser)
        {
            _noBrowser = noBrowser;
            _baseDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
            string dataDir = Path.Combine(_baseDir, "data");
            Directory.CreateDirectory(dataDir);
            _logPath = Path.Combine(dataDir, "app.log");

            Icon appIcon = Icon.ExtractAssociatedIcon(Application.ExecutablePath) ?? SystemIcons.Application;

            ContextMenuStrip menu = new ContextMenuStrip();
            ToolStripMenuItem openAppItem = new ToolStripMenuItem("Mở HSK Trainer (Cửa sổ App)");
            openAppItem.Font = new Font(openAppItem.Font, FontStyle.Bold);
            openAppItem.Click += (s, e) => Program.OpenAppWindow(preferAppMode: true);

            ToolStripMenuItem openBrowserItem = new ToolStripMenuItem("Mở bằng trình duyệt thường");
            openBrowserItem.Click += (s, e) => Program.OpenAppWindow(preferAppMode: false);

            ToolStripMenuItem updateItem = new ToolStripMenuItem("Cập nhật từ GitHub");
            updateItem.Click += (s, e) => RunAutoUpdateAsync();

            ToolStripMenuItem restartItem = new ToolStripMenuItem("Khởi động lại server");
            restartItem.Click += (s, e) => RestartServerAsync();

            ToolStripMenuItem logItem = new ToolStripMenuItem("Xem nhật ký (app.log)");
            logItem.Click += (s, e) => OpenLogFile();

            ToolStripMenuItem exitItem = new ToolStripMenuItem("Thoát HSK Trainer");
            exitItem.Click += (s, e) => ExitApplication();

            menu.Items.Add(openAppItem);
            menu.Items.Add(openBrowserItem);
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add(updateItem);
            menu.Items.Add(restartItem);
            menu.Items.Add(logItem);
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add(exitItem);

            _trayIcon = new NotifyIcon
            {
                Icon = appIcon,
                Text = "HSK Trainer — Học Tiếng Trung Local",
                ContextMenuStrip = menu,
                Visible = true
            };
            _trayIcon.DoubleClick += (s, e) => Program.OpenAppWindow(preferAppMode: true);

            StartServerAsync(openWindowWhenReady: !_noBrowser, showBalloon: !_noBrowser);
        }

        private string ResolvePythonExe(bool preferWindowless)
        {
            string[] candidates = preferWindowless
                ? new string[]
                {
                    Path.Combine(_baseDir, @"python_portable\pythonw.exe"),
                    Path.Combine(_baseDir, @"python_portable\python.exe"),
                    Path.Combine(_baseDir, @".venv\Scripts\pythonw.exe"),
                    Path.Combine(_baseDir, @"venv\Scripts\pythonw.exe"),
                    "pythonw.exe",
                    "python.exe"
                }
                : new string[]
                {
                    Path.Combine(_baseDir, @"python_portable\python.exe"),
                    Path.Combine(_baseDir, @".venv\Scripts\python.exe"),
                    Path.Combine(_baseDir, @"venv\Scripts\python.exe"),
                    "python.exe"
                };

            foreach (string c in candidates)
            {
                if (!c.Contains("\\") || File.Exists(c))
                {
                    return c;
                }
            }
            return "python.exe";
        }

        private void AppendLog(string line)
        {
            if (string.IsNullOrEmpty(line)) return;
            lock (_logLock)
            {
                try
                {
                    File.AppendAllText(
                        _logPath,
                        string.Format("[{0:yyyy-MM-dd HH:mm:ss}] {1}{2}", DateTime.Now, line, Environment.NewLine),
                        Encoding.UTF8
                    );
                }
                catch { }
            }
        }

        private void EnsureDatabaseSynced()
        {
            string dbPath = Path.Combine(_baseDir, @"data\hsk_trainer.db");
            string syncScript = Path.Combine(_baseDir, @"pipeline\sync_db.py");
            if (File.Exists(dbPath) || !File.Exists(syncScript)) return;

            AppendLog("Chưa thấy database -> đang chạy pipeline\\sync_db.py...");
            ProcessStartInfo psi = new ProcessStartInfo
            {
                FileName = ResolvePythonExe(preferWindowless: false),
                Arguments = "\"" + syncScript + "\"",
                WorkingDirectory = _baseDir,
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                StandardOutputEncoding = Encoding.UTF8,
                StandardErrorEncoding = Encoding.UTF8
            };
            using (Process p = Process.Start(psi))
            {
                if (p != null)
                {
                    string outTxt = p.StandardOutput.ReadToEnd();
                    string errTxt = p.StandardError.ReadToEnd();
                    p.WaitForExit(30000);
                    if (!string.IsNullOrWhiteSpace(outTxt)) AppendLog(outTxt.Trim());
                    if (!string.IsNullOrWhiteSpace(errTxt)) AppendLog("ERR: " + errTxt.Trim());
                }
            }
        }

        private void StartServerAsync(bool openWindowWhenReady, bool showBalloon)
        {
            Task.Run(() =>
            {
                try
                {
                    AppendLog("=== Khởi động HSK Trainer ===");
                    EnsureDatabaseSynced();

                    string pyExe = ResolvePythonExe(preferWindowless: true);
                    AppendLog("Python runtime: " + pyExe);

                    ProcessStartInfo psi = new ProcessStartInfo
                    {
                        FileName = pyExe,
                        Arguments = "-m uvicorn app.main:app --host 127.0.0.1 --port 8000",
                        WorkingDirectory = _baseDir,
                        UseShellExecute = false,
                        CreateNoWindow = true,
                        RedirectStandardOutput = true,
                        RedirectStandardError = true,
                        StandardOutputEncoding = Encoding.UTF8,
                        StandardErrorEncoding = Encoding.UTF8
                    };
                    psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";

                    Process proc = new Process { StartInfo = psi, EnableRaisingEvents = true };
                    proc.OutputDataReceived += (s, e) => { if (e.Data != null) AppendLog(e.Data); };
                    proc.ErrorDataReceived += (s, e) => { if (e.Data != null) AppendLog(e.Data); };
                    proc.Start();
                    proc.BeginOutputReadLine();
                    proc.BeginErrorReadLine();
                    _serverProcess = proc;

                    bool ready = false;
                    for (int i = 0; i < 60; i++)
                    {
                        if (_isShuttingDown || proc.HasExited) break;
                        if (Program.IsServerHealthy(600))
                        {
                            ready = true;
                            break;
                        }
                        Thread.Sleep(250);
                    }

                    if (!ready)
                    {
                        if (!_isShuttingDown)
                        {
                            AppendLog("LỖI: Không thể khởi động máy chủ trên cổng 8000.");
                            MessageBox.Show(
                                "Không thể khởi động HSK Trainer trên cổng 8000.\nHãy kiểm tra file data\\app.log để xem chi tiết.",
                                "HSK Trainer",
                                MessageBoxButtons.OK,
                                MessageBoxIcon.Error
                            );
                        }
                        return;
                    }

                    AppendLog("Máy chủ sẵn sàng tại http://127.0.0.1:8000");
                    if (openWindowWhenReady)
                    {
                        Program.OpenAppWindow(preferAppMode: true);
                    }
                    if (showBalloon)
                    {
                        _trayIcon.ShowBalloonTip(
                            3000,
                            "HSK Trainer đã sẵn sàng",
                            "Ứng dụng đang chạy ngầm. Nhấp chuột phải vào biểu tượng này để mở lại, cập nhật hoặc thoát.",
                            ToolTipIcon.Info
                        );
                    }
                }
                catch (Exception ex)
                {
                    AppendLog("LỖI KHỞI ĐỘNG: " + ex);
                    MessageBox.Show(
                        "Lỗi khởi động HSK Trainer:\n" + ex.Message,
                        "HSK Trainer",
                        MessageBoxButtons.OK,
                        MessageBoxIcon.Error
                    );
                }
            });
        }

        private void StopServerProcess()
        {
            Process proc = _serverProcess;
            _serverProcess = null;
            if (proc == null) return;

            try
            {
                if (!proc.HasExited)
                {
                    proc.Kill();
                    proc.WaitForExit(3000);
                }
            }
            catch { }
            finally
            {
                try { proc.Dispose(); } catch { }
            }
        }

        private void RestartServerAsync()
        {
            Task.Run(() =>
            {
                AppendLog("Đang khởi động lại server...");
                StopServerProcess();
                Thread.Sleep(400);
                StartServerAsync(openWindowWhenReady: false, showBalloon: false);
                _trayIcon.ShowBalloonTip(2500, "HSK Trainer", "Đã khởi động lại máy chủ thành công!", ToolTipIcon.Info);
            });
        }

        private void RunAutoUpdateAsync()
        {
            string updateScript = Path.Combine(_baseDir, @"pipeline\auto_update.py");
            if (!File.Exists(updateScript))
            {
                MessageBox.Show("Không tìm thấy pipeline\\auto_update.py.", "HSK Trainer", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }

            _trayIcon.ShowBalloonTip(2500, "HSK Trainer", "Đang tải và kiểm tra cập nhật từ GitHub...", ToolTipIcon.Info);
            Task.Run(() =>
            {
                try
                {
                    ProcessStartInfo psi = new ProcessStartInfo
                    {
                        FileName = ResolvePythonExe(preferWindowless: false),
                        Arguments = "\"" + updateScript + "\" --apply",
                        WorkingDirectory = _baseDir,
                        UseShellExecute = false,
                        CreateNoWindow = true,
                        RedirectStandardOutput = true,
                        RedirectStandardError = true,
                        StandardOutputEncoding = Encoding.UTF8,
                        StandardErrorEncoding = Encoding.UTF8
                    };
                    psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";

                    using (Process p = Process.Start(psi))
                    {
                        string output = p.StandardOutput.ReadToEnd();
                        string err = p.StandardError.ReadToEnd();
                        p.WaitForExit();
                        AppendLog("[Updater] " + output);
                        if (!string.IsNullOrWhiteSpace(err)) AppendLog("[Updater ERR] " + err);

                        if (p.ExitCode == 0)
                        {
                            DialogResult ans = MessageBox.Show(
                                "Cập nhật hoàn tất!\n\n" + output.Trim() + "\n\nBạn có muốn khởi động lại server ngay không?",
                                "HSK Trainer — Cập nhật thành công",
                                MessageBoxButtons.YesNo,
                                MessageBoxIcon.Information
                            );
                            if (ans == DialogResult.Yes)
                            {
                                RestartServerAsync();
                            }
                        }
                        else
                        {
                            MessageBox.Show(
                                "Cập nhật chưa thành công:\n\n" + (string.IsNullOrWhiteSpace(output) ? err : output),
                                "HSK Trainer — Cập nhật",
                                MessageBoxButtons.OK,
                                MessageBoxIcon.Warning
                            );
                        }
                    }
                }
                catch (Exception ex)
                {
                    MessageBox.Show("Lỗi khi cập nhật: " + ex.Message, "HSK Trainer", MessageBoxButtons.OK, MessageBoxIcon.Error);
                }
            });
        }

        private void OpenLogFile()
        {
            try
            {
                if (!File.Exists(_logPath)) File.WriteAllText(_logPath, "", Encoding.UTF8);
                Process.Start(new ProcessStartInfo { FileName = "notepad.exe", Arguments = "\"" + _logPath + "\"", UseShellExecute = true });
            }
            catch { }
        }

        private void ExitApplication()
        {
            _isShuttingDown = true;
            AppendLog("=== Tắt HSK Trainer ===");
            StopServerProcess();
            _trayIcon.Visible = false;
            _trayIcon.Dispose();
            ExitThread();
        }
    }
}
