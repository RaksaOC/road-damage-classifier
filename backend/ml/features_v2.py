"""Features v2 (EXPERIMENT): one photo (640 x 400 frame) -> 40 rows of numbers, one per 80 x 80 square.

Not used by the app yet: ml/features.py (v1) stays the app's and the team's feature code until v2 is adopted
(notebook 14, section 7, lists the steps). Notebook 14 writes 09_features/X_v2.npy with this module.

Why: the v1 features (HOG on a 64 x 64 resize, 8 px cells = 1,764 numbers, + 5 simple measures) gave every
model a val macro F1 of only 0.21-0.26. Notebook 12b_features_v2 added hand-crafted groups one at a time on
fixed models and kept only those that raised validation macro F1. GROUPS lists the kept ones, in column order.
Some groups need the whole photo (its average colour, the square's neighbours, its position), so the entry
point is extract_photo(frame), not one square at a time. Every group function here is the exact code 12b scored.
"""
import numpy as np
from PIL import Image
from scipy.signal import fftconvolve
from skimage.color import rgb2hsv, rgb2lab
from skimage.feature import canny, graycomatrix, graycoprops, hog, local_binary_pattern
from skimage.filters import frangi, gabor_kernel, sato
from skimage.morphology import black_tophat, disk, white_tophat
from skimage.transform import probabilistic_hough_line

SQ = 80
ROWS, COLS = 5, 8  # 40 squares per 640 x 400 frame, row 0 = far away, col 0 = left

# ASSUMPTION: "much darker" = at least 0.12 below the photo's average brightness (brightness 0-1,
# so about 30 of 255 grey levels). Phase 9.3 checked that dark share separates the classes.
DARK_BELOW = 0.12
SIMPLE = ["dark_share", "edge_density", "gx_share", "gy_share", "contrast"]

# ---------------------------------------------------------------- photo-level numbers

def photo_brightness(frame):
    """Average brightness (0-1) of the whole 640 x 400 photo; the reference for 'dark share'."""
    img = frame if isinstance(frame, Image.Image) else Image.fromarray(np.asarray(frame, dtype=np.uint8))
    return float(np.asarray(img.convert("L"), dtype=np.float64).mean() / 255)


def photo_stats(frame):
    """[brightness, mean L, mean a, mean b, mean S, mean V] of the whole frame: the reference the colour
    features are measured against, so the photo's lighting and asphalt colour cancel out."""
    a = np.asarray(frame, dtype=np.uint8)
    lab, hsv = rgb2lab(a).reshape(-1, 3).mean(0), rgb2hsv(a).reshape(-1, 3).mean(0)
    return np.r_[photo_brightness(frame), lab, hsv[1:]]


def squares(frame):
    """The 40 squares of a frame as (40, 80, 80, 3) uint8, row by row."""
    a = np.asarray(frame, dtype=np.uint8)
    return a.reshape(ROWS, SQ, COLS, SQ, 3).transpose(0, 2, 1, 3, 4).reshape(ROWS * COLS, SQ, SQ, 3)


# ---------------------------------------------------------------- per-square groups

def gray80(square):
    """80 x 80 colour -> 80 x 80 grayscale, brightness 0-1 (no resize)."""
    return np.asarray(Image.fromarray(np.asarray(square, dtype=np.uint8)).convert("L"), dtype=np.float64) / 255


def simple_measures(g, photo_mean):
    """The 5 simple measures of a grayscale square (see SIMPLE for the order)."""
    dark_share = (g < photo_mean - DARK_BELOW).mean()
    edge_density = canny(g).mean()
    gy, gx = np.gradient(g)  # gx: change left -> right (strong at vertical lines), gy: change top -> bottom
    ax, ay = np.abs(gx).sum(), np.abs(gy).sum()
    total = ax + ay
    gx_share = ax / total if total > 0 else 0.5  # a perfectly flat square has no direction: call it 50/50
    gy_share = ay / total if total > 0 else 0.5
    return np.array([dark_share, edge_density, gx_share, gy_share, g.std()])


def hog_part(g, ppc, cpb, orient=9):
    return hog(g, orientations=orient, pixels_per_cell=(ppc, ppc), cells_per_block=(cpb, cpb), feature_vector=True)


