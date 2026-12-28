using System;
using System.Drawing;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("A Steam Mock")]
[assembly: AssemblyDescription("Test application for ByeByeDima freeze tests")]
[assembly: AssemblyProduct("ByeByeDima Test")]
[assembly: AssemblyCompany("ByeByeDima")]
[assembly: AssemblyVersion("1.0.0.0")]
[assembly: AssemblyFileVersion("1.0.0.0")]

static class Program
{
    [STAThread]
    static void Main()
    {
        Application.EnableVisualStyles();
        var form = new Form
        {
            Text = "A Steam Mock — BBD Test App",
            Width = 480,
            Height = 300,
            StartPosition = FormStartPosition.CenterScreen,
            BackColor = Color.FromArgb(14, 14, 24),
            ForeColor = Color.White
        };
        var label = new Label
        {
            Text = "Fake Steam process for freeze tests",
            Dock = DockStyle.Fill,
            TextAlign = ContentAlignment.MiddleCenter,
            Font = new Font("Segoe UI", 12)
        };
        form.Controls.Add(label);
        Application.Run(form);
    }
}
