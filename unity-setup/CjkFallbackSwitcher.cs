// Switches the CJK fallback chain of each Gemunu font asset when the game language changes.
//
// Japanese, Simplified Chinese and Traditional Chinese share the same Unicode code points
// for most Han characters but draw them differently, so only one of them may come first.
// Each Gemunu weight asset gets the CJK assets of the matching weight.
//
// Setup: add this component to a bootstrap object, fill in one Entry per Gemunu weight asset
// you use, and call SetLanguage("ja") etc. from your localisation code.
// Note: in the Editor, changing fallback tables edits the font assets on disk; keep the
// "default" chain as the one saved in the assets, or call SetLanguage("default") on exit.

using System;
using System.Collections.Generic;
using TMPro;
using UnityEngine;

public class CjkFallbackSwitcher : MonoBehaviour
{
    [Serializable]
    public class Chain
    {
        [Tooltip("ja, zh-Hans, zh-Hant, ko or default (used for every other language)")]
        public string language = "default";
        [Tooltip("In order: static asset of the language, dynamic asset of the same font, then the other regions' dynamic assets")]
        public List<TMP_FontAsset> fallbacks = new List<TMP_FontAsset>();
    }

    [Serializable]
    public class Entry
    {
        public TMP_FontAsset gemunu;                 // e.g. Gemunu Libre Game Regular SDF
        [Tooltip("Fallbacks that always come first, e.g. the Cyrillic companion of this weight")]
        public List<TMP_FontAsset> fixedFallbacks = new List<TMP_FontAsset>();
        public List<Chain> chains = new List<Chain>();
    }

    public List<Entry> entries = new List<Entry>();
    public string startLanguage = "default";

    void Awake() => SetLanguage(startLanguage);

    void OnApplicationQuit() => SetLanguage("default");

    public void SetLanguage(string language)
    {
        foreach (var e in entries)
        {
            if (e.gemunu == null) continue;
            var chain = e.chains.Find(c => c.language == language) ?? e.chains.Find(c => c.language == "default");
            var table = new List<TMP_FontAsset>(e.fixedFallbacks);
            if (chain != null) table.AddRange(chain.fallbacks);
            e.gemunu.fallbackFontAssetTable = table;
        }
        // Re-layout visible text so characters are looked up in the new chain.
#if UNITY_2022_2_OR_NEWER
        var texts = FindObjectsByType<TMP_Text>(FindObjectsInactive.Include, FindObjectsSortMode.None);
#else
        var texts = FindObjectsOfType<TMP_Text>(true);
#endif
        foreach (var t in texts) t.ForceMeshUpdate(true, true);
    }
}
