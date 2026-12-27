// No-break spaces where a line must not break, per language (same rules as tools/loc_typography.py).
// Best applied once to the localisation files; use this at runtime for text you build in code
// (e.g. "Způsobí " + dmg + " zranění"):   label.text = LocTypography.Fix(text, "cs");
//
//   cs, sk, pl, ru, uk, be : one-letter words stay with the next word; a dash never starts a line
//   fr                     : narrow no-break space before ; : ! ? » and after «
//   all Latin / Cyrillic   : a number or {placeholder} stays with the next word ("3 akce"), "1 000" stays together
//   vi                     : only the number rule ("3 hành động"); Vietnamese breaks at any space
//   ko                     : only the number rule ("피해를 1 줍니다"); Korean wraps at spaces
//   ja, zh                 : unchanged (TextMeshPro's line-breaking files handle Japanese/Chinese)
//   every language but ja/zh is normalised to NFC first (one character per accented letter):
//   the legacy UI Text does no shaping, so base letter + combining marks would show misplaced marks.
//
// Works with TextMeshPro and with the legacy UI Text (both keep U+00A0 unbroken).
// Player input: call LocTypography.Nfc(input.text) in the InputField's onEndEdit (not while typing,
// which would disturb the IME composition).

using System.Collections.Generic;
using System.Text;
using System.Text.RegularExpressions;

public static class LocTypography
{
    const string NBSP = " ", NNBSP = " ";

    static readonly Dictionary<string, string> OneLetter = new Dictionary<string, string>
    {
        { "cs", "aikosuvz" }, { "sk", "aikosuvz" }, { "pl", "aiouwz" },
        { "ru", "авикосуя" }, { "uk", "авзійоуя" }, { "be", "авзійуя" },
    };
    static readonly HashSet<string> DashLangs = new HashSet<string> { "cs", "sk", "pl", "ru", "uk", "be", "fr" };
    static readonly Regex Protect = new Regex(@"<[^<>]{1,200}>|\{[^{}]{0,80}\}|%(?:\d+\$)?[-+ 0#]*\d*(?:\.\d+)?[sdifxXeEgGc@]|\\[nrt]");
    const string Left = "(?:^|(?<=[\\s „«(\"'‘“—–‑]))";
    static readonly Dictionary<string, Regex> LetterRx = new Dictionary<string, Regex>();

    /// Precomposed form (NFC). Falls back to the text unchanged on a platform without normalisation data.
    public static string Nfc(string text)
    {
        if (string.IsNullOrEmpty(text)) return text;
        try { return text.IsNormalized(NormalizationForm.FormC) ? text : text.Normalize(NormalizationForm.FormC); }
        catch (System.Exception) { return text; }
    }

    public static string Fix(string text, string language)
    {
        if (string.IsNullOrEmpty(text)) return text;
        string lang = language.ToLowerInvariant().Replace('_', '-');
        if (!lang.StartsWith("zh") && !lang.StartsWith("ja")) text = Nfc(text);
        if (lang.StartsWith("zh") || lang.StartsWith("ja")) return text;
        int dash = lang.IndexOf('-');
        if (dash > 0) lang = lang.Substring(0, dash);

        var saved = new List<string>();
        string s = Protect.Replace(text, m =>
        {
            saved.Add(m.Value);
            return (m.Value.StartsWith("{") || m.Value.StartsWith("%")) ? "" : "";
        });

        if (OneLetter.TryGetValue(lang, out var letters))
        {
            if (!LetterRx.TryGetValue(lang, out var rx))
            {
                rx = new Regex(Left + "([" + letters + letters.ToUpperInvariant() + "]) ");
                LetterRx[lang] = rx;
            }
            for (int i = 0; i < 3; i++) s = rx.Replace(s, "$1" + NBSP);
        }
        if (DashLangs.Contains(lang)) s = Regex.Replace(s, " ([–—])", NBSP + "$1");
        s = Regex.Replace(s, @"(\d) (?=\d{3}(?!\d))", "$1" + (lang == "fr" ? NNBSP : NBSP));
        s = Regex.Replace(s, @"([\d]) (?=[^\W\d_])", "$1" + NBSP);
        s = Regex.Replace(s, @"([\d]) (?=[%‰₫€$£¥₽₴])", "$1" + NBSP);
        if (lang == "fr")
        {
            s = Regex.Replace(s, "[  ]([;:!?»])", NNBSP + "$1");
            s = Regex.Replace(s, "«[  ]", "«" + NNBSP);
        }
        int k = 0;
        return Regex.Replace(s, "[]", m => saved[k++]);
    }
}
