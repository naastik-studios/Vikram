using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.Text;
using UnityEngine;

namespace Vikram.Editor.Series
{
    /// <summary>Small JSON reader/writer for the rough-cut manifests (JsonUtility cannot read dictionaries).</summary>
    internal static class RoughCutJson
    {
        public static object Parse(string text)
        {
            int i = 0;
            object value = ReadValue(text, ref i);
            return value;
        }

        private static void Skip(string s, ref int i)
        {
            while (i < s.Length && char.IsWhiteSpace(s[i])) i++;
        }

        private static object ReadValue(string s, ref int i)
        {
            Skip(s, ref i);
            char c = s[i];
            if (c == '{')
            {
                var result = new Dictionary<string, object>(StringComparer.Ordinal);
                i++;
                Skip(s, ref i);
                if (s[i] == '}') { i++; return result; }
                while (true)
                {
                    Skip(s, ref i);
                    string key = ReadString(s, ref i);
                    Skip(s, ref i);
                    i++; // ':'
                    result[key] = ReadValue(s, ref i);
                    Skip(s, ref i);
                    if (s[i] == ',') { i++; continue; }
                    i++; // '}'
                    return result;
                }
            }
            if (c == '[')
            {
                var result = new List<object>();
                i++;
                Skip(s, ref i);
                if (s[i] == ']') { i++; return result; }
                while (true)
                {
                    result.Add(ReadValue(s, ref i));
                    Skip(s, ref i);
                    if (s[i] == ',') { i++; continue; }
                    i++; // ']'
                    return result;
                }
            }
            if (c == '"') return ReadString(s, ref i);
            if (s.Length - i >= 4 && string.CompareOrdinal(s, i, "true", 0, 4) == 0) { i += 4; return true; }
            if (s.Length - i >= 5 && string.CompareOrdinal(s, i, "false", 0, 5) == 0) { i += 5; return false; }
            if (s.Length - i >= 4 && string.CompareOrdinal(s, i, "null", 0, 4) == 0) { i += 4; return null; }
            int start = i;
            while (i < s.Length && "+-0123456789.eE".IndexOf(s[i]) >= 0) i++;
            return double.Parse(s.Substring(start, i - start), CultureInfo.InvariantCulture);
        }

        private static string ReadString(string s, ref int i)
        {
            var sb = new StringBuilder();
            i++; // opening quote
            while (s[i] != '"')
            {
                char c = s[i++];
                if (c != '\\') { sb.Append(c); continue; }
                char e = s[i++];
                switch (e)
                {
                    case 'n': sb.Append('\n'); break;
                    case 't': sb.Append('\t'); break;
                    case 'r': sb.Append('\r'); break;
                    case 'b': sb.Append('\b'); break;
                    case 'f': sb.Append('\f'); break;
                    case 'u':
                        sb.Append((char)int.Parse(s.Substring(i, 4), NumberStyles.HexNumber, CultureInfo.InvariantCulture));
                        i += 4;
                        break;
                    default: sb.Append(e); break;
                }
            }
            i++;
            return sb.ToString();
        }

        // ------------------------------------------------------------ typed access

        public static Dictionary<string, object> Obj(object o) => o as Dictionary<string, object> ?? new Dictionary<string, object>();
        public static List<object> Arr(object o) => o as List<object> ?? new List<object>();

        public static object Get(this Dictionary<string, object> d, string key) => d.TryGetValue(key, out object v) ? v : null;
        public static string Str(this Dictionary<string, object> d, string key, string fallback = "") => d.Get(key) as string ?? fallback;
        public static float Num(this Dictionary<string, object> d, string key, float fallback = 0f) =>
            d.Get(key) is double v ? (float)v : d.Get(key) is bool b ? (b ? 1f : 0f) : fallback;
        public static bool Bool(this Dictionary<string, object> d, string key) => d.Get(key) is bool b && b;
        public static Dictionary<string, object> Child(this Dictionary<string, object> d, string key) => Obj(d.Get(key));
        public static List<object> Items(this Dictionary<string, object> d, string key) => Arr(d.Get(key));

