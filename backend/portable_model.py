
import gzip
import hashlib
import json
import math
import os
import struct
from functools import lru_cache
from pathlib import Path

FEATURES = [
    "rainfall_24h_mm",
    "rainfall_72h_mm",
    "elevation_m",
    "slope_degrees",
    "drainage_density"
]

EXPECTED_SHA256 = (
    "5276ead2805e61e16f89403d0d0f585834914e6444ef18c1c73862915dab0dca"
)


def _execute_forest(forest, values):
    row = [
        struct.unpack("<f", struct.pack("<f", value))[0]
        for value in values
    ]

    scores = []

    for tree in forest:
        index = 0

        while len(tree[index]) == 4:
            feature, threshold, left, right = tree[index]

            index = (
                left if row[feature] <= threshold else right
            )

        scores.append(tree[index][0])

    return math.fsum(scores) / len(scores)


@lru_cache(maxsize=1)
def _load_verified(path, modified, size):

    if size > 20 * 1024 * 1024:
        raise ValueError("Unexpected artifact size.")

    raw = Path(path).read_bytes()

    digest = hashlib.sha256(raw).hexdigest()

    if digest != EXPECTED_SHA256:
        raise ValueError("Artifact integrity mismatch.")

    bundle = json.loads(gzip.decompress(raw))

    if bundle.get("features") != FEATURES:
        raise ValueError("Incorrect feature schema.")

    if (
        bundle.get("predictions_enabled") is not False
        or bundle.get("redistribution_approved") is not False
        or bundle.get("independent_review_required") is not True
    ):
        raise ValueError("Incorrect research metadata.")

    forest = bundle["forest"]

    if len(forest) != 300:
        raise ValueError("Incorrect tree count.")

    node_count = 0

    for tree in forest:

        reachable = {0}

        for index, node in enumerate(tree):

            if index not in reachable:
                raise ValueError("Unreachable tree node.")

            if len(node) == 1:
                if not math.isfinite(node[0]) or not 0 <= node[0] <= 1:
                    raise ValueError("Invalid leaf.")

            elif len(node) == 4:
                feature, threshold, left, right = node

                if (
                    not isinstance(feature, int)
                    or not 0 <= feature < len(FEATURES)
                    or not math.isfinite(threshold)
                    or left == right
                    or not all(
                        isinstance(child, int)
                        and index < child < len(tree)
                        for child in (left, right)
                    )
                ):
                    raise ValueError("Invalid tree split.")

                reachable.update((left, right))

            else:
                raise ValueError("Invalid node structure.")

        node_count += len(tree)

    if node_count != 427900:
        raise ValueError("Incorrect node count.")

    # Synthetic fixture, not a real geographical location.
    score = _execute_forest(
        forest, [10.0, 30.0, 12.0, 0.8, 0.06]
    )

    if not math.isfinite(score) or not 0 <= score <= 1:
        raise ValueError("Execution verification failed.")

    return forest, {
        "status": "verified",
        "artifact_loaded": True,
        "tree_count": len(forest),
        "node_count": node_count,
        "sha256": digest,
        "synthetic_execution_passed": True,
        "predictions_enabled": False
    }


def get_portable_execution_status(artifact=None):

    configured = (
        str(artifact)
        if artifact is not None
        else os.environ.get("FLOODGUARD_PORTABLE_MODEL", "")
    )

    try:
        if not configured:
            raise ValueError("Model is not configured.")

        path = Path(configured).expanduser().resolve()
        info = path.stat()

        _, status = _load_verified(
            str(path),
            info.st_mtime_ns,
            info.st_size
        )

        return dict(status)

    except Exception:
        return {
            "status": "artifact_unavailable",
            "artifact_loaded": False,
            "synthetic_execution_passed": False,
            "predictions_enabled": False
        }


if __name__ == "__main__":
    import sys

    result = get_portable_execution_status(sys.argv[1])

    print(json.dumps(result, indent=2))

    if not result["artifact_loaded"]:
        raise SystemExit(1)
