using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;

namespace ComfiO
{
    internal static class ComfiOLauncher
    {
        private static bool HasFastApi(string py)
        {
            if (string.IsNullOrEmpty(py) || !File.Exists(py)) return false;
            try
            {
                Process p = Process.Start(new ProcessStartInfo
                {
                    FileName = py,
                    Arguments = "-c \"import fastapi, uvicorn\"",
                    UseShellExecute = false,
                    CreateNoWindow = true,
                    WindowStyle = ProcessWindowStyle.Hidden
                });
                if (p == null) return false;
                if (!p.WaitForExit(3500)) { try { p.Kill(); } catch { } return false; }
                return p.ExitCode == 0;
            }
            catch { return false; }
        }

        private static string FindPythonExe(string exeDir, bool requireFastApi)
        {
            List<string> candidates = new List<string>();
            candidates.Add(Path.Combine(exeDir, "runtime", "python.exe"));
            candidates.Add(Path.Combine(exeDir, "python_embeded", "python.exe"));

            string parent1 = Directory.GetParent(exeDir) != null ? Directory.GetParent(exeDir).FullName : exeDir;
            candidates.Add(Path.Combine(parent1, "App", "python_embeded", "python.exe"));
            candidates.Add(Path.Combine(parent1, "python_embeded", "python.exe"));

            // Saved instances in AppData\Local\ComfiO\user_data\comfy_instances.json
            string localApp = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            string instJson = Path.Combine(localApp, "ComfiO", "user_data", "comfy_instances.json");
            if (File.Exists(instJson))
            {
                try
                {
                    string txt = File.ReadAllText(instJson);
                    foreach (Match m in Regex.Matches(txt, "\"python_exe\"\\s*:\\s*\"([^\"]+)\""))
                    {
                        candidates.Add(m.Groups[1].Value.Replace("\\\\", "\\"));
                    }
                }
                catch { }
            }

            // Common local Python distributions
            string home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            candidates.Add(Path.Combine(home, "miniconda3", "python.exe"));
            candidates.Add(Path.Combine(home, "anaconda3", "python.exe"));

            string pathEnv = Environment.GetEnvironmentVariable("PATH") ?? "";
            foreach (string dir in pathEnv.Split(';'))
            {
                if (string.IsNullOrWhiteSpace(dir)) continue;
                try { candidates.Add(Path.Combine(dir.Trim(), "python.exe")); } catch { }
            }

            // Quick shallow scan on drives for a portable ComfyUI python_embeded if needed
            foreach (DriveInfo di in DriveInfo.GetDrives())
            {
                if (di.DriveType != DriveType.Fixed) continue;
                try
                {
                    foreach (string d1 in Directory.GetDirectories(di.RootDirectory.FullName))
                    {
                        string bn = Path.GetFileName(d1).ToLowerInvariant();
                        if (bn == "windows" || bn.StartsWith("program files") || bn.StartsWith("$")) continue;
                        candidates.Add(Path.Combine(d1, "App", "python_embeded", "python.exe"));
                        candidates.Add(Path.Combine(d1, "python_embeded", "python.exe"));
                        try
                        {
                            foreach (string d2 in Directory.GetDirectories(d1))
                            {
                                candidates.Add(Path.Combine(d2, "App", "python_embeded", "python.exe"));
                                candidates.Add(Path.Combine(d2, "python_embeded", "python.exe"));
                            }
                        }
                        catch { }
                    }
                }
                catch { }
            }

            HashSet<string> tried = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            string firstExisting = null;
            foreach (string c in candidates)
            {
                if (string.IsNullOrWhiteSpace(c)) continue;
                string norm;
                try { norm = Path.GetFullPath(c); } catch { continue; }
                if (!tried.Add(norm) || !File.Exists(norm)) continue;
                if (firstExisting == null) firstExisting = norm;
                if (!requireFastApi || HasFastApi(norm)) return norm;
            }
            return firstExisting;
        }

        private static int FindFreePort(int start)
        {
            for (int port = start; port < start + 30; port++)
            {
                try
                {
                    TcpListener l = new TcpListener(IPAddress.Loopback, port);
                    l.Start();
                    l.Stop();
                    return port;
                }
                catch { }
            }
            return start;
        }

