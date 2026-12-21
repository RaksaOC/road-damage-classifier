import numpy as np

from ml import features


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
        X = features.extract_photo(f)
        assert X.shape == (40, features.N_FEATURES) == (40, 148)
        assert X.dtype == np.float32 and not np.isnan(X).any()


def test_same_frame_same_numbers():
    f = next(frames())
    assert np.array_equal(features.extract_photo(f), features.extract_photo(f))


def test_groups_fill_the_row_in_order():
    assert sum(features.WIDTH[g] for g in features.GROUPS) == features.N_FEATURES
    assert features.SLICES[features.GROUPS[0]].start == 0 and features.SLICES[features.GROUPS[-1]].stop == features.N_FEATURES


def test_squares_are_row_by_row():
    f = next(frames())
    S = features.squares(f)
    assert S.shape == (40, 80, 80, 3)
    assert np.array_equal(S[9], f[80:160, 80:160])  # square 9 = row 1, column 1


def test_position_columns():
    pos = features.extract_photo(next(frames()))[:, features.SLICES["pos"]]
    assert pos[0].tolist() == [0, 0, 3.5] and pos[39].tolist() == [4, 7, 3.5] and pos[11].tolist() == [1, 3, 0.5]


def test_colour_is_relative_to_the_photo():
    """A uniformly brighter photo shifts nothing in the colour group: lighting cancels."""
    f = next(frames()).astype(int)
    lab = features.SLICES["lab30"]
    a = features.extract_photo(np.clip(f, 0, 200).astype(np.uint8))[:, lab]
    b = features.extract_photo((np.clip(f, 0, 200) + 40).astype(np.uint8))[:, lab]
    assert np.abs(a[:, :3].mean(0) - b[:, :3].mean(0)).max() < 1.5  # mean L, a, b vs the photo barely move


def test_vertical_line_is_mostly_horizontal_gradient():
    *_, road = frames()
    gx_share, gy_share = features.extract_photo(road)[3, features.SLICES["simple64"]][2:4]  # square 3 holds the line
    assert gx_share > 0.9 and gy_share < 0.1

