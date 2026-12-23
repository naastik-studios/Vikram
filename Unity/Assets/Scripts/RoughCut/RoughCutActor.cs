using UnityEngine;

namespace Vikram.RoughCut
{
    /// <summary>
    /// Root of a rough-cut character prefab. The root stands on the floor at its feet and faces +Z; the imported
    /// model is a child with the Animator (humanoid avatar when <see cref="humanoid"/> is true), so a builder can pose
    /// it with <c>new HumanPoseHandler(actor.animator.avatar, actor.animator.transform)</c> and muscle values.
    /// </summary>
    [DisallowMultipleComponent]
    public sealed class RoughCutActor : MonoBehaviour
    {
        public string castId;
        public Animator animator;
        public bool humanoid;
        public float heightM;
        [Tooltip("Objects that start hidden (story-state pieces such as Nandu's wrist rope).")]
        public GameObject[] hiddenAtStart = System.Array.Empty<GameObject>();

        public Transform Bone(HumanBodyBones bone) =>
            animator != null && humanoid ? animator.GetBoneTransform(bone) : null;

        /// <summary>Faces the actor (yaw only) towards a world position.</summary>
        public void Face(Vector3 target)
        {
            Vector3 direction = target - transform.position;
            direction.y = 0f;
            if (direction.sqrMagnitude > 1e-6f)
                transform.rotation = Quaternion.LookRotation(direction, Vector3.up);
        }
    }
}
