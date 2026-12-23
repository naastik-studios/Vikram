using System;
using System.Collections.Generic;
using UnityEngine;

namespace Vikram.RoughCut
{
    /// <summary>
    /// Lookup for a rough-cut set prefab (Assets/Art/E01/RoughCut/Prefabs/Sets/SET_&lt;Set&gt;.prefab).
    /// Marks and cameras are child transforms named by their rough-cut id (E01_RoughCut.json). Mark transforms sit
    /// at the floor/seat contact point; camera transforms carry a disabled Camera with the Blender lens.
    /// </summary>
    [DisallowMultipleComponent]
    public sealed class RoughCutSet : MonoBehaviour
    {
        public string setName;
        public Transform geometry;
        public Transform marks;
        public Transform namedMarks;
        public Transform cameras;
        public Transform lighting;

        [Serializable]
        public struct TimeOfDay
        {
            public string label;
            public GameObject lights;
            public Color ambientSky;
            public Color ambientEquator;
            public Color ambientGround;
            public Color background;
        }

        public TimeOfDay[] timesOfDay = Array.Empty<TimeOfDay>();

        /// <summary>A mark by rough-cut id ("reading", "chabutra", "seat_03") or by its Blender empty name.</summary>
        public Transform Mark(string id)
        {
            Transform found = marks != null ? marks.Find(id) : null;
            if (found == null && namedMarks != null)
                found = namedMarks.Find(id);
            return found;
        }

        /// <summary>A set camera by rough-cut id ("chamber_wide", "CAM | Root seat").</summary>
        public Camera GetCamera(string id)
        {
            Transform found = cameras != null ? cameras.Find(id) : null;
            if (found == null && cameras != null)
            {
                foreach (Transform child in cameras)
                {
                    var tag = child.GetComponent<RoughCutCameraInfo>();
                    if (tag != null && tag.blenderName == id)
                        return child.GetComponent<Camera>();
                }
            }
            return found != null ? found.GetComponent<Camera>() : null;
        }

        public IEnumerable<string> MarkIds()
        {
            if (marks == null) yield break;
            foreach (Transform child in marks) yield return child.name;
        }

        public IEnumerable<string> CameraIds()
        {
            if (cameras == null) yield break;
            foreach (Transform child in cameras) yield return child.name;
        }

        /// <summary>Turns on one time-of-day light rig ("morning", "evening", "night", "day") and its ambient colours.</summary>
        public bool ApplyTimeOfDay(string label)
        {
            bool found = false;
            foreach (TimeOfDay entry in timesOfDay)
            {
                bool on = string.Equals(entry.label, label, StringComparison.OrdinalIgnoreCase);
                if (entry.lights != null) entry.lights.SetActive(on);
                if (!on) continue;
                found = true;
                RenderSettings.ambientMode = UnityEngine.Rendering.AmbientMode.Trilight;
                RenderSettings.ambientSkyColor = entry.ambientSky;
                RenderSettings.ambientEquatorColor = entry.ambientEquator;
                RenderSettings.ambientGroundColor = entry.ambientGround;
            }
            return found;
        }

        public Color Background(string label)
        {
            foreach (TimeOfDay entry in timesOfDay)
                if (string.Equals(entry.label, label, StringComparison.OrdinalIgnoreCase))
                    return entry.background;
            return Color.black;
        }
    }
}
