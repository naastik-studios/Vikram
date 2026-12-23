using UnityEngine;

namespace Vikram.RoughCut
{
    /// <summary>Blender source data kept on each set camera.</summary>
    public sealed class RoughCutCameraInfo : MonoBehaviour
    {
        public string blenderName;
        public float lensMm;
        public float sensorWidthMm;
    }
}
