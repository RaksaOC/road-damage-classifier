import numpy as np

from ml import features_v2 as fv2
from ml.predict import N_FEATURES, frame_features


def frames():
    rng = np.random.default_rng(42)
    yield rng.integers(0, 256, (400, 640, 3), dtype=np.uint8)  # noise
    yield np.full((400, 640, 3), 128, dtype=np.uint8)  # flat grey: no edges, no texture
    yield np.zeros((400, 640, 3), dtype=np.uint8)  # black
    road = np.full((400, 640, 3), 120, dtype=np.uint8)
    road[:, 278:282] = 20  # a dark vertical line through column 3, like a longitudinal crack
    yield road


def test_shape_and_no_nan():
    for f in frames():
        X = fv2.extract_photo(f)
        assert X.shape == (40, fv2.N_FEATURES) == (40, 148)
        assert X.dtype == np.float32 and not np.isnan(X).any()


def test_same_frame_same_numbers():
    f = next(frames())
    assert np.array_equal(fv2.extract_photo(f), fv2.extract_photo(f))


def test_groups_fill_the_row_in_order():
    assert sum(fv2.WIDTH[g] for g in fv2.GROUPS) == fv2.N_FEATURES
    assert fv2.SLICES[fv2.GROUPS[0]].start == 0 and fv2.SLICES[fv2.GROUPS[-1]].stop == fv2.N_FEATURES


def test_squares_are_row_by_row():
    f = next(frames())
    S = fv2.squares(f)
    assert S.shape == (40, 80, 80, 3)
    assert np.array_equal(S[9], f[80:160, 80:160])  # square 9 = row 1, column 1


def test_position_columns():
    pos = fv2.extract_photo(next(frames()))[:, fv2.SLICES["pos"]]
    assert pos[0].tolist() == [0, 0, 3.5] and pos[39].tolist() == [4, 7, 3.5] and pos[11].tolist() == [1, 3, 0.5]


def test_colour_is_relative_to_the_photo():
    """A uniformly brighter photo shifts nothing in the colour group: lighting cancels."""
    f = next(frames()).astype(int)
    lab = fv2.SLICES["lab30"]
    a = fv2.extract_photo(np.clip(f, 0, 200).astype(np.uint8))[:, lab]
    b = fv2.extract_photo((np.clip(f, 0, 200) + 40).astype(np.uint8))[:, lab]
    assert np.abs(a[:, :3].mean(0) - b[:, :3].mean(0)).max() < 1.5  # mean L, a, b vs the photo barely move


def test_vertical_line_is_mostly_horizontal_gradient():
    *_, road = frames()
    gx_share, gy_share = fv2.extract_photo(road)[3, fv2.SLICES["simple64"]][2:4]  # square 3 holds the line
    assert gx_share > 0.9 and gy_share < 0.1


def test_frame_features_picks_the_version():
    f = next(frames())
    assert frame_features(f, 1).shape == (40, N_FEATURES[1]) == (40, 1769)
    assert frame_features(f, 2).shape == (40, N_FEATURES[2]) == (40, 148)
