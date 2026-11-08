using System.Reflection;
internal static class TestCancellation
{
    public static int Main()
    {
        typeof(Program).GetField("cancelled", BindingFlags.Static | BindingFlags.NonPublic)!.SetValue(null, true);
        return Program.Main(Array.Empty<string>());
    }
}
