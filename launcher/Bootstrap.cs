// Start the local UI without installing a system Python or changing PATH.
// Build against the .NET Framework supplied with Windows.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Security.Cryptography;
using System.Web.Script.Serialization;
using System.Windows.Forms;

static class Bootstrap
{
    static readonly string Home = Path.Combine(
        Environment.GetEnvironmentVariable("LOCALAPPDATA") ??
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "OpenMIB");
    static bool check;
    const string Python = @"python\pythonw.exe";

    static string Digest(string path)
    {
        using (SHA256 hash = SHA256.Create())
        using (Stream file = File.OpenRead(path))
            return BitConverter.ToString(hash.ComputeHash(file)).Replace("-", "").ToLowerInvariant();
    }

    // All arguments are file names or switches. File names cannot contain ".
    static string Quote(string value)
    {
        if (value.Contains("\"")) throw new ArgumentException("Unexpected quote in file name.");
        if (value.EndsWith("\\")) value += ".";
        return "\"" + value + "\"";
    }

    static int Run(string program, string args, string cwd, bool wait)
    {
        var job = new ProcessStartInfo(program, args) {
            WorkingDirectory = cwd, CreateNoWindow = true, UseShellExecute = false
        };
        foreach (string key in new [] { "PYTHONHOME", "PYTHONPATH", "TCL_LIBRARY", "TK_LIBRARY" })
            job.EnvironmentVariables.Remove(key);
        using (Process p = Process.Start(job)) {
            if (!wait) return 0;
            if (!p.WaitForExit(120000)) {
                p.Kill();
                throw new TimeoutException("Timed out preparing the setup window.");
            }
            return p.ExitCode;
        }
    }

    static bool Valid(string path, long size, string hex)
    {
        return File.Exists(path) && new FileInfo(path).Length == size && Digest(path) == hex;
    }

    static void Fetch(string url, string dest, long size)
    {
        var request = (HttpWebRequest)WebRequest.Create(url);
        request.UserAgent = "OpenMIB-Windows-Setup";
        request.Timeout = request.ReadWriteTimeout = 90000;
        using (var response = (HttpWebResponse)request.GetResponse()) {
            if (response.ResponseUri.Scheme != "https") throw new IOException("Unexpected redirect.");
            using (var source = response.GetResponseStream())
            using (var output = File.Open(dest, FileMode.CreateNew, FileAccess.Write)) {
                byte[] block = new byte[1024 * 128];
                int used;
                while ((used = source.Read(block, 0, block.Length)) > 0) {
                    if (output.Length + used > size) throw new IOException("Unexpected download size.");
                    output.Write(block, 0, used);
                }
            }
        }
    }

