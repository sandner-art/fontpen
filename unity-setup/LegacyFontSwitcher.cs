// Per-language fonts for Unity's legacy UI Text (UnityEngine.UI.Text).
//
// A legacy Text has one font, and fallbacks only through that font's importer "Font Names" list.
// Japanese, Simplified and Traditional Chinese share most code points but draw them differently,
// so one Gemunu font cannot fall back to all of them. Instead the font itself is switched:
//
//   every European language + Vietnamese -> Gemunu Libre Game (Latin, Cyrillic, Vietnamese in one file)
//   ja      -> Gemunu Game JP     (its importer's Font Names: the Gemunu of the same weight, for Latin)
//   zh-Hans -> Gemunu Game SC     (same)
//   zh-Hant -> Gemunu Game TC     (same)
//   ko      -> Gemunu Game KR     (same)
//
// Setup: one LegacyFontSwitcher in the first scene (DontDestroyOnLoad is up to you). For each role
// (e.g. "gemunu-regular", "gemunu-bold", "dosis-regular") add the fonts per language; language
// "default" is used for every language not listed. Put a LegacyFontRole on every Text with the role
// name. On language change call LegacyFontSwitcher.SetLanguage("ja").

using System;
using System.Collections.Generic;
using UnityEngine;

public class LegacyFontSwitcher : MonoBehaviour
{
    [Serializable]
    public class LanguageFont
    {
        [Tooltip("default, ja, zh-Hans, zh-Hant, ko, or any other language code")]
        public string language = "default";
        public Font font;
    }

    [Serializable]
    public class Role
    {
        public string role = "gemunu-regular";
        public List<LanguageFont> fonts = new List<LanguageFont>();
    }

    public List<Role> roles = new List<Role>();
    public string startLanguage = "default";

    public static LegacyFontSwitcher Instance { get; private set; }
    public static string Current { get; private set; } = "default";
    public static event Action LanguageChanged;

    void Awake()
    {
        Instance = this;
        SetLanguage(startLanguage);
    }

    public static void SetLanguage(string language)
    {
        Current = string.IsNullOrEmpty(language) ? "default" : language;
        LanguageChanged?.Invoke();
    }

    public Font Resolve(string role, string language)
    {
        var r = roles.Find(x => x.role == role);
        if (r == null) return null;
        // exact code, then the code without region ("zh-Hans-CN" -> "zh-Hans" -> "zh"), then default
        string lang = language;
        while (!string.IsNullOrEmpty(lang))
        {
            var hit = r.fonts.Find(f => string.Equals(f.language, lang, StringComparison.OrdinalIgnoreCase));
            if (hit != null && hit.font != null) return hit.font;
            int cut = lang.LastIndexOf('-');
            lang = cut > 0 ? lang.Substring(0, cut) : null;
        }
        var def = r.fonts.Find(f => f.language == "default");
        return def != null ? def.font : null;
    }
}
