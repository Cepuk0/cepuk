# Cepuk on another computer: shows this screen to the phones that know the code of this screen. What they press is done here only
# after somebody has said yes to that on this very screen.
# It calls the Cepuk at home by itself; no port is opened here. Pictures are made only while somebody looks and are kept nowhere.
param([string]$CepukHome, [switch]$First)
$ErrorActionPreference = 'Stop'
$folder = Join-Path $env:LOCALAPPDATA 'Cepuk-Computer'
New-Item -ItemType Directory -Force $folder | Out-Null
Add-Type -AssemblyName System.Security
$homeFile = Join-Path $folder 'home.txt'
if ($CepukHome) { [IO.File]::WriteAllText($homeFile, $CepukHome) } elseif (Test-Path $homeFile) { $CepukHome = [IO.File]::ReadAllText($homeFile) }
if ($CepukHome -notmatch '^https?://[A-Za-z0-9.\-]+(:\d{1,5})?$') { exit 1 }
# The key of this computer: made here, readable for this Windows user only.
$keyFile = Join-Path $folder 'key.bin'
$key = ''
if (Test-Path $keyFile) { try { $key = [Text.Encoding]::ASCII.GetString([Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes($keyFile), $null, 'CurrentUser')) } catch { $key = '' } }
if ($key -notmatch '^[A-Za-z0-9_-]{32,64}$') {
  $raw = New-Object byte[] 32; $dice = [Security.Cryptography.RandomNumberGenerator]::Create(); $dice.GetBytes($raw); $dice.Dispose()
  $key = [Convert]::ToBase64String($raw).TrimEnd('=').Replace('+', '-').Replace('/', '_')
  [IO.File]::WriteAllBytes($keyFile, [Security.Cryptography.ProtectedData]::Protect([Text.Encoding]::ASCII.GetBytes($key), $null, 'CurrentUser'))
}
Add-Type -ReferencedAssemblies System.Drawing, System.Windows.Forms, System.Web.Extensions, UIAutomationClient, UIAutomationTypes, WindowsBase -TypeDefinition @'
using System; using System.Collections.Generic; using System.Diagnostics; using System.Drawing; using System.Drawing.Drawing2D; using System.Drawing.Imaging;
using System.Globalization; using System.IO; using System.Net; using System.Runtime.InteropServices; using System.Text; using System.Threading; using System.Web.Script.Serialization;
using System.Windows.Automation; using System.Windows.Forms;

