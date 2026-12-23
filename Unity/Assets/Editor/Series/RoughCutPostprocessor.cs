using UnityEditor;

namespace Vikram.Editor.Series
{
    /// <summary>
    /// Import settings for the Blender rough-cut exports (Assets/Art/E01/RoughCut/{Sets,Cast,Props}), applied on the
    /// first import so the large FBX files are not imported twice. Materials stay named after the Blender palette;
    /// RoughCutImport replaces them with URP materials on the prefabs.
    /// </summary>
    internal sealed class RoughCutPostprocessor : AssetPostprocessor
    {
        public const string Root = "Assets/Art/E01/RoughCut";

        private void OnPreprocessModel()
        {
            if (!assetPath.StartsWith(Root + "/") || !assetPath.EndsWith(".fbx", System.StringComparison.OrdinalIgnoreCase))
                return;
            Configure((ModelImporter)assetImporter, assetPath);
        }

        /// <summary>Applies the settings; returns true when something changed (so the caller must reimport).</summary>
        public static bool Configure(ModelImporter importer, string path)
        {
            bool cast = path.StartsWith(Root + "/Cast/");
            bool set = path.StartsWith(Root + "/Sets/");
            bool changed = false;

            void Set<T>(T current, T wanted, System.Action<T> apply)
            {
                if (Equals(current, wanted)) return;
                apply(wanted);
                changed = true;
            }

            Set(importer.globalScale, 1f, v => importer.globalScale = v);
            Set(importer.useFileScale, true, v => importer.useFileScale = v);
            Set(importer.importCameras, false, v => importer.importCameras = v);
            Set(importer.importLights, false, v => importer.importLights = v);
            Set(importer.importAnimation, false, v => importer.importAnimation = v);
            Set(importer.importBlendShapes, !set, v => importer.importBlendShapes = v);
            Set(importer.importNormals, ModelImporterNormals.Import, v => importer.importNormals = v);
            Set(importer.importBlendShapeNormals, ModelImporterNormals.None, v => importer.importBlendShapeNormals = v);
            Set(importer.importTangents, ModelImporterTangents.None, v => importer.importTangents = v);
            Set(importer.meshCompression, ModelImporterMeshCompression.Off, v => importer.meshCompression = v);
            Set(importer.indexFormat, ModelImporterIndexFormat.Auto, v => importer.indexFormat = v);
            Set(importer.isReadable, false, v => importer.isReadable = v);
            Set(importer.addCollider, false, v => importer.addCollider = v);
            Set(importer.optimizeGameObjects, false, v => importer.optimizeGameObjects = v);
            Set(importer.materialImportMode, ModelImporterMaterialImportMode.ImportViaMaterialDescription, v => importer.materialImportMode = v);
            Set(importer.materialLocation, ModelImporterMaterialLocation.InPrefab, v => importer.materialLocation = v);
            Set(importer.animationType, cast ? ModelImporterAnimationType.Generic : ModelImporterAnimationType.None,
                v => importer.animationType = v);
            if (cast)
                Set(importer.avatarSetup, ModelImporterAvatarSetup.NoAvatar, v => importer.avatarSetup = v);
            return changed;
        }
    }
}