        private static string FindAppBrowserExe()
        {
            string pf86 = Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86);
            string pf = Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles);
            string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            string[] browsers = new[]
            {
                Path.Combine(pf86, "Microsoft", "Edge", "Application", "msedge.exe"),
                Path.Combine(pf, "Microsoft", "Edge", "Application", "msedge.exe"),
                Path.Combine(pf, "Google", "Chrome", "Application", "chrome.exe"),
                Path.Combine(pf86, "Google", "Chrome", "Application", "chrome.exe"),
                Path.Combine(local, "Google", "Chrome", "Application", "chrome.exe")
            };
            foreach (string b in browsers)
            {
                if (File.Exists(b)) return b;
            }
            return null;
        }

        [STAThread]
        public static int Main(string[] args)
        {
            string exeDir = Path.GetDirectoryName(Application.ExecutablePath);
            string mainPy = Path.Combine(exeDir, "desktop", "core", "main.py");
            string distIndex = Path.Combine(exeDir, "desktop", "ui", "dist", "index.html");

            foreach (string arg in args)
            {
                if (string.Equals(arg, "--check-only", StringComparison.OrdinalIgnoreCase))
                {
                    string checkPy = FindPythonExe(exeDir, false);
                    bool ok = File.Exists(mainPy) && File.Exists(distIndex) && !string.IsNullOrEmpty(checkPy);
                    Console.WriteLine(ok
                        ? ("ComfiO OK | python=" + checkPy + " | core=" + mainPy)
                        : ("ComfiO CHECK FAILED | mainPy=" + File.Exists(mainPy) + " | distIndex=" + File.Exists(distIndex) + " | py=" + (checkPy ?? "missing")));
                    return ok ? 0 : 1;
                }
            }

            if (!File.Exists(mainPy))
            {
                MessageBox.Show("Missing ComfiO runtime: " + mainPy, "ComfiO Studio OS", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 2;
            }

            string pyExe = FindPythonExe(exeDir, true);
            if (string.IsNullOrEmpty(pyExe))
            {
                MessageBox.Show("No Python runtime with FastAPI + Uvicorn found. Install Python 3.10+ (pip install fastapi uvicorn) or ensure a ComfyUI Portable install is present.", "ComfiO Studio OS", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 3;
            }

            int port = FindFreePort(7890);
            ProcessStartInfo psi = new ProcessStartInfo
            {
                FileName = pyExe,
                Arguments = "\"" + mainPy + "\" --no-browser --port " + port,
                WorkingDirectory = exeDir,
                UseShellExecute = false,
                CreateNoWindow = true,
                WindowStyle = ProcessWindowStyle.Hidden
            };

            Process coreProc = Process.Start(psi);
            string url = "http://127.0.0.1:" + port + "/";

            bool ready = false;
            for (int i = 0; i < 60; i++)
            {
                try
                {
                    using (WebClient wc = new WebClient())
                    {
                        string h = wc.DownloadString(url + "api/health");
                        if (!string.IsNullOrEmpty(h)) { ready = true; break; }
                    }
                }
                catch { }
                Thread.Sleep(250);
            }

            string browser = FindAppBrowserExe();
            if (!string.IsNullOrEmpty(browser))
            {
                string localUd = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "ComfiO", "shell_profile");
                Directory.CreateDirectory(localUd);
                ProcessStartInfo bPsi = new ProcessStartInfo
                {
                    FileName = browser,
                    Arguments = "--app=\"" + url + "\" --user-data-dir=\"" + localUd + "\" --window-size=1480,940",
                    UseShellExecute = false
                };
                Process uiProc = Process.Start(bPsi);
                if (ready && uiProc != null)
                {
                    uiProc.WaitForExit();
                    try { if (coreProc != null && !coreProc.HasExited) coreProc.Kill(); } catch { }
                }
            }
            else
            {
                Process.Start(new ProcessStartInfo { FileName = url, UseShellExecute = true });
            }
            return 0;
        }
    }
}
