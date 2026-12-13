// CubeMix.exe: abre CubeMix con el Python que va en la carpeta "python" (sin consola).
// Se compila con el csc de .NET Framework 4, que viene con Windows (ver empaquetar/hacer_zip.py).
using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: System.Reflection.AssemblyTitle("CubeMix")]
[assembly: System.Reflection.AssemblyProduct("CubeMix")]
[assembly: System.Reflection.AssemblyDescription("Mashups con IA en tu PC")]

static class Lanzador
{
    static bool Espanol { get { return CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "es"; } }

    static void Aviso(string es, string en, MessageBoxIcon icono)
    {
        MessageBox.Show(Espanol ? es : en, "CubeMix", MessageBoxButtons.OK, icono);
    }

    // WebView2 es lo que dibuja la ventana. Windows 11 lo trae; en Windows 10 casi siempre está.
    static bool HayWebView2()
    {
        const string id = @"\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}";
        string[] claves = { @"SOFTWARE\WOW6432Node" + id, @"SOFTWARE" + id };
        foreach (RegistryKey raiz in new[] { Registry.LocalMachine, Registry.CurrentUser })
            foreach (string c in claves)
                using (RegistryKey k = raiz.OpenSubKey(c))
                {
                    object pv = k == null ? null : k.GetValue("pv");
                    if (pv != null && pv.ToString() != "" && pv.ToString() != "0.0.0.0") return true;
                }
        return false;
    }

    [STAThread]
    static int Main(string[] args)
    {
        string raiz = AppDomain.CurrentDomain.BaseDirectory;
        string pythonw = Path.Combine(raiz, "python", "pythonw.exe");
        if (!File.Exists(pythonw) || !Directory.Exists(Path.Combine(raiz, "cubemix")))
        {
            Aviso("Falta la carpeta \"python\" o \"cubemix\".\n\nDescomprime el zip entero y abre CubeMix.exe desde ahí.",
                  "The \"python\" or \"cubemix\" folder is missing.\n\nExtract the whole zip and open CubeMix.exe from there.",
                  MessageBoxIcon.Error);
            return 1;
        }
        if (!HayWebView2())
        {
            Aviso("CubeMix necesita Microsoft Edge WebView2 (gratis, de Microsoft).\n\nSe abrirá la página para descargarlo. Instálalo y vuelve a abrir CubeMix.",
                  "CubeMix needs Microsoft Edge WebView2 (free, by Microsoft).\n\nThe download page will open. Install it and open CubeMix again.",
                  MessageBoxIcon.Information);
            Process.Start("https://developer.microsoft.com/microsoft-edge/webview2/");
            return 1;
        }
        var info = new ProcessStartInfo(pythonw, "-m cubemix " + string.Join(" ", args))
        {
            WorkingDirectory = raiz,
            UseShellExecute = false,
        };
        try
        {
            Process.Start(info);
            return 0;
        }
        catch (Exception e)
        {
            Aviso("No se ha podido abrir CubeMix:\n\n" + e.Message, "Could not open CubeMix:\n\n" + e.Message, MessageBoxIcon.Error);
            return 1;
        }
    }
}
