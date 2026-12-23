using System;
using System.Collections.Generic;
using UnityEngine;

namespace Vikram.Dialogue
{
    /// <summary>One timed mouth shape: a Hindi viseme name (MBP, Dental, Retro, ...) or "Rest".</summary>
    [Serializable]
    public sealed class VisemeKey
    {
        public float start;
        public float end;
        public string value;
    }

    /// <summary>
    /// Samples Hindi viseme timings (Production/tools/hindi_lipsync.py) into shape weights. Each viseme has a
    /// smooth envelope that rises before its start and falls after its end, so neighbours crossfade
    /// (co-articulation) instead of popping. Closures (MBP, FV) always reach full strength; very short open
    /// shapes are softened so fast speech does not flap. The mouth leads the audio slightly, as it does in life.
    /// </summary>
    public static class HindiVisemeSampler
    {
        public static readonly string[] Names =
            { "MBP", "FV", "AA", "A", "E", "I", "O", "U", "S", "Dental", "Retro", "Velar", "Palatal" };

        // Timing from Production/Series/Visemes/hindi_visemes.json ("timing").
        public const float Lead = 0.03f;           // anticipate_s: the mouth shape leads the sound
        private const float Attack = 0.045f;       // attack_s: rise into a shape
        private const float Release = 0.07f;       // release_s: fall out of a shape
        private const float MinBlend = 0.02f;      // very short shapes still get a soft edge

        private static readonly Dictionary<string, int> Index = BuildIndex();

        // Rhubarb letters to Hindi visemes, for tracks that only carry Rhubarb cues.
        private static readonly Dictionary<string, string> FromRhubarbMap = new()
        {
            { "A", "MBP" }, { "B", "S" }, { "C", "E" }, { "D", "AA" }, { "E", "O" },
            { "F", "U" }, { "G", "FV" }, { "H", "Dental" }, { "I", "I" }, { "X", "Rest" },
        };

        private static Dictionary<string, int> BuildIndex()
        {
            var map = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
            for (int i = 0; i < Names.Length; i++)
                map[Names[i]] = i;
            return map;
        }

        public static int ShapeIndex(string name) => name != null && Index.TryGetValue(name, out int i) ? i : -1;

        public static string FromRhubarb(string letter) =>
            letter != null && FromRhubarbMap.TryGetValue(letter, out string v) ? v : "Rest";

        /// <summary>Fills weights[Names.Length] (0..1) for the line's clock in seconds from the line start.</summary>
        public static void Sample(IReadOnlyList<VisemeKey> keys, float clock, float[] weights)
        {
            Array.Clear(weights, 0, weights.Length);
            if (keys == null || keys.Count == 0)
                return;
            float t = clock + Lead;
            for (int i = 0; i < keys.Count; i++)
            {
                VisemeKey key = keys[i];
                if (key.start - Release > t)
                    break;
                if (key.end + Release < t)
                    continue;
                int shape = ShapeIndex(key.value);
                if (shape < 0)
                    continue;
                float duration = Mathf.Max(key.end - key.start, 1e-3f);
                float attack = Mathf.Clamp(duration * 0.8f, MinBlend, Attack);
                float release = Mathf.Clamp(duration * 1.2f, MinBlend, Release);
                float rise = Mathf.SmoothStep(0f, 1f, (t - (key.start - attack * 0.5f)) / attack);
                float fall = 1f - Mathf.SmoothStep(0f, 1f, (t - (key.end - release * 0.5f)) / release);
                float envelope = Mathf.Min(rise, fall);
                if (envelope <= 0f)
                    continue;
                bool closure = shape <= 1; // MBP and FV must read as contact
                float strength = closure ? 1f : Mathf.Clamp01(0.55f + duration / 0.16f);
                weights[shape] = Mathf.Max(weights[shape], envelope * strength);
            }
        }

        /// <summary>Eyelid closure 0..1 for an idle blink schedule (2.4 to 5.5 s apart, 0.16 s long), seeded per actor.</summary>
        public static float Blink(float time, int seed)
        {
            if (time < 0f)
                return 0f;
            var random = new System.Random(seed);
            float at = 0.6f + (float)random.NextDouble() * 1.5f;
            while (at <= time + 0.2f)
            {
                float local = time - at;
                if (local >= 0f && local < 0.16f)
                    return Mathf.Sin(local / 0.16f * Mathf.PI); // close and reopen
                at += 2.4f + (float)random.NextDouble() * 3.1f;
            }
            return 0f;
        }

        public static int Seed(string name)
        {
            unchecked
            {
                int hash = 17;
                foreach (char c in name ?? "")
                    hash = hash * 31 + c;
                return hash;
            }
        }
    }

    /// <summary>The VIS_* (and blink) blend shapes of one MPFB cast member, across all of its meshes.</summary>
    public sealed class HindiVisemeRig
    {
        private readonly List<(SkinnedMeshRenderer renderer, int shape, int viseme)> visemes = new();
        private readonly List<(SkinnedMeshRenderer renderer, int shape)> blinks = new();

        public int VisemeShapeCount => visemes.Count;

        /// <summary>Binds every renderer's VIS_* shapes; returns null when there are none (an older rig).</summary>
        public static HindiVisemeRig Bind(IEnumerable<SkinnedMeshRenderer> renderers)
        {
            var rig = new HindiVisemeRig();
            foreach (SkinnedMeshRenderer renderer in renderers)
            {
                Mesh mesh = renderer.sharedMesh;
                if (mesh == null)
                    continue;
                for (int shape = 0; shape < mesh.blendShapeCount; shape++)
                {
                    string name = mesh.GetBlendShapeName(shape);
                    int dot = name.LastIndexOf('.');
                    if (dot >= 0)
                        name = name.Substring(dot + 1);
                    if (name.StartsWith("VIS_", StringComparison.Ordinal))
                    {
                        int viseme = HindiVisemeSampler.ShapeIndex(name.Substring(4));
                        if (viseme >= 0)
                            rig.visemes.Add((renderer, shape, viseme));
                    }
                    else if (name == "FX_eye-left-closure" || name == "FX_eye-right-closure")
                    {
                        rig.blinks.Add((renderer, shape));
                    }
                }
            }
            return rig.visemes.Count > 0 ? rig : null;
        }

        public void Apply(float[] weights, float blink)
        {
            foreach (var (renderer, shape, viseme) in visemes)
                renderer.SetBlendShapeWeight(shape, Mathf.Clamp01(weights[viseme]) * 100f);
            foreach (var (renderer, shape) in blinks)
                renderer.SetBlendShapeWeight(shape, Mathf.Clamp01(blink) * 100f);
        }
    }
}
