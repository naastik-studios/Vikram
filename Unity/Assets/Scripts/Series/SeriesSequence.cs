using System;
using UnityEngine;

namespace Vikram.Series
{
    /// <summary>
    /// Data-driven, frame-exact sequence used by the reusable series intro and end credits.
    /// Play Mode follows the soundtrack clock; offline rendering calls <see cref="EvaluateFrame"/>.
    /// Every timing, pose and value is a serialized track, so episodes can be re-timed in the Inspector.
    /// </summary>
    [ExecuteAlways]
    public class SeriesSequence : MonoBehaviour
    {
        private static readonly int SeriesTime = Shader.PropertyToID("_SeriesTime");

        [Header("Timing")]
        public float duration = 15f;
        public int fps = 24;
        public bool playOnStart = true;
        public AudioSource soundtrack;

        [Header("Camera")]
        public Camera shotCamera;
        public CameraShot[] shots = Array.Empty<CameraShot>();
        public FloatKey[] shake = Array.Empty<FloatKey>();

        [Header("Tracks")]
        public TransformTrack[] transforms = Array.Empty<TransformTrack>();
        public FloatTrack[] floats = Array.Empty<FloatTrack>();
        public ParticleCue[] particles = Array.Empty<ParticleCue>();
        public FlickerLight[] flickers = Array.Empty<FlickerLight>();

        [Header("Preview")]
        [Range(0, 60)] public float previewTime;

        private float playStart;
        private MaterialPropertyBlock glowBlock;

        public int FrameCount => Mathf.RoundToInt(duration * fps);

        private void Start()
        {
            if (!Application.isPlaying || !playOnStart) return;
            playStart = Time.time;
            if (soundtrack != null && soundtrack.clip != null) soundtrack.Play();
        }

        private void Update()
        {
            if (!Application.isPlaying) return;
            float t = soundtrack != null && soundtrack.isPlaying ? soundtrack.time : Time.time - playStart;
            Evaluate(Mathf.Min(t, duration));
        }

        // Scrub in Edit Mode with the Preview Time slider.
        private void OnValidate()
        {
            if (!Application.isPlaying && isActiveAndEnabled) Evaluate(previewTime);
        }

        public void EvaluateFrame(int frame) => Evaluate(frame / (float)fps);

        public void Evaluate(float t)
        {
            Shader.SetGlobalFloat(SeriesTime, t);
            EvaluateCamera(t);
            foreach (TransformTrack track in transforms) track.Evaluate(t);
            foreach (FloatTrack track in floats) track.Evaluate(t);
            foreach (ParticleCue cue in particles)
            {
                if (cue.system == null) continue;
                float local = t - cue.start;
                bool active = local >= 0f && (cue.end <= cue.start || t <= cue.end + 4f);
                if (!active)
                {
                    cue.system.Clear(true);
                    continue;
                }
                cue.system.Simulate(Mathf.Max(local, 0.0001f), true, true, true);
            }
            glowBlock ??= new MaterialPropertyBlock();
            foreach (FlickerLight f in flickers)
            {
                float n = SeriesMath.Noise(t * f.speed, f.seed) * .6f + SeriesMath.Noise(t * f.speed * 2.7f, f.seed + 3f) * .4f;
                float scale = 1f + n * f.amount;
                if (f.light != null) f.light.intensity = f.baseIntensity * scale;
                if (f.glows == null) continue;
                foreach (Renderer r in f.glows)
                {
                    if (r == null) continue;
                    r.GetPropertyBlock(glowBlock);
                    glowBlock.SetFloat("_Intensity", scale);
                    r.SetPropertyBlock(glowBlock);
                }
            }
        }

        private void EvaluateCamera(float t)
        {
            if (shotCamera == null || shots.Length == 0) return;
            CameraShot shot = shots[0];
            foreach (CameraShot s in shots)
                if (t >= s.start) shot = s;
            float f = SeriesMath.Ease(shot.ease, Mathf.InverseLerp(shot.start, shot.end, t));
            Vector3 position = Vector3.LerpUnclamped(shot.fromPosition, shot.toPosition, f);
            Quaternion rotation = Quaternion.SlerpUnclamped(Quaternion.Euler(shot.fromEuler), Quaternion.Euler(shot.toEuler), f);
            if (shot.drift > 0f)
            {
                position += new Vector3(SeriesMath.Noise(t * .35f, 1f), SeriesMath.Noise(t * .3f, 2f), 0f) * shot.drift;
                rotation *= Quaternion.Euler(SeriesMath.Noise(t * .25f, 3f) * shot.drift * 8f, SeriesMath.Noise(t * .22f, 4f) * shot.drift * 8f, 0f);
            }
            float amount = SampleKeys(shake, t);
            if (amount > 0f)
                rotation *= Quaternion.Euler(SeriesMath.Noise(t * 31f, 7f) * amount, SeriesMath.Noise(t * 29f, 8f) * amount, SeriesMath.Noise(t * 23f, 9f) * amount * .5f);
            Transform cam = shotCamera.transform;
            cam.SetPositionAndRotation(position, rotation);
            if (shot.fov > 1f) shotCamera.fieldOfView = shot.fov;
        }

        private static float SampleKeys(FloatKey[] keys, float t)
        {
            if (keys == null || keys.Length == 0) return 0f;
            if (t <= keys[0].time) return keys[0].value;
            for (int i = 1; i < keys.Length; i++)
            {
                if (t > keys[i].time) continue;
                float f = SeriesMath.Ease(keys[i].ease, Mathf.InverseLerp(keys[i - 1].time, keys[i].time, t));
                return Mathf.LerpUnclamped(keys[i - 1].value, keys[i].value, f);
            }
            return keys[keys.Length - 1].value;
        }
    }
}