public class CepukComputer : ApplicationContext {
  [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
  [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr window, out Edges edges);
  [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr window, int how);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr window);
  [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr window);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, out uint process);
  [DllImport("user32.dll")] static extern bool IsIconic(IntPtr window);
  [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr window, IntPtr after, int x, int y, int w, int h, uint how);
  [DllImport("dwmapi.dll")] static extern int DwmGetWindowAttribute(IntPtr window, int what, out Edges edges, int size);
  [DllImport("kernel32.dll")] static extern IntPtr OpenProcess(uint rights, bool inherit, int id);
  [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr one);
  [DllImport("kernel32.dll")] static extern uint SetThreadExecutionState(uint needs);
  [DllImport("advapi32.dll")] static extern bool GetTokenInformation(IntPtr token, int what, out int said, int size, out int needs);
  [DllImport("advapi32.dll")] static extern bool OpenProcessToken(IntPtr process, uint rights, out IntPtr token);
  [DllImport("user32.dll", SetLastError = true)] static extern uint SendInput(uint many, Input[] all, int size);
  [StructLayout(LayoutKind.Sequential)] struct Mouse { public int X, Y; public int Data; public uint Flags, Time; public IntPtr Extra; }
  [StructLayout(LayoutKind.Sequential)] struct Keys_ { public ushort Key, Scan; public uint Flags, Time; public IntPtr Extra; }
  [StructLayout(LayoutKind.Explicit)] struct Either { [FieldOffset(0)] public Mouse Mouse; [FieldOffset(0)] public Keys_ Keys; }
  [StructLayout(LayoutKind.Sequential)] struct Input { public uint Kind; public Either What; }
  [StructLayout(LayoutKind.Sequential)] struct Edges { public int Left, Top, Right, Bottom; }
  const string RunKey = @"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run", RunName = "CepukComputer";

  static readonly string[][] Said = {
    new[]{"title","Cepuk на этом компьютере","Cepuk auf diesem Computer","Cepuk on this computer"},
    new[]{"ask","Чтобы видеть этот экран с телефона, открой там в Cepuk «Устройства и связь» и введи код:","Um diesen Bildschirm auf dem Handy zu sehen, öffne dort in Cepuk „Geräte und Verbindung“ und gib den Code ein:","To see this screen on your phone, open “Devices and connection” in Cepuk there and type in the code:"},
    new[]{"about","Код действует 10 минут, для одного телефона. Кто его введёт, сможет смотреть на этот экран. Нажимать он сможет, только если ты отдельно разрешишь это здесь. Когда кто-то смотрит, вверху стоит полоса с кнопкой «Стоп».","Der Code gilt 10 Minuten und für ein Handy. Wer ihn eingibt, darf diesen Bildschirm sehen. Drücken darf er erst, wenn du es hier extra erlaubst. Solange jemand zuschaut, steht oben ein Streifen mit „Stopp“.","The code works for 10 minutes and for one phone. Whoever types it in may see this screen. To press something they need your separate yes here. While somebody looks, a strip with “Stop” is at the top."},
    new[]{"done","Готово. Этот экран могут видеть: {0}","Fertig. Diesen Bildschirm dürfen sehen: {0}","Done. This screen can be seen by: {0}"},
    new[]{"away","Не могу связаться с Cepuk дома: {0}","Ich erreiche Cepuk zu Hause nicht: {0}","I cannot reach Cepuk at home: {0}"},
    new[]{"looks","{0}: видит этот экран","{0} sieht diesen Bildschirm","{0} sees this screen"},
    new[]{"steers","{0}: видит этот экран и управляет","{0} sieht und steuert diesen Bildschirm","{0} sees and controls this screen"},
    new[]{"works","Cepuk работает здесь, это видит {0}","Cepuk arbeitet hier, {0} sieht zu","Cepuk works here, {0} looks on"},
    new[]{"may","{0} хочет управлять этим компьютером: нажимать мышью и печатать. Разрешить?\r\n\r\nПраво останется, пока ты его не заберёшь: значок Cepuk возле часов.","{0} möchte diesen Computer steuern: mit der Maus klicken und tippen. Erlauben?\r\n\r\nDas gilt, bis du es zurücknimmst: Cepuk-Symbol neben der Uhr.","{0} wants to control this computer: click with the mouse and type. Allow it?\r\n\r\nThis stays until you take it back with the Cepuk icon beside the clock."},
    new[]{"yes","Разрешить","Erlauben","Allow"}, new[]{"no","Нет","Nein","No"},
    new[]{"hold","Запретить управление","Steuern verbieten","Forbid control"},
    new[]{"stop","Стоп","Stopp","Stop"},
    new[]{"start","Запускать вместе с Windows","Mit Windows starten","Start with Windows"},
    new[]{"code","Код для телефона","Code für ein Handy","Code for a phone"},
    new[]{"pause","Не показывать экран","Bildschirm nicht zeigen","Do not show the screen"},
    new[]{"forget","Убрать все телефоны","Alle Handys entfernen","Remove all phones"},
    new[]{"end","Закрыть","Beenden","Quit"},
    new[]{"paused","Экран больше не показывается. Включить снова: значок Cepuk возле часов.","Der Bildschirm wird nicht mehr gezeigt. Wieder einschalten: Cepuk-Symbol neben der Uhr.","The screen is no longer shown. To switch it on again use the Cepuk icon beside the clock."}};
  static string Word(string name) {
    string two = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName; int at = two == "ru" ? 1 : two == "de" ? 2 : 3;
    foreach (var one in Said) if (one[0] == name) return one[at]; return name;
  }

  readonly string home, key, start; readonly JavaScriptSerializer json = new JavaScriptSerializer();
  readonly Form code = new Form(), strip = new Strip(); readonly Label letters = new Label(), about = new Label(), ask = new Label(), who = new Label();
  readonly NotifyIcon sign = new NotifyIcon(); readonly ToolStripMenuItem pause = new ToolStripMenuItem(Word("pause")), begins = new ToolStripMenuItem(Word("start"));
  volatile bool paused, wantCode, forget, ended, hold, steered; volatile string answered; string asked = ""; Form question; readonly AutoResetEvent again_ = new AutoResetEvent(false); readonly string file, mark; volatile int secretAt; volatile bool secret, secretKnown; Rectangle secretBox; readonly object guard = new object();
  bool showCode; string lastShown = ""; IntPtr stripHandle, codeHandle;
  // A program that was started hidden gets its first window hidden too, whatever the window says of itself: Windows is asked.
  bool Seen { get { return IsWindowVisible(stripHandle); } }
  static void Truly(IntPtr window) { if (!IsWindowVisible(window)) ShowWindow(window, 8); }

  class Strip : Form { protected override bool ShowWithoutActivation { get { return true; } } protected override CreateParams CreateParams { get { var p = base.CreateParams; p.ExStyle |= 0x08000000 | 0x80 | 0x8; return p; } } }

  public static void Run(string home, string key, string start, string file, bool first) {
    bool mine; using (var one = new Mutex(true, "Local\\CepukComputer", out mine)) {
      var again = new EventWaitHandle(false, EventResetMode.AutoReset, "Local\\CepukComputerCode");
      if (!mine) { if (first) again.Set(); return; }
      SetProcessDPIAware(); Application.EnableVisualStyles(); ServicePointManager.SecurityProtocol |= (SecurityProtocolType)3072; ServicePointManager.Expect100Continue = false;
      Application.Run(new CepukComputer(home, key, start, file, first, again));
    }
  }

  CepukComputer(string home, string key, string start, string file, bool first, EventWaitHandle again) {
    this.home = home; this.key = key; this.start = start; this.file = file; mark = Mark(File.ReadAllBytes(file)); wantCode = showCode = first;
    if (first || Registry(null)) Registry(true);
    var dark = Color.FromArgb(18, 24, 27); var light = Color.FromArgb(238, 238, 238); var glow = Color.FromArgb(95, 220, 245);
    code.AutoScaleDimensions = new SizeF(96F, 96F); code.AutoScaleMode = AutoScaleMode.Dpi; code.Text = Word("title"); code.ClientSize = new Size(560, 330); code.BackColor = dark; code.ForeColor = light; code.Font = new Font("Segoe UI", 11F); code.FormBorderStyle = FormBorderStyle.FixedDialog;
    code.MaximizeBox = code.MinimizeBox = false; code.StartPosition = FormStartPosition.CenterScreen; code.TopMost = true;  code.Icon = Picture(glow);
    ask.SetBounds(28, 24, 504, 74); letters.SetBounds(28, 104, 504, 64); letters.Font = new Font("Consolas", 32F, FontStyle.Bold); letters.ForeColor = glow; letters.TextAlign = ContentAlignment.MiddleCenter;
    about.SetBounds(28, 184, 504, 130); about.Font = new Font("Segoe UI", 9.5F); about.ForeColor = Color.FromArgb(170, 184, 190);
    code.Controls.AddRange(new Control[] { ask, letters, about });
    code.FormClosing += delegate(object s, FormClosingEventArgs e) { if (!ended) { e.Cancel = true; showCode = false; code.Hide(); } };
    strip.FormBorderStyle = FormBorderStyle.None; strip.ShowInTaskbar = false; strip.TopMost = true; strip.BackColor = Color.FromArgb(17, 48, 58); strip.ForeColor = light; strip.Font = new Font("Segoe UI", 10.5F); strip.StartPosition = FormStartPosition.Manual;
    who.AutoSize = true; who.Location = new Point(16, 11); var halt = new Button { Text = Word("stop"), FlatStyle = FlatStyle.Flat, AutoSize = true, ForeColor = light, BackColor = Color.FromArgb(150, 40, 40), Top = 5 };
    halt.Click += delegate { Pause(true); sign.ShowBalloonTip(6000, "Cepuk", Word("paused"), ToolTipIcon.Info); };
    strip.Controls.Add(who); strip.Controls.Add(halt);
    strip.Layout += delegate { halt.Left = who.Right + 14; strip.ClientSize = new Size(halt.Right + 10, halt.Height + 10); var b = Screen.PrimaryScreen.Bounds; strip.Location = new Point(b.Left + (b.Width - strip.Width) / 2, b.Top); };
    var menu = new ContextMenuStrip(); menu.Items.Add(Word("code"), null, delegate { showCode = wantCode = true; lastShown = ""; }); menu.Items.Add(pause); menu.Items.Add(begins);
    menu.Items.Add(Word("hold"), null, delegate { hold = true; }); menu.Items.Add(Word("forget"), null, delegate { forget = true; }); menu.Items.Add(new ToolStripSeparator()); menu.Items.Add(Word("end"), null, delegate { End(); });
    pause.Click += delegate { Pause(!paused); }; begins.Checked = Registry(null); begins.Click += delegate { begins.Checked = Registry(!begins.Checked); };
    sign.Icon = code.Icon; sign.Text = "Cepuk"; sign.ContextMenuStrip = menu; sign.Visible = true; sign.DoubleClick += delegate { showCode = wantCode = true; lastShown = ""; };
    stripHandle = strip.Handle; codeHandle = code.Handle;  // both belong to this thread before another one calls
    new Thread(Talk) { IsBackground = true }.Start(); new Thread(Watch) { IsBackground = true }.Start(); new Thread(Obeys) { IsBackground = true }.Start();
    new Thread(delegate() { while (again.WaitOne()) Ui(delegate { showCode = wantCode = true; lastShown = ""; }); }) { IsBackground = true }.Start();
  }

  static Icon Picture(Color glow) {
    using (var b = new Bitmap(32, 32)) { using (var g = Graphics.FromImage(b)) { g.SmoothingMode = SmoothingMode.AntiAlias; using (var p = new Pen(glow, 5F)) g.DrawArc(p, 5, 5, 22, 22, 40, 280); using (var d = new SolidBrush(glow)) g.FillEllipse(d, 23, 13, 7, 7); } return Icon.FromHandle(b.GetHicon()); }
  }
  bool Registry(bool? on) {
    try { if (on == true) Microsoft.Win32.Registry.SetValue(RunKey, RunName, start); else if (on == false) using (var k = Microsoft.Win32.Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run", true)) k.DeleteValue(RunName, false);
      return Microsoft.Win32.Registry.GetValue(RunKey, RunName, null) != null; } catch { return false; }
  }
  void Pause(bool on) { paused = on; pause.Checked = on; if (on) strip.Hide(); }
  void End() { ended = true; sign.Visible = false; Application.Exit(); }
  void Ui(Action what) { try { code.BeginInvoke(what); } catch { } }

  Dictionary<string, object> Ask(string path, byte[] body, string kind, int patience) {
    var r = (HttpWebRequest)WebRequest.Create(home + path); r.Method = "POST"; r.ContentType = kind; r.Headers["X-Cepuk-Computer"] = key; r.Timeout = r.ReadWriteTimeout = patience; r.AllowAutoRedirect = false; r.ContentLength = body.Length;
    using (var to = r.GetRequestStream()) to.Write(body, 0, body.Length);
    using (var a = (HttpWebResponse)r.GetResponse()) using (var read = new StreamReader(a.GetResponseStream(), Encoding.UTF8)) return json.Deserialize<Dictionary<string, object>>(read.ReadToEnd());
  }

  string state = "";
  void Talk() {
    int fails = 0;
    while (!ended) {
      bool look = false;
      try {
        if (forget) { Ask("/computer/forget", new byte[0], "application/json", 10000); forget = false; showCode = wantCode = true; lastShown = ""; }
        if (hold) { Ask("/computer/grant", Encoding.UTF8.GetBytes("{\"hold\":true}"), "application/json", 10000); hold = false; }
        string reply = answered; if (reply != null) { answered = null; Ask("/computer/grant", Encoding.UTF8.GetBytes(reply), "application/json", 10000); }
        bool asks = wantCode; var say = new Dictionary<string, object> { { "name", Environment.MachineName }, { "code", asks }, { "state", paused ? "paused" : state } };
        var told = Ask("/computer/hello", Encoding.UTF8.GetBytes(json.Serialize(say)), "application/json", 10000); if (asks) wantCode = false; fails = 0;
        look = (bool)told["look"] && !paused; var seen = new List<string>(); foreach (object one in (System.Collections.IEnumerable)told["viewers"]) seen.Add("" + one);
        string now = "" + told["code"], by = "" + told["who"], names = string.Join(", ", seen.ToArray()); bool visible = look; steered = look && (bool)told["control"]; Renews("" + told["program"]);
        var wish = (Dictionary<string, object>)told["asks"]; if (wish.Count > 0 && !paused) { string id = "" + wish["id"], name = "" + wish["name"]; Ui(delegate { Question(id, name); }); }
        Ui(delegate { Shows(now, names, ""); Watched(visible ? by : null); });
      } catch (Exception e) { fails++; string why = e.Message; if (fails > 1) Ui(delegate { Shows("", "", why); Watched(null); }); }
      if (look) { try { Shoots(); } catch (WebException) { } catch (Exception) { state = Asks ? "asks" : "locked"; Thread.Sleep(1500); } }
      else Thread.Sleep(fails > 5 ? 10000 : 1500);
    }
  }

  void Shows(string now, string names, string why) {
    if (!showCode) return;
    string all = now + "|" + names + "|" + why; if (all != lastShown) {
      lastShown = all; bool ok = why == "" && now != "";
      ask.Text = why != "" ? string.Format(Word("away"), home + "\r\n" + why) : ok ? Word("ask") : string.Format(Word("done"), names);
      letters.Text = ok ? now.Substring(0, 4) + "-" + now.Substring(4) : ""; about.Text = ok ? Word("about") : ""; code.ClientSize = new Size(code.ClientSize.Width, (ok ? about.Bottom : ask.Bottom) + ask.Top);
      if (!ok && why == "") { var end = new System.Windows.Forms.Timer { Interval = 8000 }; end.Tick += delegate { end.Dispose(); if (lastShown == all) code.Close(); }; end.Start(); }  // read, and out of the way
    }
    if (!code.Visible) { code.Show(); Truly(codeHandle); code.Activate(); }
  }
  // The question on this very screen. A press that comes from the phone is never let through to it: see Obeys.
  void Question(string id, string name) {
    if (id == asked) return; asked = id; if (question != null) question.Close();  // a newer question takes the place of the old one
    var f = question = new Form { Text = Word("title"), Icon = code.Icon, FormBorderStyle = FormBorderStyle.FixedDialog, MaximizeBox = false, MinimizeBox = false, StartPosition = FormStartPosition.CenterScreen, TopMost = true, BackColor = code.BackColor, ForeColor = code.ForeColor, Font = new Font("Segoe UI", 11F), ClientSize = new Size(500, 230) };
    var text = new Label { Text = string.Format(Word("may"), name) }; text.SetBounds(26, 22, 448, 138); f.Controls.Add(text);
    var yes = new Button { Text = Word("yes"), FlatStyle = FlatStyle.Flat, BackColor = Color.FromArgb(17, 48, 58) }; yes.SetBounds(26, 172, 210, 40); var no = new Button { Text = Word("no"), FlatStyle = FlatStyle.Flat }; no.SetBounds(264, 172, 210, 40); f.Controls.Add(no); f.Controls.Add(yes);
    bool said = false; yes.Click += delegate { said = true; f.Close(); }; no.Click += delegate { f.Close(); };
    var end = new System.Windows.Forms.Timer { Interval = 55000 }; end.Tick += delegate { f.Close(); }; end.Start();
    f.FormClosed += delegate { end.Dispose(); if (question == f) question = null; if (asked == id) answered = json.Serialize(new Dictionary<string, object> { { "id", id }, { "yes", said } }); };
    f.Show(); Truly(f.Handle); f.Activate(); no.Focus();
  }

  static string Mark(byte[] all) { using (var s = System.Security.Cryptography.SHA256.Create()) return BitConverter.ToString(s.ComputeHash(all)).Replace("-", "").ToLowerInvariant(); }
  int renewedAt;
  /** The home has a newer program: it is fetched, compared and started in place of this one. */
  void Renews(string now) {
    if (now.Length != 64 || now == mark || renewedAt != 0 && Environment.TickCount - renewedAt < 600000) return; renewedAt = Environment.TickCount | 1;
    byte[] fresh; using (var web = new WebClient()) fresh = web.DownloadData(home + "/computer/program.ps1");
    if (Mark(fresh) != now) return;
    File.WriteAllBytes(file + ".new", fresh); File.Copy(file + ".new", file, true); File.Delete(file + ".new");
    Process.Start(new ProcessStartInfo("powershell", "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -STA -Command \"Start-Sleep 4; & '" + file.Replace("'", "''") + "'\"") { WindowStyle = ProcessWindowStyle.Hidden, UseShellExecute = true });
    Ui(delegate { End(); });
  }

  void Obeys() {
    while (!ended) {
      if (!steered || paused) { Lets(); Thread.Sleep(300); continue; }
      try {
        var told = Ask("/computer/deeds", new byte[0], "application/json", 25000); if (!(bool)told["control"]) { steered = false; continue; }
        foreach (object one in (System.Collections.IEnumerable)told["deeds"]) { if (paused || ended || !Seen || question != null) break; var deed = (Dictionary<string, object>)one; if ("" + deed["kind"] == "work") Works(deed); else Does(deed); }
        again_.Set();
      } catch (Exception) { Lets(); Thread.Sleep(1000); }
    }
    Lets();
  }
  bool holds;
  void Lets() { if (holds) { holds = false; Send(Hand(4, 0)); } }  // the button never stays down when the phone is gone
  static readonly Dictionary<string, ushort[]> Named = new Dictionary<string, ushort[]> { { "enter", new ushort[] { 13 } }, { "back", new ushort[] { 8 } }, { "tab", new ushort[] { 9 } }, { "escape", new ushort[] { 27 } }, { "delete", new ushort[] { 46 } },
    { "left", new ushort[] { 37 } }, { "up", new ushort[] { 38 } }, { "right", new ushort[] { 39 } }, { "down", new ushort[] { 40 } }, { "home", new ushort[] { 36 } }, { "end", new ushort[] { 35 } }, { "page_up", new ushort[] { 33 } }, { "page_down", new ushort[] { 34 } }, { "win", new ushort[] { 91 } },
    { "copy", new ushort[] { 17, 67 } }, { "paste", new ushort[] { 17, 86 } }, { "cut", new ushort[] { 17, 88 } }, { "undo", new ushort[] { 17, 90 } }, { "all", new ushort[] { 17, 65 } }, { "switch", new ushort[] { 18, 9 } }, { "close", new ushort[] { 18, 115 } } };
  static Input Key(ushort key, ushort letter, bool up) { uint far = key >= 33 && key <= 46 || key == 91 ? 1u : 0u; return new Input { Kind = 1, What = new Either { Keys = new Keys_ { Key = key, Scan = letter, Flags = (letter != 0 ? 4u : far) | (up ? 2u : 0u) } } }; }
  static Input Hand(uint flags, int data) { return new Input { Kind = 0, What = new Either { Mouse = new Mouse { Flags = flags, Data = data } } }; }
  static void Send(params Input[] all) { SendInput((uint)all.Length, all, Marshal.SizeOf(typeof(Input))); }
  void Does(Dictionary<string, object> one) {
    string kind = "" + one["kind"];
    if (kind == "text") { foreach (char c in "" + one["text"]) { if (c == '\n') Send(Key(13, 0, false), Key(13, 0, true)); else Send(Key(0, c, false), Key(0, c, true)); Thread.Sleep(4); } return; }
    if (kind == "key") { ushort[] keys; if (!Named.TryGetValue("" + one["key"], out keys)) return; foreach (ushort k in keys) Send(Key(k, 0, false)); for (int n = keys.Length - 1; n >= 0; n--) Send(Key(keys[n], 0, true)); return; }
    var b = Screen.PrimaryScreen.Bounds; Cursor.Position = new Point(b.X + (int)(Convert.ToDouble(one["x"], CultureInfo.InvariantCulture) * (b.Width - 1)), b.Y + (int)(Convert.ToDouble(one["y"], CultureInfo.InvariantCulture) * (b.Height - 1))); Thread.Sleep(15);
    if (kind == "click") Send(Hand(2, 0), Hand(4, 0)); else if (kind == "double") { Send(Hand(2, 0), Hand(4, 0)); Thread.Sleep(60); Send(Hand(2, 0), Hand(4, 0)); } else if (kind == "right") Send(Hand(8, 0), Hand(16, 0));
    else if (kind == "down") { holds = true; Send(Hand(2, 0)); } else if (kind == "up") { holds = false; Send(Hand(4, 0)); } else if (kind == "move") Send(Hand(1, 0)); else if (kind == "wheel") Send(Hand(0x800, 120 * Convert.ToInt32(one["turn"])));
  }

  // ---------------------------------------------------------------- Cepuk itself works here: the window in front as text, and one step at a time

  volatile int worked; volatile bool worksShown; List<AutomationElement> there = new List<AutomationElement>(); Dictionary<string, string> apps; const int MostParts = 200;
  static readonly string[] Browsers = { "chrome", "msedge", "firefox", "brave", "opera", "vivaldi" }, Consoles = { "windowsterminal", "powershell", "pwsh", "cmd", "conhost", "openconsole", "powershell_ise" };

  void Works(Dictionary<string, object> one) {
    worked = Environment.TickCount; if (worked == 0) worked = 1;
    var told = new Dictionary<string, object> { { "done", false }, { "why", "slow" } };
    var hand = new Thread(delegate() {
      Dictionary<string, object> mine;
      try { string what = "" + one["do"]; if (what == "read") { mine = Reads(); mine["done"] = true; } else { string why = Steps(what, Convert.ToInt32(one["part"]), "" + one["text"]); mine = new Dictionary<string, object> { { "done", why == "" }, { "why", why } }; } }
      catch (ElementNotAvailableException) { mine = new Dictionary<string, object> { { "done", false }, { "why", "it is not on the screen any more" } }; }
      catch (Exception e) { mine = new Dictionary<string, object> { { "done", false }, { "why", e.GetType().Name } }; }
      Interlocked.Exchange(ref told, mine);
    }) { IsBackground = true };
    hand.SetApartmentState(ApartmentState.MTA); hand.Start(); hand.Join(15000);  // a program that hangs answers nobody
    var said = new Dictionary<string, object>(told); said["ask"] = one["ask"];
    Ask("/computer/told", Encoding.UTF8.GetBytes(json.Serialize(said)), "application/json", 15000);
  }

  static string Runs(int process) { try { using (var p = Process.GetProcessById(process)) return p.ProcessName.ToLowerInvariant(); } catch { return ""; } }
  static string Called(int process, string title) {
    try { using (var p = Process.GetProcessById(process)) { string about = p.MainModule.FileVersionInfo.FileDescription; if (!string.IsNullOrEmpty(about) && p.ProcessName != "ApplicationFrameHost") return about.Trim().Replace(".exe", ""); } } catch { }
    return title == "" ? Runs(process) : title;
  }
  static object Of(AutomationElement one, AutomationProperty what) { object said = one.GetCachedPropertyValue(what, true); return said == AutomationElement.NotSupported ? null : said; }
  static bool Is(AutomationElement one, AutomationProperty what) { object said = Of(one, what); return said is bool && (bool)said; }
  static string Tidy(object said, int most) { string all = ("" + said).Trim(); return all.Length > most ? all.Substring(0, most) : all; }

  static CacheRequest Wanted() {
    var all = new CacheRequest { TreeScope = TreeScope.Subtree, TreeFilter = Automation.ControlViewCondition };
    foreach (var one in new AutomationProperty[] { AutomationElement.NameProperty, AutomationElement.ControlTypeProperty, AutomationElement.IsEnabledProperty, AutomationElement.IsOffscreenProperty, AutomationElement.IsPasswordProperty, AutomationElement.BoundingRectangleProperty,
      AutomationElement.HelpTextProperty, AutomationElement.IsInvokePatternAvailableProperty, AutomationElement.IsTextPatternAvailableProperty, AutomationElement.IsValuePatternAvailableProperty, ValuePattern.ValueProperty, ValuePattern.IsReadOnlyProperty, TogglePattern.ToggleStateProperty, SelectionItemPattern.IsSelectedProperty,
      RangeValuePattern.ValueProperty, RangeValuePattern.MinimumProperty, RangeValuePattern.MaximumProperty, ScrollPattern.VerticallyScrollableProperty, ScrollPattern.VerticalScrollPercentProperty }) all.Add(one);
    return all;
  }

  static bool Pops(AutomationElement one) {
    string kind = one.Current.ClassName; return one.Current.ControlType == ControlType.Menu || kind == "#32768" || kind == "ComboLBox" || kind == "Xaml_WindowedPopupClass" || kind.Contains("PopupWindowSiteBridge");
  }

  [ThreadStatic] static Point middle; Point turns; [ThreadStatic] static double largest, down;  // the biggest part of the window that can be scrolled, and how far it is

  Dictionary<string, object> Reads() {
    largest = 0; middle = Point.Empty;
    var found = new List<AutomationElement>(); var parts = new List<object>(); var titles = new List<object>(); var front = GetForegroundWindow(); string app = "", program = ""; var wanted = Wanted();
    int mine = Process.GetCurrentProcess().Id, its = 0; AutomationElement window = null;
    if (front != IntPtr.Zero) try { window = AutomationElement.FromHandle(front); its = window.Current.ProcessId; } catch (ElementNotAvailableException) { window = null; }
    if (its == mine) window = null;
    foreach (AutomationElement one in AutomationElement.RootElement.FindAll(TreeScope.Children, Condition.TrueCondition)) try {
      var now = one.Current; if (now.ProcessId == mine) continue;
      if (window != null && now.ProcessId == its && now.NativeWindowHandle != front.ToInt32() && Pops(one)) Walk(one.GetUpdatedCache(wanted), "", found, parts, false);
      else if (now.ControlType == ControlType.Window && now.Name != "") { var handle = new IntPtr(now.NativeWindowHandle); titles.Add(new Dictionary<string, object> { { "title", Tidy(now.Name, 90) }, { "where", handle == front ? "in front, " + Stands(handle) : Stands(handle) } }); }
    } catch (ElementNotAvailableException) { }
    if (window != null) {
      string title = window.Current.Name, kind = window.Current.ClassName; program = Runs(its);
      app = kind == "Progman" || kind == "WorkerW" ? "Desktop" : Called(its, title);
      if (app != "Desktop" && title != "" && title != app) { found.Add(window); parts.Add(new Dictionary<string, object> { { "kind", "title" }, { "text", Tidy(title, 160) } }); }
      Walk(window.GetUpdatedCache(wanted), title, found, parts, Array.IndexOf(Browsers, program) >= 0);
    }
    there = found; turns = middle; string more = largest == 0 ? "" : (down > 1 ? "above " : "") + (down < 99 ? "below" : "");
    return new Dictionary<string, object> { { "app", app }, { "parts", parts }, { "windows", titles }, { "more", more.Trim() }, { "above", window != null && Above(front) }, { "apps", new List<string>(Apps().Keys) }, { "runs", Array.IndexOf(Consoles, program) >= 0 } };
  }

  static string Inside(AutomationElement one, int deep) {
    var all = new StringBuilder(); foreach (AutomationElement child in one.CachedChildren) { if (deep > 4 || all.Length > 140) break; if (Is(child, AutomationElement.IsPasswordProperty)) continue; string said = Tidy(Of(child, AutomationElement.NameProperty), 140); if (said == "") said = Inside(child, deep + 1); if (said != "") all.Append(all.Length > 0 ? " / " : "").Append(said); }
    return all.ToString();
  }

  static void Walk(AutomationElement one, string above, List<AutomationElement> found, List<object> parts, bool browser) {
    if (parts.Count >= MostParts) return;
    var type = (ControlType)Of(one, AutomationElement.ControlTypeProperty) ?? ControlType.Custom; string name = Tidy(Of(one, AutomationElement.NameProperty), 160); object box = Of(one, AutomationElement.BoundingRectangleProperty);
    bool seen = !Is(one, AutomationElement.IsOffscreenProperty) && box is System.Windows.Rect && !((System.Windows.Rect)box).IsEmpty && ((System.Windows.Rect)box).Width > 1, secret = Is(one, AutomationElement.IsPasswordProperty);
    if (seen && Is(one, ScrollPattern.VerticallyScrollableProperty)) { var r = (System.Windows.Rect)box; if (r.Width * r.Height > largest) { largest = r.Width * r.Height; middle = new Point((int)(r.X + r.Width / 2), (int)(r.Y + r.Height / 2)); down = Convert.ToDouble(Of(one, ScrollPattern.VerticalScrollPercentProperty)); } }
    if (type == ControlType.ScrollBar || type == ControlType.Thumb) return;
    bool writable = Is(one, AutomationElement.IsValuePatternAvailableProperty) && !Is(one, ValuePattern.IsReadOnlyProperty);
    string kind = type == ControlType.Edit ? "field" : type == ControlType.Document && !browser && Is(one, AutomationElement.IsTextPatternAvailableProperty) ? "page" : type == ControlType.ComboBox ? (writable ? "field" : "choice") : type == ControlType.Button || type == ControlType.SplitButton ? "button" : type == ControlType.CheckBox ? "checkbox"
      : type == ControlType.RadioButton ? "option" : type == ControlType.Slider ? "slider" : type == ControlType.TabItem ? "tab" : type == ControlType.MenuItem || type == ControlType.ListItem || type == ControlType.TreeItem || type == ControlType.DataItem || type == ControlType.Hyperlink ? "entry"
      : type == ControlType.Text ? "text" : type == ControlType.Image ? "image" : "";
    if (kind == "button" && Of(one, TogglePattern.ToggleStateProperty) != null) kind = "switch";
    bool press = kind == "button" || kind == "checkbox" || kind == "option" || kind == "tab" || kind == "entry" || kind == "choice" || kind == "switch" || (kind == "text" || kind == "image") && Is(one, AutomationElement.IsInvokePatternAvailableProperty);
    if (seen && kind != "") {
      if (press && name == "") name = Inside(one, 0); if (press && name == "") name = Tidy(Of(one, AutomationElement.HelpTextProperty), 160);
      string text = name, label = "";
      if (kind == "field" || kind == "page" || kind == "choice") { label = name; text = secret ? "" : Tidy(Of(one, ValuePattern.ValueProperty), kind == "page" ? 2000 : 160); if (text == "" && kind == "page") try { text = Tidy(((TextPattern)one.GetCurrentPattern(TextPattern.Pattern)).DocumentRange.GetText(2000), 2000); } catch (InvalidOperationException) { } }
      if (kind == "slider") label = name;
      if (secret || press || kind == "field" || kind == "page" || kind == "slider" || text != "" && !above.Contains(text)) {
        object turned = Of(one, TogglePattern.ToggleStateProperty), chosen = Of(one, SelectionItemPattern.IsSelectedProperty);
        var told = new Dictionary<string, object> { { "kind", kind }, { "text", text }, { "label", label }, { "press", press }, { "on", turned is ToggleState && (ToggleState)turned == ToggleState.On || chosen is bool && (bool)chosen }, { "secret", secret }, { "off", !Is(one, AutomationElement.IsEnabledProperty) } };
        if (kind == "slider" && Of(one, RangeValuePattern.ValueProperty) != null) { told["value"] = Of(one, RangeValuePattern.ValueProperty); told["least"] = Of(one, RangeValuePattern.MinimumProperty); told["most"] = Of(one, RangeValuePattern.MaximumProperty); }
        found.Add(one); parts.Add(told);
      }
      if (kind == "page" || secret) return;  // its lines are told already
    }
    if (kind == "" && type != ControlType.Window && name == "") name = above;
    foreach (AutomationElement child in one.CachedChildren) Walk(child, name, found, parts, browser);
  }

  // What stands in the start menu, by the name the person knows.
  Dictionary<string, string> Apps() {
    if (apps != null) return apps; var all = new Dictionary<string, string>(StringComparer.CurrentCultureIgnoreCase);
    var asks = new Thread(delegate() { try {
      const System.Reflection.BindingFlags get = System.Reflection.BindingFlags.GetProperty, call = System.Reflection.BindingFlags.InvokeMethod; var kind = Type.GetTypeFromProgID("Shell.Application"); object shell = Activator.CreateInstance(kind);
      object folder = kind.InvokeMember("NameSpace", call, null, shell, new object[] { "shell:AppsFolder" }), items = folder.GetType().InvokeMember("Items", call, null, folder, null);
      foreach (object one in (System.Collections.IEnumerable)items) { string name = "" + one.GetType().InvokeMember("Name", get, null, one, null), path = "" + one.GetType().InvokeMember("Path", get, null, one, null); lock (all) if (name != "" && path != "" && !all.ContainsKey(name)) all[name] = path; }
    } catch (Exception) { } }) { IsBackground = true };
    asks.SetApartmentState(ApartmentState.STA); asks.Start(); bool whole = asks.Join(8000); lock (all) { var now = new Dictionary<string, string>(all, StringComparer.CurrentCultureIgnoreCase); if (whole && now.Count > 0) apps = now; return now; }
  }

  static void Together(params ushort[] keys) { foreach (ushort k in keys) Send(Key(k, 0, false)); for (int n = keys.Length - 1; n >= 0; n--) Send(Key(keys[n], 0, true)); }

  string Touch(AutomationElement one, string how) {
    if (!one.Current.IsEnabled) return "it cannot be pressed now"; var r = one.Current.BoundingRectangle; if (r.IsEmpty || one.Current.IsOffscreen) return "it is not on the screen any more";
    System.Windows.Point at; if (!one.TryGetClickablePoint(out at)) at = new System.Windows.Point(r.X + r.Width / 2, r.Y + r.Height / 2); var spot = new Point((int)at.X, (int)at.Y);
    Rectangle own = Rectangle.Empty; Ui(delegate { }); if (strip.Visible) own = new Rectangle(strip.Location, strip.Size);
    if (own.Contains(spot)) {  // the sign at the top edge lies over it: its red button is for people only
      if (r.Bottom - 3 > own.Bottom) spot.Y = own.Bottom + 1; else if (r.Left + 3 < own.Left) spot.X = own.Left - 2; else if (r.Right - 3 > own.Right) spot.X = own.Right + 2; else return "the sign of Cepuk lies over it";
    }
    Cursor.Position = spot; Thread.Sleep(40); if (!Free) return "stopped at the computer";
    if (how == "right") Send(Hand(8, 0), Hand(16, 0)); else { Send(Hand(2, 0), Hand(4, 0)); if (how == "double") { Thread.Sleep(70); Send(Hand(2, 0), Hand(4, 0)); } }
    return "";
  }

  // A window started as administrator takes no press and no letter from a program without those rights.
  static bool Raised(int id) {
    IntPtr process = OpenProcess(0x1000, false, id), token; if (process == IntPtr.Zero) return true;
    try { if (!OpenProcessToken(process, 8, out token)) return true; int said, needs; bool known = GetTokenInformation(token, 20, out said, 4, out needs); CloseHandle(token); return !known || said != 0; } finally { CloseHandle(process); }
  }
  static bool Above(IntPtr window) { uint id; GetWindowThreadProcessId(window, out id); return id != 0 && Raised((int)id) && !Raised(Process.GetCurrentProcess().Id); }

  static string Stands(IntPtr window) {
    Edges e; if (IsIconic(window)) return "down in the bar"; if (DwmGetWindowAttribute(window, 9, out e, Marshal.SizeOf(typeof(Edges))) != 0 && !GetWindowRect(window, out e)) return "";
    var all = Screen.FromHandle(window).WorkingArea; bool high = e.Bottom - e.Top > all.Height * 0.9, left = Math.Abs(e.Left - all.Left) < 20, right = Math.Abs(e.Right - all.Right) < 20;
    return high && left && right ? "over the whole screen" : high && left && Math.Abs(e.Right - all.Left - all.Width / 2) < 30 ? "on the left half" : high && right && Math.Abs(e.Left - all.Left - all.Width / 2) < 30 ? "on the right half" : "somewhere in the middle";
  }

  static string Places(IntPtr window, string where) {
    if (where == "small") { ShowWindow(window, 6); return ""; } if (where == "whole") { ShowWindow(window, 3); return ""; }
    if (where != "left" && where != "right") return "there is no such place"; ShowWindow(window, 9); Thread.Sleep(150);
    var all = Screen.FromHandle(window).WorkingArea; int half = all.Width / 2; Edges outer, seen; if (!GetWindowRect(window, out outer)) return "it cannot be moved";
    if (DwmGetWindowAttribute(window, 9, out seen, Marshal.SizeOf(typeof(Edges))) != 0) seen = outer;  // the window has an edge nobody sees
    int x = all.X + (where == "right" ? half : 0) - (seen.Left - outer.Left), y = all.Y - (seen.Top - outer.Top);
    return SetWindowPos(window, IntPtr.Zero, x, y, half + (seen.Left - outer.Left) + (outer.Right - seen.Right), all.Height + (seen.Top - outer.Top) + (outer.Bottom - seen.Bottom), 0x14) ? "" : "it cannot be moved";
  }

  static bool Secret() { try { var f = AutomationElement.FocusedElement; return f != null && f.Current.IsPassword; } catch { return true; } }

  bool Free { get { return !paused && !ended && Seen && question == null; } }  // asked again before every press: the person may have said stop meanwhile
  string Steps(string what, int part, string text) {
    if (!Free) return "stopped at the computer";
    if (what != "open_app" && what != "new_window" && what != "open_site" && what != "as_admin" && Above(GetForegroundWindow())) return "this window belongs to the administrator: only the person at the computer can press, type or move something in it";
    if (what == "place") return Places(GetForegroundWindow(), text);
    var one = part >= 0 && part < there.Count ? there[part] : null;
    if (what == "tap" || what == "double" || what == "right") return one == null ? "there is no such part" : Touch(one, what);
    if (what == "slide") { if (one == null) return "there is no such part"; ((RangeValuePattern)one.GetCurrentPattern(RangeValuePattern.Pattern)).SetValue(double.Parse(text, CultureInfo.InvariantCulture)); return ""; }
    if (what == "type") {
      bool page = one != null && one.Current.ControlType == ControlType.Document;
      if (one != null) { if (one.Current.IsPassword) return "only the person types a password"; if (page) one.SetFocus(); else { string no = Touch(one, "tap"); if (no != "") return no; } Thread.Sleep(150); }
      if (Secret()) return "only the person types a password";
      if (page) Together(17, 35); else if (one != null) { Together(17, 65); if (text == "") Together(46); }
      foreach (char c in text) { if (!Free) return "stopped at the computer"; if (c == '\n') { if (page) Together(13); else Together(16, 13); } else if (c >= ' ') Send(Key(0, c, false), Key(0, c, true)); Thread.Sleep(5); }  // a bare Enter would send a message
      return "";
    }
    if (what == "scroll_down" || what == "scroll_up") {
      Edges e; if (!GetWindowRect(GetForegroundWindow(), out e)) return "nothing to scroll"; var at = new Point((e.Left + e.Right) / 2, (e.Top + e.Bottom) / 2);
      if (!turns.IsEmpty) at = turns;
      Cursor.Position = at; Thread.Sleep(30); for (int n = 0; n < 5; n++) { Send(Hand(0x800, what == "scroll_down" ? -120 : 120)); Thread.Sleep(30); } return "";
    }
    if (what == "back") { Together(18, 37); return ""; }
    if (what == "home") { Together(91, 77); return ""; }
    if (what == "key") { ushort[] keys; if (!Named.TryGetValue(text, out keys)) return "there is no such key"; Together(keys); return ""; }
    if (what == "open_site") { Uri to; if (!Uri.TryCreate(text.Contains("://") ? text : "https://" + text, UriKind.Absolute, out to) || to.Scheme != "http" && to.Scheme != "https") return "this is no address"; var was = GetForegroundWindow(); Process.Start(new ProcessStartInfo(to.AbsoluteUri) { UseShellExecute = true }); return Comes(was, 4000); }
    if (what == "as_admin") {
      string path = Named_(text.Trim()); if (path == null) return "there is no such app"; var was = GetForegroundWindow();
      var opens = new Thread(delegate() { try {
        const System.Reflection.BindingFlags call = System.Reflection.BindingFlags.InvokeMethod; var kind = Type.GetTypeFromProgID("Shell.Application"); object shell = Activator.CreateInstance(kind);
        object folder = kind.InvokeMember("NameSpace", call, null, shell, new object[] { "shell:AppsFolder" }), item = folder.GetType().InvokeMember("ParseName", call, null, folder, new object[] { path });
        item.GetType().InvokeMember("InvokeVerb", call, null, item, new object[] { "runas" });
      } catch (Exception) { } }) { IsBackground = true };
      Together(0xE8); opens.SetApartmentState(ApartmentState.STA); opens.Start(); var clock = Stopwatch.StartNew(); bool asked = false;
      while (clock.ElapsedMilliseconds < 11000) { Thread.Sleep(250); bool asks = Asks; if (asked && !asks) { Thread.Sleep(1500); return Above(GetForegroundWindow()) ? "" : "at the computer nobody allowed it, so it was not started"; } asked |= asks; var now = GetForegroundWindow(); if (!asks && now != was && now != IntPtr.Zero && Above(now)) return ""; }
      return asked ? "Windows asks at the computer whether this may start, and nobody there has pressed yes so far" : "this program has no start with the rights of an administrator";
    }
    if (what == "open_app" || what == "new_window") {
      string want = text.Trim(); var was = GetForegroundWindow();
      IntPtr found = IntPtr.Zero;
      if (what == "open_app") foreach (AutomationElement w in AutomationElement.RootElement.FindAll(TreeScope.Children, new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Window))) try {
        if (string.Equals(Tidy(w.Current.Name, 90), want, StringComparison.CurrentCultureIgnoreCase)) { found = new IntPtr(w.Current.NativeWindowHandle); if (found != was) break; }  // of two with one name the other one is meant
      } catch (ElementNotAvailableException) { }
      if (found != IntPtr.Zero) { if (IsIconic(found)) ShowWindow(found, 9); Together(0xE8); SetForegroundWindow(found); Thread.Sleep(200); return GetForegroundWindow() == found ? "" : "it did not come to the front"; }
      string path = Named_(want);
      if (path == null) return "there is no such app";
      Together(0xE8); Process.Start(new ProcessStartInfo("explorer.exe", "\"shell:AppsFolder\\" + path + "\"") { UseShellExecute = true }); return Comes(was, 8000);
    }
    return "unknown";
  }
  string Named_(string want) { var all = Apps(); string path = null; if (want == "") return null; if (!all.TryGetValue(want, out path)) foreach (var a in all) if (a.Key.IndexOf(want, StringComparison.CurrentCultureIgnoreCase) >= 0) { path = a.Value; break; } return path; }
  // Windows shows its question about an administrator on a screen of its own, which no program can read or press.
  static bool Asks { get { var all = Process.GetProcessesByName("consent"); foreach (var one in all) one.Dispose(); return all.Length > 0; } }
  static string Comes(IntPtr was, int most) { var clock = Stopwatch.StartNew(); while (clock.ElapsedMilliseconds < most) { Thread.Sleep(150); var now = GetForegroundWindow(); if (now != IntPtr.Zero && now != was) { Thread.Sleep(700); return ""; } } return "no new window came to the front"; }

  void Watched(string by) {
    if (by == null || paused) { if (strip.Visible) strip.Hide(); return; }
    who.Text = string.Format(Word(worksShown ? "works" : steered ? "steers" : "looks"), by); strip.PerformLayout(); if (!strip.Visible) strip.Show(); Truly(stripHandle);
  }

  // The field with the cursor is asked for on a thread of its own: a program that hangs answers nobody.
  void Watch() {
    while (!ended) {
      if (Seen) try {
        var f = AutomationElement.FocusedElement; bool is_ = f != null && f.Current.IsPassword; var r = is_ ? f.Current.BoundingRectangle : System.Windows.Rect.Empty;
        lock (guard) { secret = is_; secretBox = is_ && !r.IsEmpty ? new Rectangle((int)r.X - 4, (int)r.Y - 4, (int)r.Width + 8, (int)r.Height + 8) : Rectangle.Empty; secretKnown = true; secretAt = Environment.TickCount; }
      } catch { lock (guard) secretKnown = false; }
      Thread.Sleep(250);
    }
  }
  /** What must not be seen: the password with the cursor in it, or the whole window in front while nobody can say whether it has one. */
  Rectangle Hidden() {
    lock (guard) { if (secretKnown && Environment.TickCount - secretAt < 3000) { if (!secret) return Rectangle.Empty; if (!secretBox.IsEmpty) return secretBox; } }
    Edges e; return GetWindowRect(GetForegroundWindow(), out e) ? Rectangle.FromLTRB(e.Left, e.Top, e.Right, e.Bottom) : Screen.PrimaryScreen.Bounds;
  }

  void Shoots() {
    var codec = Array.Find(ImageCodecInfo.GetImageEncoders(), delegate(ImageCodecInfo c) { return c.MimeType == "image/jpeg"; }); var how = new EncoderParameters(1); how.Param[0] = new EncoderParameter(System.Drawing.Imaging.Encoder.Quality, 60L);
    // A screen that has gone dark is drawn no more, and the phone would see an old picture: the mouse moves by a hair and wakes it.
    foreach (int step in new[] { 1, -1 }) Send(new Input { Kind = 0, What = new Either { Mouse = new Mouse { X = step, Flags = 1 } } });
    for (int waited = 0; waited < 12 && !Seen && !paused; waited++) Thread.Sleep(100);  // first the person sees that somebody looks, then a picture is made
    while (!ended && !paused && Seen) {
      SetThreadExecutionState(3);  // it stays awake while somebody looks
      var clock = Stopwatch.StartNew(); var b = Screen.PrimaryScreen.Bounds; byte[] data;
      using (var whole = new Bitmap(b.Width, b.Height, PixelFormat.Format24bppRgb)) {
        var before = Hidden(); using (var g = Graphics.FromImage(whole)) { g.CopyFromScreen(b.Location, Point.Empty, b.Size); foreach (var box in new[] { before, Hidden() }) if (!box.IsEmpty) { var at = box; at.Offset(-b.X, -b.Y); g.FillRectangle(Brushes.Black, at); } }
        int w = Math.Min(1440, b.Width), h = b.Height * w / b.Width; using (var small = new Bitmap(w, h, PixelFormat.Format24bppRgb)) { using (var g = Graphics.FromImage(small)) { g.InterpolationMode = InterpolationMode.HighQualityBilinear; g.DrawImage(whole, 0, 0, w, h); } using (var m = new MemoryStream()) { small.Save(m, codec, how); data = m.ToArray(); } }
      }
      state = ""; if (paused) return;
      var told = Ask("/computer/picture", data, "image/jpeg", 15000); if (!(bool)told["look"]) return;
      if (told.ContainsKey("control")) { bool may = (bool)told["control"], busy = may && worked != 0 && Environment.TickCount - worked < 30000; if (may != steered || busy != worksShown) { steered = may; worksShown = busy; string by = "" + told["who"]; Ui(delegate { Watched(by); }); } }
      if (told.ContainsKey("asks") && ((Dictionary<string, object>)told["asks"]).Count > 0 || answered != null || hold || forget || wantCode) return;  // Talk has something to say
      again_.WaitOne((int)Math.Max(60, 800 - clock.ElapsedMilliseconds));
    }
  }
}
'@
# Without --headless the Windows Terminal would leave an empty black window on the screen.
$start = 'conhost.exe --headless powershell -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -STA -File "' + (Join-Path $folder 'program.ps1') + '"'
[CepukComputer]::Run($CepukHome, $key, $start, (Join-Path $folder 'program.ps1'), [bool]$First)