def lbp_part(g, specs, quarters=False):
    """Uniform LBP histograms (share of pixels per pattern), whole square or per quarter."""
    g8 = (g * 255).astype(np.uint8)
    out = []
    for P, R in specs:
        codes = local_binary_pattern(g8, P, R, method="uniform").astype(int)
        parts = [codes] if not quarters else [codes[:40, :40], codes[:40, 40:], codes[40:, :40], codes[40:, 40:]]
        out += [np.bincount(p.ravel(), minlength=P + 2) / p.size for p in parts]
    return np.concatenate(out)


LAB_RANGE = [(-50, 50), (-20, 20), (-20, 20)]  # square minus photo mean
HSV_RANGE = [(-0.3, 0.3), (-0.4, 0.4)]


def colour_part(square, stats, space, hist):
    """Mean, std (and 8-bin histograms) of each channel, as the square minus the photo's mean."""
    a = np.asarray(square, dtype=np.uint8)
    if space == "lab":
        px, ref, rng = rgb2lab(a).reshape(-1, 3), stats[1:4], LAB_RANGE
    else:  # hsv: saturation and value only; hue is unstable on grey road
        px, ref, rng = rgb2hsv(a).reshape(-1, 3)[:, 1:], stats[4:6], HSV_RANGE
    d = px - ref
    out = [d.mean(0), d.std(0)]
    if hist:
        out += [np.histogram(np.clip(d[:, j], *r), bins=8, range=r)[0] / len(d) for j, r in enumerate(rng)]
    return np.concatenate(out)


ANGLES = [0, np.pi / 4, np.pi / 2, 3 * np.pi / 4]


def glcm_part(g, dists):
    q = (g * 31.999).astype(np.uint8)  # 32 grey levels
    m = graycomatrix(q, dists, ANGLES, levels=32, symmetric=True, normed=True)
    return np.concatenate([graycoprops(m, p).ravel() for p in ("contrast", "homogeneity", "energy", "correlation")])


_GABOR = [gabor_kernel(f, theta=t) for f in (0.1, 0.2, 0.3) for t in ANGLES]


def gabor_part(g):
    """Size of the response to 12 stripe filters (4 angles x 3 widths): mean and std each."""
    g = g - g.mean()
    out = []
    for k in _GABOR:
        mag = np.hypot(fftconvolve(g, np.real(k), mode="same"), fftconvolve(g, np.imag(k), mode="same"))
        out += [mag.mean(), mag.std()]
    return np.array(out)


SIGMAS = (1, 2, 3)
# 95th percentile of each filter's response on 300 training squares (notebook 12b, step 5)
T_SATO = None
T_FRANGI = None


def ridge_part(g, filt, T):
    r = filt(g, SIGMAS, black_ridges=True)  # dark thin lines 1-3 px wide: cracks
    return np.array([r.mean(), r.std(), r.max(), (r > T).mean()])


def blackhat_part(g):
    b = black_tophat(g, disk(4))  # dark details narrower than ~8 px
    return np.array([b.mean(), b.std(), (b > 0.08).mean()])


# ---- notebook 16 candidates, aimed at the false alarms seen in the app (lane lines, kerbs, cars)

def paint_part(square, stats):
    """Road paint: share of white (much brighter than the photo, hardly any colour) and yellow pixels, then how
    line-like the paint is (0 = a thin line, 1 = a round blob) and how upright its main axis is (1 = vertical)."""
    hsv = rgb2hsv(np.asarray(square, dtype=np.uint8))
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    white = (v > stats[5] + 0.15) & (s < 0.2)
    yellow = (h > 0.10) & (h < 0.20) & (s > 0.3) & (v > stats[5])
    paint = white | yellow
    elong, upright = 1.0, 0.0
    if paint.sum() >= 30:
        yy, xx = np.nonzero(paint)
        ev, vec = np.linalg.eigh(np.cov(np.vstack([xx, yy])))
        elong = float(np.sqrt(max(ev[0], 0) / max(ev[1], 1e-9)))
        upright = float(abs(vec[1, 1]))  # main axis (largest eigenvalue) against the y direction
    return np.array([white.mean(), yellow.mean(), elong, upright])


