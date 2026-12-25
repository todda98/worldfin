using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Threading;

namespace WorldFinLauncher
{
    class Program
    {
        private const string RepoZipUrl = "https://github.com/todda98/worldfin/archive/refs/heads/main.zip";
        private const string RepoGitUrl = "https://github.com/todda98/worldfin.git";
        private const string AppUrl = "http://127.0.0.1:8003";
        private const string HealthUrl = "http://127.0.0.1:8003/health";

        static int Main(string[] args)
        {
            Console.Title = "WorldFin Windows Launcher";
            Console.WriteLine("===========================================");
            Console.WriteLine("  WorldFin - Local Quant Terminal Launcher ");
            Console.WriteLine("===========================================");
            Console.WriteLine();

            try
            {
                ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;

                if (IsServerUp())
                {
                    Console.WriteLine("[OK] WorldFin is already running at " + AppUrl);
                    OpenBrowser(AppUrl);
                    return 0;
                }

                string appDir = ResolveAppDir();
                Console.WriteLine("[INFO] Workspace: " + appDir);

                if (!File.Exists(Path.Combine(appDir, "run_local.py")))
                {
                    InstallRepo(appDir);
                }

                string venvPy = Path.Combine(appDir, ".venv", "Scripts", "python.exe");
                if (!File.Exists(venvPy))
                {
                    SetupVenv(appDir, venvPy);
                }

                string envFile = Path.Combine(appDir, ".env");
                string envExample = Path.Combine(appDir, ".env.example");
                if (!File.Exists(envFile) && File.Exists(envExample))
                {
                    File.Copy(envExample, envFile);
                    Console.WriteLine("[INFO] Created .env from .env.example");
                }

                Console.WriteLine("[INFO] Starting WorldFin local services...");
                var startInfo = new ProcessStartInfo
                {
                    FileName = venvPy,
                    Arguments = "run_local.py",
                    WorkingDirectory = appDir,
                    UseShellExecute = false
                };
                var proc = Process.Start(startInfo);

                Console.Write("[INFO] Waiting for server on " + AppUrl + " ");
                bool ready = false;
                for (int i = 0; i < 60; i++)
                {
                    if (IsServerUp())
                    {
                        ready = true;
                        break;
                    }
                    Console.Write(".");
                    Thread.Sleep(1000);
                }
                Console.WriteLine();

                if (ready)
                {
                    Console.WriteLine("[OK] WorldFin is ready! Opening browser...");
                    OpenBrowser(AppUrl);
                }
                else
                {
                    Console.WriteLine("[WARN] Server is still starting. You can open " + AppUrl + " manually.");
                }

                Console.WriteLine();
                Console.WriteLine("Keep this window open while using WorldFin.");
                Console.WriteLine("Close this window to stop the launcher.");
                if (proc != null && !proc.HasExited)
                {
                    proc.WaitForExit();
                }
                return 0;
            }
            catch (Exception ex)
            {
                Console.WriteLine();
                Console.WriteLine("[ERROR] " + ex.Message);
                Console.WriteLine("Press any key to exit...");
                Console.ReadKey();
                return 1;
            }
        }

        static string ResolveAppDir()
        {
            string exeDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
            if (File.Exists(Path.Combine(exeDir, "run_local.py")))
                return exeDir;

            string localData = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            return Path.Combine(localData, "WorldFin");
        }

        static void InstallRepo(string targetDir)
        {
            Console.WriteLine("[INFO] First launch detected. Downloading WorldFin...");
            string parent = Path.GetDirectoryName(targetDir);
            if (!Directory.Exists(parent))
                Directory.CreateDirectory(parent);

            if (CommandExists("git", "--version"))
            {
                Console.WriteLine("[INFO] Cloning repository with git...");
                RunWait("git", "clone --depth 1 \"" + RepoGitUrl + "\" \"" + targetDir + "\"", parent);
                return;
            }

            string zipPath = Path.Combine(Path.GetTempPath(), "worldfin-main.zip");
            string extractTmp = Path.Combine(Path.GetTempPath(), "worldfin-extract-" + Guid.NewGuid().ToString("N"));
            using (var wc = new WebClient())
            {
                wc.Headers.Add("User-Agent", "WorldFinLauncher/1.0");
                wc.DownloadFile(RepoZipUrl, zipPath);
            }
            ZipFile.ExtractToDirectory(zipPath, extractTmp);
            string inner = Path.Combine(extractTmp, "worldfin-main");
            if (Directory.Exists(targetDir))
                Directory.Delete(targetDir, true);
            Directory.Move(inner, targetDir);
            try { File.Delete(zipPath); } catch { }
            try { Directory.Delete(extractTmp, true); } catch { }
        }

        static void SetupVenv(string appDir, string venvPy)
        {
            string pyCmd = FindPython();
            if (pyCmd == null)
            {
                throw new Exception(
                    "Python 3.11+ was not found on your system.\n" +
                    "Please install Python from https://www.python.org/downloads/ (check 'Add Python to PATH') and run WorldFin.exe again."
                );
            }

            Console.WriteLine("[INFO] Creating virtual environment (.venv)...");
            RunWait(pyCmd, "-m venv .venv", appDir);

            Console.WriteLine("[INFO] Installing dependencies (this runs once and may take a minute)...");
            RunWait(venvPy, "-m pip install --upgrade pip", appDir);
            RunWait(venvPy, "-m pip install -r requirements.txt", appDir);
        }

        static string FindPython()
        {
            if (CommandExists("python", "--version")) return "python";
            if (CommandExists("py", "-3 --version")) return "py";
            return null;
        }

        static bool CommandExists(string exe, string args)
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
            catch
            {
                return false;
            }
        }

        static void RunWait(string exe, string args, string workDir)
        {
            var p = Process.Start(new ProcessStartInfo
            {
                FileName = exe,
                Arguments = args,
                WorkingDirectory = workDir,
                UseShellExecute = false
            });
            p.WaitForExit();
            if (p.ExitCode != 0)
                throw new Exception("Command failed: " + exe + " " + args + " (exit " + p.ExitCode + ")");
        }

        static bool IsServerUp()
        {
            try
            {
                var req = (HttpWebRequest)WebRequest.Create(HealthUrl);
                req.Timeout = 1200;
                using (var resp = (HttpWebResponse)req.GetResponse())
                {
                    return ((int)resp.StatusCode) < 500;
                }
            }
            catch
            {
                return false;
            }
        }

        static void OpenBrowser(string url)
        {
            Process.Start(new ProcessStartInfo
            {
                FileName = url,
                UseShellExecute = true
            });
        }
    }
}