    static string Runtime(string app, string kit)
    {
        string recipe = Path.Combine(app, "data", "setup.json");
        string version = Digest(recipe);
        string shared = Path.Combine(Home, "tools", version.Substring(0, 16));
        foreach (string path in new [] { kit, shared }) {
            if (String.IsNullOrEmpty(path)) continue;
            string python = Path.Combine(path, Python);
            string mark = Path.Combine(path, "ready.txt");
            if (File.Exists(python) && File.Exists(mark) && File.ReadAllText(mark).Trim() == version)
                return python;
        }
        var json = new JavaScriptSerializer();
        var root = json.Deserialize<Dictionary<string, object>>(File.ReadAllText(recipe));
        var tools = (Dictionary<string, object>)root["packages"];
        var py = (Dictionary<string, object>)tools["python"];
        string hex = (string)py["sha256"], name = (string)py["file"], url = (string)py["url"];
        long size = Convert.ToInt64(py["size"]);
        if (!System.Text.RegularExpressions.Regex.IsMatch(hex, "^[a-f0-9]{64}$") ||
            Path.GetFileName(name) != name || !url.StartsWith("https://") || size < 1)
            throw new InvalidDataException("Invalid Python recipe.");
        string folder = Path.Combine(Home, "runtime", hex.Substring(0, 16));
        string exe = Path.Combine(folder, Python);
        if (File.Exists(exe)) return exe;
        string cache = Path.Combine(Home, "downloads");
        string archive = Path.Combine(cache, name);
        bool fetch = !File.Exists(archive);
        if (fetch) {
            if (check) return null;
            string prompt = String.Format(
                "OpenMIB needs {0} MB for its setup window. Download the pinned Python runtime from GitHub?\n\n" +
                "This stays in your local OpenMIB folder. The launcher will ask separately for build tools. " +
                "All game data comes from your disc.\n\nFor offline setup, put the tools in\n{1}",
                (size + 999999) / 1000000, cache);
            if (MessageBox.Show(prompt, "OpenMIB  /  First run", MessageBoxButtons.YesNo,
                MessageBoxIcon.Information) != DialogResult.Yes) return null;
        }
        Directory.CreateDirectory(cache);
        Directory.CreateDirectory(Path.GetDirectoryName(folder));
        string stage = Path.Combine(Home, "bootstrap-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(stage);
        try {
            if (fetch) {
                ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
                string temp = Path.Combine(stage, "partial");
                Fetch(url, temp, size);
                if (!Valid(temp, size, hex)) throw new IOException("The Python download did not verify.");
                File.Move(temp, archive);
            } else if (!Valid(archive, size, hex)) {
                throw new IOException("Cached Python did not verify. Move this file aside and retry.\n" + archive);
            }
            string tar = Path.Combine(Environment.SystemDirectory, "tar.exe");
            if (Run(tar, "-xf " + Quote(archive) + " -C " + Quote(stage), Home, true) != 0 ||
                !File.Exists(Path.Combine(stage, Python)))
                throw new IOException("Windows tar.exe could not extract the setup runtime.");
            Directory.Move(stage, folder);
        } finally {
            if (Directory.Exists(stage) && Path.GetDirectoryName(Path.GetFullPath(stage)) == Path.GetFullPath(Home)
                && Path.GetFileName(stage).StartsWith("bootstrap-")) Directory.Delete(stage, true);
        }
        return exe;
    }

#if !SOURCE_BUILD
    // The only embedded resource is an allowlist of OpenMIB text files.
    static string ApplicationFiles()
    {
        using (var packed = typeof(Bootstrap).Assembly.GetManifestResourceStream("setup.zip"))
        using (var hash = SHA256.Create()) {
            if (packed == null) throw new InvalidDataException("Incomplete setup program.");
            string id = BitConverter.ToString(hash.ComputeHash(packed)).Replace("-", "").ToLowerInvariant();
            string dir = Path.Combine(Home, "launcher");
            string app = Path.Combine(dir, id.Substring(0, 16));
            if (Directory.Exists(app)) return app;
            Directory.CreateDirectory(dir);
            string stage = Path.Combine(dir, "files-" + Guid.NewGuid().ToString("N"));
            try {
                packed.Position = 0;
                using (var archive = new System.IO.Compression.ZipArchive(packed)) {
                    System.IO.Compression.ZipFileExtensions.ExtractToDirectory(archive, stage);
                }
                Directory.Move(stage, app);
            } finally {
                if (Directory.Exists(stage) && Path.GetDirectoryName(Path.GetFullPath(stage)) == Path.GetFullPath(dir)
                    && Path.GetFileName(stage).StartsWith("files-")) Directory.Delete(stage, true);
            }
            return app;
        }
    }
#endif

    [STAThread]
    static int Main(string[] args)
    {
        try {
#if SOURCE_BUILD
            string app = Path.GetFullPath(args[0]), kit = null;
            int first = 1;
#else
            string basePath = AppDomain.CurrentDomain.BaseDirectory;
            string app = ApplicationFiles(), kit = Path.Combine(basePath, "kit");
            int first = 0;
#endif
            string choice = args.Length > first ? args[first] : "";
            check = choice == "--check";
            string script = Path.Combine(app, "Setup.pyw");
            if (!File.Exists(script)) throw new IOException("OpenMIB setup is incomplete. Reinstall the launcher files.");
            string exe = Runtime(app, kit);
            if (exe == null) return check ? 2 : 0;
            string options = "-I -B -X utf8 " + Quote(script);
            if (!String.IsNullOrEmpty(kit) && exe == Path.Combine(kit, Python))
                options += " --sdk " + Quote(kit);
            if (check) options += " --check";
            else if (choice.Length != 0) options += " --source " + Quote(Path.GetFullPath(choice));
            return Run(exe, options, app, check);
        } catch (Exception ex) {
            if (!check) MessageBox.Show(ex.Message, "OpenMIB  /  Setup unavailable",
                MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