def bright_part(g):
    w = white_tophat(g, disk(6))  # bright details narrower than ~12 px: paint, reflections (cracks are dark)
    return np.array([w.mean(), (w > 0.1).mean()])


def lines_part(g):
    """Long straight edges (probabilistic Hough on Canny edges): lane lines, kerbs and car outlines are straight,
    cracks wander. Number of lines >= 25 px (up to 10, /10), the longest (/80) and their total length (/320)."""
    lines = probabilistic_hough_line(canny(g, sigma=2), threshold=10, line_length=25, line_gap=3, rng=0)
    lens = [np.hypot(x1 - x0, y1 - y0) for (x0, y0), (x1, y1) in lines]
    return np.array([min(len(lens), 10) / 10, max(lens, default=0) / 80, min(sum(lens), 320) / 320])


# ---------------------------------------------------------------- the kept groups

# name -> function(square, gray, stats) for groups that need only the square and the photo's averages
def gray64(square):
    """v1's input: the square resized to 64 x 64 grayscale."""
    img = Image.fromarray(np.asarray(square, dtype=np.uint8))
    return np.asarray(img.convert("L").resize((64, 64), Image.BILINEAR), dtype=np.float64) / 255


SQUARE_GROUPS = {
    "hog64": lambda sq, g, st: hog_part(gray64(sq), 8, 2),
    "simple64": lambda sq, g, st: simple_measures(gray64(sq), st[0]),
    "hog16b2o9": lambda sq, g, st: hog_part(g, 16, 2),
    "hog20b2o9": lambda sq, g, st: hog_part(g, 20, 2),
    "hog40b1o9": lambda sq, g, st: hog_part(g, 40, 1),
    "hog16b2o12": lambda sq, g, st: hog_part(g, 16, 2, 12),
    "hog20b2o12": lambda sq, g, st: hog_part(g, 20, 2, 12),
    "hog40b1o12": lambda sq, g, st: hog_part(g, 40, 1, 12),
    "simple80": lambda sq, g, st: simple_measures(g, st[0]),
    "lbp8": lambda sq, g, st: lbp_part(g, [(8, 1)]),
    "lbp16": lambda sq, g, st: lbp_part(g, [(16, 2)]),
    "lbp24": lambda sq, g, st: lbp_part(g, [(24, 3)]),
    "lbp_all3": lambda sq, g, st: lbp_part(g, [(8, 1), (16, 2), (24, 3)]),
    "lbp_all3_q": lambda sq, g, st: lbp_part(g, [(8, 1), (16, 2), (24, 3)], quarters=True),
    "lab6": lambda sq, g, st: colour_part(sq, st, "lab", False),
    "lab30": lambda sq, g, st: colour_part(sq, st, "lab", True),
    "hsv20": lambda sq, g, st: colour_part(sq, st, "hsv", True),
    "glcm16": lambda sq, g, st: glcm_part(g, [1]),
    "glcm32": lambda sq, g, st: glcm_part(g, [1, 3]),
    "gabor24": lambda sq, g, st: gabor_part(g),
    "sato": lambda sq, g, st: ridge_part(g, sato, T_SATO),
    "frangi": lambda sq, g, st: ridge_part(g, frangi, T_FRANGI),
    "blackhat": lambda sq, g, st: blackhat_part(g),
    "paint4": lambda sq, g, st: paint_part(sq, st),
    "bright2": lambda sq, g, st: bright_part(g),
    "lines3": lambda sq, g, st: lines_part(g),
}


def neighbour_part(G, stats):
    """For each square: 6 key measures (5 simple + brightness vs photo) minus the mean of its up-to-8 neighbours.
    A crack or pothole stands out from the road around it; lighting or texture that covers the area does not."""
    pm = stats[0]
    K = np.array([np.r_[simple_measures(g, pm), g.mean() - pm] for g in G]).reshape(ROWS, COLS, -1)
    out = []
    for r in range(ROWS):
        for c in range(COLS):
            nb = [K[i, j] for i in range(r - 1, r + 2) for j in range(c - 1, c + 2)
                  if (i, j) != (r, c) and 0 <= i < ROWS and 0 <= j < COLS]
            out.append(K[r, c] - np.mean(nb, axis=0))
    return np.array(out)


