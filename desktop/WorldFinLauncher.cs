using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace WorldFinSetup
{
    public class SetupForm : Form
    {
        private const string RepoZipUrl = "https://github.com/todda98/worldfin/archive/refs/heads/main.zip";
        private const string RepoGitUrl = "https://github.com/todda98/worldfin.git";
        private const string LicenseApiUrl = "https://worldfin.space/api/license/verify";
        private const string AppUrl = "http://127.0.0.1:8003";
        private const string HealthUrl = "http://127.0.0.1:8003/health";
        private const string AppVersion = "1.1.0";

        private TextBox txtDir;
        private Button btnBrowse;
        private TextBox txtKey;
        private Button btnVerify;
        private Label lblKeyStatus;
        private CheckBox chkLicense;
        private CheckBox chkShortcut;
        private CheckBox chkLaunch;
        private ProgressBar progress;
        private TextBox txtLog;
        private Button btnInstall;
        private Button btnClose;
        private string verifiedLeaseJson = null;

        public SetupForm()
        {
            Text = "WorldFin Setup & Launcher v" + AppVersion;
            Size = new Size(640, 560);
            StartPosition = FormStartPosition.CenterScreen;
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            BackColor = Color.FromArgb(9, 13, 24);
            ForeColor = Color.FromArgb(241, 245, 249);
            Font = new Font("Segoe UI", 9.25f);

            BuildUi();
        }

        private void BuildUi()
        {
            var title = new Label
            {
                Text = "WorldFin  —  Local Quant Terminal",
                Font = new Font("Segoe UI", 16f, FontStyle.Bold),
                ForeColor = Color.FromArgb(248, 250, 252),
                Location = new Point(24, 18),
                AutoSize = true
            };
            var sub = new Label
            {
                Text = "Choose where to install WorldFin, optionally activate a Pro license key, and launch locally.",
                ForeColor = Color.FromArgb(148, 163, 184),
                Location = new Point(26, 50),
                Size = new Size(570, 20)
            };

            // Install folder
            var lblDir = MakeLabel("Install folder:", 26, 86);
            txtDir = new TextBox
            {
                Text = DefaultInstallDir(),
                Location = new Point(26, 108),
                Size = new Size(468, 26),
                BackColor = Color.FromArgb(20, 28, 48),
                ForeColor = Color.White,
                BorderStyle = BorderStyle.FixedSingle
            };
            btnBrowse = MakeButton("Browse...", 504, 106, 92, 26, false);
            btnBrowse.Click += delegate { BrowseFolder(); };

            // Optional license key
            var lblKey = MakeLabel("Pro / License Key (optional — verified with worldfin.space):", 26, 146);
            txtKey = new TextBox
            {
                Location = new Point(26, 168),
                Size = new Size(468, 26),
                BackColor = Color.FromArgb(20, 28, 48),
                ForeColor = Color.FromArgb(56, 189, 248),
                Font = new Font("Consolas", 9.5f),
                BorderStyle = BorderStyle.FixedSingle
            };
            btnVerify = MakeButton("Verify Key", 504, 166, 92, 26, false);
            btnVerify.Click += delegate { VerifyKeyAsync(); };

            lblKeyStatus = new Label
            {
                Text = "No key entered — installs standard open-source edition (AGPL-3.0).",
                ForeColor = Color.FromArgb(100, 116, 139),
                Location = new Point(26, 198),
                Size = new Size(570, 18)
            };

            // License acceptance & options
            chkLicense = new CheckBox
            {
                Text = "I accept the WorldFin License terms (AGPL-3.0 for open-source / Commercial license for Pro use).",
                Location = new Point(26, 224),
                Size = new Size(570, 22),
                ForeColor = Color.FromArgb(203, 213, 225)
            };
            chkLicense.CheckedChanged += delegate { btnInstall.Enabled = chkLicense.Checked; };

            chkShortcut = new CheckBox
            {
                Text = "Create a Desktop shortcut",
                Checked = true,
                Location = new Point(26, 250),
                Size = new Size(240, 22),
                ForeColor = Color.FromArgb(203, 213, 225)
            };
            chkLaunch = new CheckBox
            {
                Text = "Launch WorldFin after setup",
                Checked = true,
                Location = new Point(280, 250),
                Size = new Size(260, 22),
                ForeColor = Color.FromArgb(203, 213, 225)
            };

            // Progress & log
            progress = new ProgressBar
            {
                Location = new Point(26, 286),
                Size = new Size(570, 16),
                Minimum = 0,
                Maximum = 100,
                Value = 0
            };

            txtLog = new TextBox
            {
                Multiline = true,
                ReadOnly = true,
                ScrollBars = ScrollBars.Vertical,
                Location = new Point(26, 312),
                Size = new Size(570, 150),
                BackColor = Color.FromArgb(5, 8, 17),
                ForeColor = Color.FromArgb(148, 163, 184),
                Font = new Font("Consolas", 8.5f),
                BorderStyle = BorderStyle.FixedSingle
            };

            btnInstall = MakeButton("Install & Launch", 360, 476, 146, 34, true);
            btnInstall.Enabled = false;
            btnInstall.Click += delegate { StartInstall(); };

            btnClose = MakeButton("Close", 516, 476, 80, 34, false);
            btnClose.Click += delegate { Close(); };

            Controls.AddRange(new Control[] {
                title, sub, lblDir, txtDir, btnBrowse,
                lblKey, txtKey, btnVerify, lblKeyStatus,
                chkLicense, chkShortcut, chkLaunch,
                progress, txtLog, btnInstall, btnClose
            });

            Log("Ready. Accept the license terms and click 'Install & Launch'.");
            Log("Anonymous Machine ID: " + GetMachineId().Substring(0, 12) + "...");
        }

        private Label MakeLabel(string text, int x, int y)
        {
            return new Label
            {
                Text = text,
                Location = new Point(x, y),
                AutoSize = true,
                ForeColor = Color.FromArgb(203, 213, 225)
            };
        }

        private Button MakeButton(string text, int x, int y, int w, int h, bool primary)
        {
            var b = new Button
            {
                Text = text,
                Location = new Point(x, y),
                Size = new Size(w, h),
                FlatStyle = FlatStyle.Flat,
                ForeColor = Color.White,
                BackColor = primary ? Color.FromArgb(56, 128, 248) : Color.FromArgb(30, 41, 69),
                Cursor = Cursors.Hand
            };
            b.FlatAppearance.BorderColor = primary ? Color.FromArgb(56, 189, 248) : Color.FromArgb(71, 85, 105);
            return b;
        }

        private void BrowseFolder()
        {
            using (var dlg = new FolderBrowserDialog())
            {
                dlg.Description = "Select where to install WorldFin";
                dlg.SelectedPath = txtDir.Text;
                if (dlg.ShowDialog() == DialogResult.OK)
                {
                    txtDir.Text = dlg.SelectedPath;
                }
            }
        }

        private string DefaultInstallDir()
        {
            string exeDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
            if (File.Exists(Path.Combine(exeDir, "run_local.py")))
                return exeDir;
            return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "WorldFin");
        }

        private void SetUiEnabled(bool enabled)
        {
            if (InvokeRequired) { Invoke(new Action<bool>(SetUiEnabled), enabled); return; }
            txtDir.Enabled = enabled;
            btnBrowse.Enabled = enabled;
            txtKey.Enabled = enabled;
            btnVerify.Enabled = enabled;
            chkLicense.Enabled = enabled;
            chkShortcut.Enabled = enabled;
            chkLaunch.Enabled = enabled;
            btnInstall.Enabled = enabled && chkLicense.Checked;
        }

        private void SetProgress(int value)
        {
            if (InvokeRequired) { Invoke(new Action<int>(SetProgress), value); return; }
            progress.Value = Math.Max(0, Math.Min(100, value));
        }

        private void Log(string msg)
        {
            if (InvokeRequired) { Invoke(new Action<string>(Log), msg); return; }
            txtLog.AppendText("[" + DateTime.Now.ToString("HH:mm:ss") + "] " + msg + Environment.NewLine);
        }

        private void SetKeyStatus(string msg, Color color)
        {
            if (InvokeRequired) { Invoke(new Action<string, Color>(SetKeyStatus), msg, color); return; }
            lblKeyStatus.Text = msg;
            lblKeyStatus.ForeColor = color;
        }

        private static string GetMachineId()
        {
            string raw = Environment.MachineName + "|" + Environment.UserDomainName + "|" + Environment.ProcessorCount;
            using (var sha = SHA256.Create())
            {
                byte[] bytes = sha.ComputeHash(Encoding.UTF8.GetBytes(raw));
                var sb = new StringBuilder();
                for (int i = 0; i < 16; i++) sb.Append(bytes[i].ToString("x2"));
                return sb.ToString();
            }
        }

        private void VerifyKeyAsync()
        {
            string key = txtKey.Text.Trim();
            if (string.IsNullOrEmpty(key))
            {
                verifiedLeaseJson = null;
                SetKeyStatus("No key entered — installs standard open-source edition (AGPL-3.0).", Color.FromArgb(148, 163, 184));
                return;
            }
            btnVerify.Enabled = false;
            SetKeyStatus("Contacting worldfin.space license server...", Color.FromArgb(56, 189, 248));
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
                    string payload = "{\"key\":\"" + EscapeJson(key) + "\",\"machine_id\":\"" + GetMachineId() + "\",\"app_version\":\"" + AppVersion + "\"}";
                    var req = (HttpWebRequest)WebRequest.Create(LicenseApiUrl);
                    req.Method = "POST";
                    req.ContentType = "application/json";
                    req.Timeout = 10000;
                    byte[] data = Encoding.UTF8.GetBytes(payload);
                    req.ContentLength = data.Length;
                    using (var s = req.GetRequestStream()) s.Write(data, 0, data.Length);
                    using (var resp = (HttpWebResponse)req.GetResponse())
                    using (var sr = new StreamReader(resp.GetResponseStream()))
                    {
                        string body = sr.ReadToEnd();
                        verifiedLeaseJson = body;
                        SetKeyStatus("License verified and bound to this device!", Color.FromArgb(16, 185, 129));
                        Log("[OK] Server verified license key.");
                    }
                }
                catch (WebException wex)
                {
                    verifiedLeaseJson = null;
                    string err = "License verification failed.";
                    if (wex.Response != null)
                    {
                        try
                        {
                            using (var sr = new StreamReader(wex.Response.GetResponseStream()))
                            {
                                err = "Rejected by server: " + sr.ReadToEnd();
                            }
                        }
                        catch { }
                    }
                    else
                    {
                        err = "Could not reach worldfin.space: " + wex.Message;
                    }
                    SetKeyStatus("Invalid or unreachable license key.", Color.FromArgb(251, 113, 133));
                    Log("[WARN] " + err);
                }
                finally
                {
                    Invoke(new Action(delegate { btnVerify.Enabled = true; }));
                }
            });
        }

        private static string EscapeJson(string s)
        {
            return s.Replace("\\", "\\\\").Replace("\"", "\\\"");
        }

        private void StartInstall()
        {
            string appDir = txtDir.Text.Trim();
            if (string.IsNullOrEmpty(appDir))
            {
                MessageBox.Show("Please select a valid install folder.", "WorldFin Setup", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }
            bool createShortcut = chkShortcut.Checked;
            bool launchAfter = chkLaunch.Checked;
            SetUiEnabled(false);

            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
                    SetProgress(10);
                    Log("Target folder: " + appDir);

                    if (!File.Exists(Path.Combine(appDir, "run_local.py")))
                    {
                        Log("Downloading WorldFin package...");
                        InstallRepo(appDir);
                    }
                    else
                    {
                        Log("Existing WorldFin installation detected.");
                    }
                    SetProgress(40);

                    string venvPy = Path.Combine(appDir, ".venv", "Scripts", "python.exe");
                    if (!File.Exists(venvPy))
                    {
                        string pyCmd = FindPython();
                        if (pyCmd == null)
                            throw new Exception("Python 3.11+ was not found on PATH. Install Python from https://www.python.org/downloads/ and try again.");

                        Log("Creating Python virtual environment (.venv)...");
                        RunWait(pyCmd, "-m venv .venv", appDir);
                        SetProgress(60);

                        Log("Installing dependencies (first run takes 1-2 minutes)...");
                        RunWait(venvPy, "-m pip install --upgrade pip", appDir);
                        RunWait(venvPy, "-m pip install -r requirements.txt", appDir);
                    }
                    SetProgress(80);

                    string envFile = Path.Combine(appDir, ".env");
                    string envExample = Path.Combine(appDir, ".env.example");
                    if (!File.Exists(envFile) && File.Exists(envExample))
                    {
                        File.Copy(envExample, envFile);
                        Log("Created .env from .env.example.");
                    }

                    if (!string.IsNullOrEmpty(verifiedLeaseJson))
                    {
                        string lakeDir = Path.Combine(appDir, "lake");
                        Directory.CreateDirectory(lakeDir);
                        File.WriteAllText(Path.Combine(lakeDir, "license.json"), verifiedLeaseJson, Encoding.UTF8);
                        Log("Saved verified license lease to lake\\license.json.");
                    }

                    if (createShortcut)
                    {
                        CreateDesktopShortcut(venvPy, appDir);
                        Log("Created Desktop shortcut 'WorldFin'.");
                    }

                    SetProgress(92);
                    if (launchAfter)
                    {
                        if (!IsServerUp())
                        {
                            Log("Starting WorldFin local services...");
                            Process.Start(new ProcessStartInfo
                            {
                                FileName = venvPy,
                                Arguments = "run_local.py",
                                WorkingDirectory = appDir,
                                UseShellExecute = false
                            });
                            for (int i = 0; i < 45; i++)
                            {
                                if (IsServerUp()) break;
                                Thread.Sleep(1000);
                            }
                        }
                        Log("Opening " + AppUrl + " in your browser...");
                        Process.Start(new ProcessStartInfo { FileName = AppUrl, UseShellExecute = true });
                    }

                    SetProgress(100);
                    Log("[DONE] WorldFin setup completed successfully!");
                    Invoke(new Action(delegate
                    {
                        btnClose.Text = "Finish";
                        MessageBox.Show("WorldFin is ready!\nInstalled at: " + appDir, "WorldFin Setup Complete", MessageBoxButtons.OK, MessageBoxIcon.Information);
                    }));
                }
                catch (Exception ex)
                {
                    Log("[ERROR] " + ex.Message);
                    Invoke(new Action(delegate
                    {
                        MessageBox.Show(ex.Message, "WorldFin Setup Error", MessageBoxButtons.OK, MessageBoxIcon.Error);
                    }));
                }
                finally
                {
                    SetUiEnabled(true);
                }
            });
        }

        private void InstallRepo(string targetDir)
        {
            string parent = Path.GetDirectoryName(targetDir);
            if (!Directory.Exists(parent)) Directory.CreateDirectory(parent);

            if (CommandExists("git", "--version"))
            {
                Log("Cloning repository via git...");
                RunWait("git", "clone --depth 1 \"" + RepoGitUrl + "\" \"" + targetDir + "\"", parent);
                return;
            }

            string zipPath = Path.Combine(Path.GetTempPath(), "worldfin-main.zip");
            string tmpDir = Path.Combine(Path.GetTempPath(), "worldfin-ext-" + Guid.NewGuid().ToString("N"));
            using (var wc = new WebClient())
            {
                wc.Headers.Add("User-Agent", "WorldFinSetup/" + AppVersion);
                wc.DownloadFile(RepoZipUrl, zipPath);
            }
            ZipFile.ExtractToDirectory(zipPath, tmpDir);
            string inner = Path.Combine(tmpDir, "worldfin-main");
            if (Directory.Exists(targetDir)) Directory.Delete(targetDir, true);
            Directory.Move(inner, targetDir);
            try { File.Delete(zipPath); } catch { }
            try { Directory.Delete(tmpDir, true); } catch { }
        }

        private static void CreateDesktopShortcut(string targetExe, string workDir)
        {
            string desktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
            string lnkPath = Path.Combine(desktop, "WorldFin.lnk");
            Type shellType = Type.GetTypeFromProgID("WScript.Shell");
            if (shellType == null) return;
            object shell = Activator.CreateInstance(shellType);
            object shortcut = shellType.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { lnkPath });
            Type scType = shortcut.GetType();
            scType.InvokeMember("TargetPath", BindingFlags.SetProperty, null, shortcut, new object[] { targetExe });
            scType.InvokeMember("Arguments", BindingFlags.SetProperty, null, shortcut, new object[] { "run_local.py" });
            scType.InvokeMember("WorkingDirectory", BindingFlags.SetProperty, null, shortcut, new object[] { workDir });
            scType.InvokeMember("Description", BindingFlags.SetProperty, null, shortcut, new object[] { "WorldFin Local Quant Terminal" });
            scType.InvokeMember("Save", BindingFlags.InvokeMethod, null, shortcut, null);
        }

        private static string FindPython()
        {
            if (CommandExists("python", "--version")) return "python";
            if (CommandExists("py", "-3 --version")) return "py";
            return null;
        }

        private static bool CommandExists(string exe, string args)
        {
            try
            {
                var p = Process.Start(new ProcessStartInfo
                {
                    FileName = exe,
                    Arguments = args,
                    UseShellExecute = false,
                    CreateNoWindow = true,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true
                });
                p.WaitForExit(4000);
                return p.ExitCode == 0;
            }
            catch { return false; }
        }

        private void RunWait(string exe, string args, string workDir)
        {
            Log("> " + exe + " " + args);
            var p = Process.Start(new ProcessStartInfo
            {
                FileName = exe,
                Arguments = args,
                WorkingDirectory = workDir,
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true
            });
            p.WaitForExit();
            if (p.ExitCode != 0)
            {
                string err = p.StandardError.ReadToEnd();
                throw new Exception("Command failed (" + exe + " " + args + "): " + err);
            }
        }

        private static bool IsServerUp()
        {
            try
            {
                var req = (HttpWebRequest)WebRequest.Create(HealthUrl);
                req.Timeout = 1200;
                using (var resp = (HttpWebResponse)req.GetResponse())
                    return ((int)resp.StatusCode) < 500;
            }
            catch { return false; }
        }

        [STAThread]
        static void Main()
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new SetupForm());
        }
    }
}
