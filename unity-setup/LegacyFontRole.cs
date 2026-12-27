// Put on every legacy UI Text that should follow the game language (see LegacyFontSwitcher).
using UnityEngine;
using UnityEngine.UI;

[RequireComponent(typeof(Text))]
public class LegacyFontRole : MonoBehaviour
{
    [Tooltip("Role name from the LegacyFontSwitcher table, e.g. gemunu-regular")]
    public string role = "gemunu-regular";

    void OnEnable()
    {
        LegacyFontSwitcher.LanguageChanged += Apply;
        Apply();
    }

    void OnDisable() => LegacyFontSwitcher.LanguageChanged -= Apply;

    public void Apply()
    {
        var switcher = LegacyFontSwitcher.Instance;
        if (switcher == null) return;
        var font = switcher.Resolve(role, LegacyFontSwitcher.Current);
        var text = GetComponent<Text>();
        if (font != null && text.font != font) text.font = font;
    }
}