        public static Vector3 Vec(this Dictionary<string, object> d, string key, Vector3 fallback = default)
        {
            var a = Arr(d.Get(key));
            return a.Count >= 3 ? new Vector3((float)(double)a[0], (float)(double)a[1], (float)(double)a[2]) : fallback;
        }

        public static Color Col(this Dictionary<string, object> d, string key, Color fallback)
        {
            var a = Arr(d.Get(key));
            if (a.Count < 3) return fallback;
            return new Color((float)(double)a[0], (float)(double)a[1], (float)(double)a[2], a.Count > 3 ? (float)(double)a[3] : 1f);
        }

        // ------------------------------------------------------------ writer

        public static string Write(object value)
        {
            var sb = new StringBuilder();
            WriteValue(sb, value, 0);
            sb.Append('\n');
            return sb.ToString();
        }

        private static void WriteValue(StringBuilder sb, object value, int indent)
        {
            switch (value)
            {
                case null: sb.Append("null"); break;
                case string s: WriteString(sb, s); break;
                case bool b: sb.Append(b ? "true" : "false"); break;
                case float f: sb.Append(Math.Round(f, 5).ToString("R", CultureInfo.InvariantCulture)); break;
                case double d: sb.Append(Math.Round(d, 5).ToString("R", CultureInfo.InvariantCulture)); break;
                case int n: sb.Append(n.ToString(CultureInfo.InvariantCulture)); break;
                case long n: sb.Append(n.ToString(CultureInfo.InvariantCulture)); break;
                case Vector3 v: WriteValue(sb, new List<object> { v.x, v.y, v.z }, indent); break;
                case IDictionary dict:
                {
                    if (dict.Count == 0) { sb.Append("{}"); break; }
                    sb.Append("{\n");
                    int k = 0;
                    foreach (DictionaryEntry entry in dict)
                    {
                        sb.Append(' ', indent + 1);
                        WriteString(sb, entry.Key.ToString());
                        sb.Append(": ");
                        WriteValue(sb, entry.Value, indent + 1);
                        if (++k < dict.Count) sb.Append(',');
                        sb.Append('\n');
                    }
                    sb.Append(' ', indent).Append('}');
                    break;
                }
                case IEnumerable list:
                {
                    var items = new List<object>();
                    foreach (object item in list) items.Add(item);
                    bool simple = items.TrueForAll(item => item is null or string or bool or float or double or int or long);
                    if (simple)
                    {
                        sb.Append('[');
                        for (int j = 0; j < items.Count; j++)
                        {
                            if (j > 0) sb.Append(", ");
                            WriteValue(sb, items[j], indent);
                        }
                        sb.Append(']');
                        break;
                    }
                    sb.Append("[\n");
                    for (int j = 0; j < items.Count; j++)
                    {
                        sb.Append(' ', indent + 1);
                        WriteValue(sb, items[j], indent + 1);
                        if (j < items.Count - 1) sb.Append(',');
                        sb.Append('\n');
                    }
                    sb.Append(' ', indent).Append(']');
                    break;
                }
                default: WriteString(sb, value.ToString()); break;
            }
        }

        private static void WriteString(StringBuilder sb, string s)
        {
            sb.Append('"');
            foreach (char c in s)
            {
                switch (c)
                {
                    case '"': sb.Append("\\\""); break;
                    case '\\': sb.Append("\\\\"); break;
                    case '\n': sb.Append("\\n"); break;
                    case '\r': sb.Append("\\r"); break;
                    case '\t': sb.Append("\\t"); break;
                    default:
                        if (c < ' ') sb.Append("\\u").Append(((int)c).ToString("x4"));
                        else sb.Append(c);
                        break;
                }
            }
            sb.Append('"');
        }
    }
}
