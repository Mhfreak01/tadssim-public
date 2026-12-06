import numpy as np

def quaternion_from_euler(ai, aj, ak, axes: str = "sxyz"):
    """
    NumPy‑Portierung von tf_transformations.quaternion_from_euler.
    
    Parameter
    ----------
    ai, aj, ak : float
        Euler‑Winkel (Radiant). Bei der Standardsequenz 'sxyz' gilt
        ai = Roll  (Rotation um X),
        aj = Pitch (Rotation um Y),
        ak = Yaw   (Rotation um Z).
    axes : str, optional
        Achsen‑/Konventions‑String (24 Varianten wie in tf_transformations).
        Voreinstellung: 'sxyz'.
    
    Returns
    -------
    numpy.ndarray, shape (4,)
        Quaternion (x, y, z, w).
    """
    _next_axis = [1, 2, 0, 1]

    # Mapping Achsen‑String -> (firstaxis, parity, repetition, frame)
    _axes2tuple = {
        # static (s) frame
        "sxyz": (0, 0, 0, 0), "sxyx": (0, 0, 1, 0),
        "sxzy": (0, 1, 0, 0), "sxzx": (0, 1, 1, 0),
        "syzx": (1, 0, 0, 0), "syzy": (1, 0, 1, 0),
        "syxz": (1, 1, 0, 0), "syxy": (1, 1, 1, 0),
        "szxy": (2, 0, 0, 0), "szxz": (2, 0, 1, 0),
        "szyx": (2, 1, 0, 0), "szyz": (2, 1, 1, 0),
        # rotating (r) frame
        "rzyx": (0, 0, 0, 1), "rxyx": (0, 0, 1, 1),
        "ryxz": (0, 1, 0, 1), "rxzx": (0, 1, 1, 1),
        "rxzy": (1, 0, 0, 1), "ryzy": (1, 0, 1, 1),
        "rzxy": (1, 1, 0, 1), "ryxy": (1, 1, 1, 1),
        "ryzx": (2, 0, 0, 1), "rzxz": (2, 0, 1, 1),
        "rxyz": (2, 1, 0, 1), "rzyz": (2, 1, 1, 1)
    }

    try:
        firstaxis, parity, repetition, frame = _axes2tuple[axes]
    except KeyError:
        raise ValueError(f"Ungültige Achsen‑Sequenz: {axes!r}")

    i = firstaxis
    j = _next_axis[i + parity]
    k = _next_axis[i - parity + 1]

    # ggf. Winkel vertauschen / invertieren, um Frame‑ und Paritäts‑Effekte abzubilden
    if frame:      # rotierender Frame („r…“)
        ai, ak = ak, ai
    if parity:     # ungerade Parität
        aj = -aj

    # Halbwinkel vorbereiten
    ai *= 0.5
    aj *= 0.5
    ak *= 0.5

    ci, cj, ck = np.cos([ai, aj, ak])
    si, sj, sk = np.sin([ai, aj, ak])

    cc = ci * ck
    cs = ci * sk
    sc = si * ck
    ss = si * sk

    q = np.empty(4, dtype=np.float64)

    if repetition:         # z. B. 'sxyx'
        q[i] = cj * (cs + sc)
        q[j] = sj * (cc + ss)
        q[k] = sj * (cs - sc)
        q[3] = cj * (cc - ss)
    else:                  # z. B. 'sxyz'
        q[i] = cj * sc - sj * cs
        q[j] = cj * ss + sj * cc
        q[k] = cj * cs - sj * sc
        q[3] = cj * cc + sj * ss

    if parity:             # Paritätseffekt korrigieren
        q[j] *= -1.0

    return q
