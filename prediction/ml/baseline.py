import numpy as np


def moving_average(qtys, window=7):
    """Mean of the last `window` observations (fewer if not enough history)."""
    if len(qtys) == 0:
        raise ValueError("No history")
    return float(np.mean(np.asarray(qtys, dtype=float)[-window:]))