def position_part():
    """Row (0 = far), column, and distance from the middle column of each square."""
    r, c = np.divmod(np.arange(ROWS * COLS), COLS)
    return np.c_[r, c, np.abs(c - 3.5)].astype(np.float64)


PHOTO_GROUPS = {"nbr6": neighbour_part, "pos": lambda G, st: position_part()}
COLOUR = {"lab6", "lab30", "hsv20"}

WIDTH = {"hog64": 1764, "simple64": 5, "hog16b2o9": 576, "hog20b2o9": 324, "hog40b1o9": 36,
         "hog16b2o12": 768, "hog20b2o12": 432, "hog40b1o12": 48, "simple80": 5, "lbp8": 10, "lbp16": 18,
         "lbp24": 26, "lbp_all3": 54, "lbp_all3_q": 216, "lab6": 6, "lab30": 30, "hsv20": 20, "glcm16": 16,
         "glcm32": 32, "gabor24": 24, "sato": 4, "frangi": 4, "blackhat": 3, "nbr6": 6, "pos": 3,
         "paint4": 4, "bright2": 2, "lines3": 3}

# Kept by notebook 12b (in this order), 148 numbers per square:
#   hog40b1o9  HOG on the full 80 x 80 square, 40 px cells, 1 x 1 blocks, 9 bins   36
#   simple64   v1's 5 simple measures (on the 64 x 64 resize)                       5
#   lbp_all3   uniform LBP histograms, (P, R) = (8, 1), (16, 2), (24, 3)           54
#   lab30      Lab colour vs the photo's mean: mean, std, 8-bin histograms          30
#   hsv20      saturation and value vs the photo's mean: mean, std, histograms      20
#   pos        row, column, distance from the middle column                         3
# Tried and dropped (no gain >= 0.003 in val macro F1): bigger HOG, 12 bins, simple measures on 80 px, LBP per
# quarter, GLCM, Gabor, Sato/Frangi/black-hat crack filters, neighbour context. Their code stays above so 12b runs.
GROUPS = ["hog40b1o9", "simple64", "lbp_all3", "lab30", "hsv20", "pos"]
N_FEATURES = sum(WIDTH[g] for g in GROUPS)
SLICES = {}  # group name -> its columns in a row
_c = 0
for _g in GROUPS:
    SLICES[_g] = slice(_c, _c + WIDTH[_g])
    _c += WIDTH[_g]


def extract_photo(frame):
    """640 x 400 frame (PIL image or H x W x 3 array) -> (40, N_FEATURES) float32, squares row by row."""
    if any(g in COLOUR for g in GROUPS):
        st = photo_stats(frame)
    else:  # the average colour is slow (Lab of the whole frame) and only the colour groups use it
        st = np.r_[photo_brightness(frame), np.zeros(5)]
    S = squares(frame)
    G = [gray80(q) for q in S]
    cols = []
    for name in GROUPS:
        if name in PHOTO_GROUPS:
            cols.append(PHOTO_GROUPS[name](G, st))
        else:
            f = SQUARE_GROUPS[name]
            cols.append(np.stack([f(q, g, st) for q, g in zip(S, G)]))
    return np.nan_to_num(np.hstack(cols)).astype(np.float32)


# ---------------------------------------------------------------- v1, kept to reproduce old results

N_FEATURES_V1 = 1769  # 1,764 HOG (64 x 64, 8 px cells, 2 x 2 blocks, 9 bins) + 5 simple measures
N_HOG_V1 = 1764


def extract_v1(square, photo_mean=None):
    """v1: one 80 x 80 colour square -> 1,769 numbers (HOG on a 64 x 64 resize + 5 simple measures)."""
    img = square if isinstance(square, Image.Image) else Image.fromarray(np.asarray(square, dtype=np.uint8))
    g = np.asarray(img.convert("L").resize((64, 64), Image.BILINEAR), dtype=np.float64) / 255
    if photo_mean is None:
        photo_mean = g.mean()
    h = hog(g, orientations=9, pixels_per_cell=(8, 8), cells_per_block=(2, 2), feature_vector=True)
    return np.concatenate([h, simple_measures(g, photo_mean)])
