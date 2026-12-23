using System;
using UnityEngine;

namespace Vikram.Dialogue
{
    /// <summary>
    /// Plays one Hindi line on a cast member from an AudioSource: assign the character root, the line's audio
    /// and its viseme JSON (hindi_lipsync.py --out: {"text", "visemes": [{start, end, value}]}).
    /// </summary>
    [DisallowMultipleComponent]
    public sealed class HindiLipSyncPlayer : MonoBehaviour
    {
        [Serializable]
        private sealed class Line
        {
            public string text;
            public VisemeKey[] visemes;
        }

        [SerializeField] private GameObject character;
        [SerializeField] private AudioSource voice;
        [SerializeField] private TextAsset visemeTrack;
        [SerializeField] private bool idleBlinks = true;

        private HindiVisemeRig rig;
        private VisemeKey[] keys;
        private readonly float[] weights = new float[HindiVisemeSampler.Names.Length];
        private int seed;

        private void OnEnable()
        {
            GameObject root = character != null ? character : gameObject;
            rig = HindiVisemeRig.Bind(root.GetComponentsInChildren<SkinnedMeshRenderer>(true));
            keys = visemeTrack != null ? JsonUtility.FromJson<Line>(visemeTrack.text)?.visemes : null;
            seed = HindiVisemeSampler.Seed(root.name);
            if (rig == null)
                Debug.LogWarning($"{name}: no VIS_ blend shapes under {root.name}.", this);
        }

        private void LateUpdate()
        {
            if (rig == null)
                return;
            bool speaking = voice != null && voice.isPlaying && voice.clip != null;
            float clock = speaking ? voice.timeSamples / (float)voice.clip.frequency : -1f;
            if (speaking)
                HindiVisemeSampler.Sample(keys, clock, weights);
            else
                Array.Clear(weights, 0, weights.Length);
            rig.Apply(weights, idleBlinks ? HindiVisemeSampler.Blink(Time.time, seed) : 0f);
        }
    }
}
