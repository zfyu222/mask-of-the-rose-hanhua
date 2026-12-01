using System;
using System.Collections.Generic;
using TMPro;
using UnityEngine;

namespace MaskOfTheRose.Localization
{
    public static class ChineseFont
    {
        private static TMP_FontAsset font;
        private static bool attempted;

        public static List<TMP_FontAsset> AddFallback(List<TMP_FontAsset> fallbacks)
        {
            if (!attempted)
            {
                attempted = true;
                try
                {
                    font = TMP_FontAsset.CreateFontAsset("Microsoft YaHei", "Regular", 72);
                    if (font == null)
                    {
                        font = TMP_FontAsset.CreateFontAsset("Microsoft YaHei UI", "Regular", 72);
                    }
                    if (font != null)
                    {
                        font.name = "Mask of the Rose Chinese fallback";
                        UnityEngine.Object.DontDestroyOnLoad(font);
                        Debug.Log("[MaskOfTheRose.ZH] Chinese TMP fallback registered");
                    }
                }
                catch (Exception error)
                {
                    Debug.LogWarning("[MaskOfTheRose.ZH] " + error);
                }
            }
            if (font == null)
            {
                return fallbacks;
            }
            if (fallbacks == null)
            {
                return new List<TMP_FontAsset> { font };
            }
            if (!fallbacks.Contains(font))
            {
                int firstEmpty = fallbacks.IndexOf(null);
                fallbacks.Insert(firstEmpty < 0 ? fallbacks.Count : firstEmpty, font);
            }
            return fallbacks;
        }
    }
}
