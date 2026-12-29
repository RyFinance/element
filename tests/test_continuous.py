from itertools import islice

from element import continuous as c


def test_designs_are_distinct_under_lateral_relabeling_and_translation():
    seen = set()
    for name, code, stack in islice(c.designs(), 180):
        assert len(code) == len(stack) <= 16
        assert 1 <= code.count("S") <= len(code) // 3
        assert len(c.acoustic.layers(code, stack)) == len(code) * 2
        for i in range(len(code)):
            shifted = stack[i:] + stack[:i]
            mapping = dict(zip(dict.fromkeys(shifted), "ABC"))
            key = ("".join(mapping[x] for x in shifted), code[i:] + code[:i])
            assert key not in seen
            seen.add(key)


def test_pause_file(tmp_path):
    (tmp_path / "pause").touch()
    assert c.tick(tmp_path) == "paused"
