using System;
using System.Collections.Generic;
using UnityEngine;
using Object = UnityEngine.Object;

namespace Vikram.Editor.Series
{
    // Repeated Camera.Render calls in one Editor update reuse stale skinning data.
    // Bake the sampled pose into disposable meshes for frame-accurate batch renders.
    public sealed class BakedSkinning : IDisposable
    {
        private sealed class Deformation
        {
            public SkinnedMeshRenderer source;
            public MeshFilter filter;
            public MeshRenderer target;
            public Mesh buffer;
            public bool hidden;
        }

        private readonly List<Deformation> meshes = new();

        public BakedSkinning(GameObject root)
        {
            foreach (var source in root.GetComponentsInChildren<SkinnedMeshRenderer>(true))
            {
                if (source.sharedMesh == null)
                    continue;
                var proxy = new GameObject("Frame render mesh")
                {
                    hideFlags = HideFlags.HideAndDontSave,
                    layer = source.gameObject.layer
                };
                proxy.transform.SetParent(source.transform, false);
                var buffer = new Mesh { hideFlags = HideFlags.HideAndDontSave };
                buffer.MarkDynamic();
                var filter = proxy.AddComponent<MeshFilter>();
                var target = proxy.AddComponent<MeshRenderer>();
                target.enabled = false;
                target.sharedMaterials = source.sharedMaterials;
                target.shadowCastingMode = source.shadowCastingMode;
                target.receiveShadows = source.receiveShadows;
                target.lightProbeUsage = source.lightProbeUsage;
                target.reflectionProbeUsage = source.reflectionProbeUsage;
                meshes.Add(new Deformation { source = source, filter = filter, target = target, buffer = buffer, hidden = source.forceRenderingOff });
                source.forceRenderingOff = true;
            }
        }

        public void UpdateGeometry()
        {
            foreach (Deformation entry in meshes)
            {
                bool visible = !entry.hidden && entry.source.enabled && entry.source.gameObject.activeInHierarchy;
                if (visible)
                {
                    // Publish a populated mesh and its sampled bounds before registering it for culling.
                    bool firstVisibleFrame = !entry.target.enabled;
                    entry.source.BakeMesh(entry.buffer);
                    entry.buffer.RecalculateBounds();
                    if (firstVisibleFrame)
                        entry.filter.sharedMesh = entry.buffer;
                    entry.target.localBounds = entry.buffer.bounds;
                }
                entry.target.enabled = visible;
            }
        }

        public void Dispose()
        {
            foreach (Deformation entry in meshes)
            {
                entry.source.forceRenderingOff = entry.hidden;
                Object.DestroyImmediate(entry.target.gameObject);
                Object.DestroyImmediate(entry.buffer);
            }
        }
    }
}
