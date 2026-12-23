using System;
using UnityEngine;
using UnityEngine.Rendering;

namespace Vikram.Series
{
    public enum SeriesEase { Linear, Smooth, InCubic, OutCubic, InOutCubic, OutBack, OutExpo, Hold }

    public static class SeriesMath
    {
        public static float Ease(SeriesEase ease, float x)
        {
            x = Mathf.Clamp01(x);
            switch (ease)
            {
                case SeriesEase.Linear: return x;
                case SeriesEase.Smooth: return x * x * (3f - 2f * x);
                case SeriesEase.InCubic: return x * x * x;
                case SeriesEase.OutCubic: return 1f - Mathf.Pow(1f - x, 3f);
                case SeriesEase.InOutCubic: return x < .5f ? 4f * x * x * x : 1f - Mathf.Pow(-2f * x + 2f, 3f) / 2f;
                case SeriesEase.OutBack:
                    const float c1 = 1.70158f, c3 = c1 + 1f;
                    return 1f + c3 * Mathf.Pow(x - 1f, 3f) + c1 * Mathf.Pow(x - 1f, 2f);
                case SeriesEase.OutExpo: return x >= 1f ? 1f : 1f - Mathf.Pow(2f, -10f * x);
                case SeriesEase.Hold: return x >= 1f ? 1f : 0f;
                default: return x;
            }
        }

        /// <summary>Deterministic smooth noise in [-1, 1].</summary>
        public static float Noise(float t, float seed) => Mathf.PerlinNoise(t, seed * 13.37f + .5f) * 2f - 1f;
    }

    [Serializable]
    public struct CameraShot
    {
        public string name;
        public float start, end;
        public Vector3 fromPosition, toPosition;
        public Vector3 fromEuler, toEuler;
        public float fov;
        public SeriesEase ease;
        [Tooltip("Hand-held drift amplitude in metres")] public float drift;
    }

    [Serializable]
    public struct PoseKey
    {
        public float time;
        public Vector3 position, euler, scale;
        public SeriesEase ease;
    }

    [Serializable]
    public class TransformTrack
    {
        public string name;
        public Transform target;
        public PoseKey[] keys = Array.Empty<PoseKey>();

        public void Evaluate(float t)
        {
            if (target == null || keys.Length == 0) return;
            if (t <= keys[0].time) { Apply(keys[0]); return; }
            for (int i = 1; i < keys.Length; i++)
            {
                if (t > keys[i].time) continue;
                PoseKey a = keys[i - 1], b = keys[i];
                float f = SeriesMath.Ease(b.ease, Mathf.InverseLerp(a.time, b.time, t));
                target.localPosition = Vector3.LerpUnclamped(a.position, b.position, f);
                target.localRotation = Quaternion.SlerpUnclamped(Quaternion.Euler(a.euler), Quaternion.Euler(b.euler), f);
                target.localScale = Vector3.LerpUnclamped(a.scale, b.scale, f);
                return;
            }
            Apply(keys[keys.Length - 1]);
        }

        private void Apply(PoseKey k)
        {
            target.localPosition = k.position;
            target.localRotation = Quaternion.Euler(k.euler);
            target.localScale = k.scale;
        }
    }

    [Serializable]
    public struct FloatKey
    {
        public float time, value;
        public SeriesEase ease;
        public FloatKey(float time, float value, SeriesEase ease = SeriesEase.Smooth) { this.time = time; this.value = value; this.ease = ease; }
    }

    public enum FloatTarget { LightIntensity, MaterialFloat, MaterialColorScale, VolumeWeight, DepthOfFieldFocus, PostExposure, ActiveAboveHalf }

    [Serializable]
    public class FloatTrack
    {
        public string name;
        public FloatTarget kind;
        public Light light;
        public Renderer[] renderers = Array.Empty<Renderer>();
        public string property;
        [ColorUsage(true, true)] public Color baseColor = Color.white;
        public Volume volume;
        public GameObject gameObject;
        public FloatKey[] keys = Array.Empty<FloatKey>();

        [NonSerialized] private MaterialPropertyBlock block;

        public float Sample(float t)
        {
            if (keys.Length == 0) return 0f;
            if (t <= keys[0].time) return keys[0].value;
            for (int i = 1; i < keys.Length; i++)
            {
                if (t > keys[i].time) continue;
                float f = SeriesMath.Ease(keys[i].ease, Mathf.InverseLerp(keys[i - 1].time, keys[i].time, t));
                return Mathf.LerpUnclamped(keys[i - 1].value, keys[i].value, f);
            }
            return keys[keys.Length - 1].value;
        }

        public void Evaluate(float t)
        {
            float v = Sample(t);
            switch (kind)
            {
                case FloatTarget.LightIntensity:
                    if (light) light.intensity = v;
                    break;
                case FloatTarget.MaterialFloat:
                case FloatTarget.MaterialColorScale:
                    block ??= new MaterialPropertyBlock();
                    foreach (Renderer r in renderers)
                    {
                        if (r == null) continue;
                        r.GetPropertyBlock(block);
                        if (kind == FloatTarget.MaterialFloat) block.SetFloat(property, v);
                        else block.SetColor(property, baseColor * v);
                        r.SetPropertyBlock(block);
                    }
                    break;
                case FloatTarget.VolumeWeight:
                    if (volume) volume.weight = v;
                    break;
                case FloatTarget.DepthOfFieldFocus:
                case FloatTarget.PostExposure:
                    VolumeProfile profile = volume == null ? null : (Application.isPlaying ? volume.profile : volume.sharedProfile);
                    if (profile == null) break;
                    if (kind == FloatTarget.DepthOfFieldFocus && profile.TryGet(out UnityEngine.Rendering.Universal.DepthOfField dof))
                        dof.focusDistance.value = v;
                    if (kind == FloatTarget.PostExposure && profile.TryGet(out UnityEngine.Rendering.Universal.ColorAdjustments color))
                        color.postExposure.value = v;
                    break;
                case FloatTarget.ActiveAboveHalf:
                    if (gameObject) gameObject.SetActive(v > .5f);
                    break;
            }
        }
    }

    [Serializable]
    public struct ParticleCue
    {
        public string name;
        public ParticleSystem system;
        public float start;
        public float end;
    }

    [Serializable]
    public struct FlickerLight
    {
        public Light light;
        public float baseIntensity;
        [Range(0, 1)] public float amount;
        public float speed;
        public float seed;
        [Tooltip("Optional glow renderers whose _Intensity follows the flicker")] public Renderer[] glows;
    }
}
