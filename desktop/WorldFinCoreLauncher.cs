using System;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Threading;

namespace WorldFinCoreLauncher
{
    class Program
    {
        private const string Port = "8004";
        private const string AppUrl = "http://127.0.0.1:8004";
        private const string HealthUrl = "http://127.0.0.1:8004/health";

        static int Main()
        {
            Console.Title = "WorldFin Core (Open-Source Preview — Port " + Port + ")";
            Console.WriteLine("=====================================================");
            Console.WriteLine("  WorldFin Core-Only Preview (WORLDFIN_DISABLE_PRO=1)");
            Console.WriteLine("  Isolated port: " + Port + " (won't touch Pro on 8003)");
            Console.WriteLine("=====================================================");
            Console.WriteLine();

            try
            {
                if (IsServerUp())
                {
                    Console.WriteLine("[OK] WorldFin Core is already running at " + AppUrl);
                    OpenBrowser(AppUrl);
                    return 0;
                }

                string repoDir = FindRepoDir();
                string venvPy = Path.Combine(repoDir, ".venv", "Scripts", "python.exe");
                if (!File.Exists(venvPy))
                {
                    throw new Exception("Virtual environment not found at: " + venvPy);
                }

                var psi = new ProcessStartInfo
                {
                    FileName = venvPy,
                    Arguments = "-m uvicorn services.web.app:app --host 127.0.0.1 --port " + Port,
                    WorkingDirectory = repoDir,
                    UseShellExecute = false
                };
                psi.EnvironmentVariables["WORLDFIN_DISABLE_PRO"] = "1";
                psi.EnvironmentVariables["PYTHONPATH"] = repoDir;

                Console.WriteLine("[INFO] Starting Core-only gateway from " + repoDir + "...");
                var proc = Process.Start(psi);

                for (int i = 0; i < 30; i++)
                {
                    if (IsServerUp())
                    {
                        Console.WriteLine("[OK] Ready! Opening " + AppUrl);
                        OpenBrowser(AppUrl);
                        break;
                    }
                    Thread.Sleep(500);
                }

                Console.WriteLine();
                Console.WriteLine("Keep this window open while testing WorldFin Core.");
                Console.WriteLine("Close this window to stop port " + Port + ".");
                if (proc != null && !proc.HasExited)
                    proc.WaitForExit();
                return 0;
            }
            catch (Exception ex)
            {
                Console.WriteLine("[ERROR] " + ex.Message);
                Console.WriteLine("Press any key to exit...");
                Console.ReadKey();
                return 1;
            }
        }

        static string FindRepoDir()
        {
            string dir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
            for (int i = 0; i < 5; i++)
            {
                if (File.Exists(Path.Combine(dir, "run_local.py")))
                    return dir;
                var parent = Directory.GetParent(dir);
                if (parent == null) break;
                dir = parent.FullName;
            }
            string fallback = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "worldfin");
            if (File.Exists(Path.Combine(fallback, "run_local.py")))
                return fallback;
            throw new Exception("Could not locate worldfin repository directory.");
        }

        static bool IsServerUp()
        {
            try
            {
                var req = (HttpWebRequest)WebRequest.Create(HealthUrl);
                req.Timeout = 1000;
                using (var resp = (HttpWebResponse)req.GetResponse())
                    return ((int)resp.StatusCode) < 500;
            }
            catch { return false; }
        }

        static void OpenBrowser(string url)
        {
            Process.Start(new ProcessStartInfo { FileName = url, UseShellExecute = true });
        }
    }
}
