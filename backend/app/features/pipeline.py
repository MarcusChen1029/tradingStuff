from __future__ import annotations

import pandas as pd

from app.features.registry import FEATURES


def build_features(bars: pd.DataFrame, enabled: list[str]) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for key in enabled:
        if key not in FEATURES:
            raise KeyError(f"Unknown feature: {key}")
        frames.append(FEATURES[key].builder(bars))
    if not frames:
        return pd.DataFrame(index=bars.index)
    return pd.concat(frames, axis=1)
