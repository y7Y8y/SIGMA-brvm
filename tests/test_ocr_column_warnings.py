import copy
import json

import pytest

from sigma_documents.ocr_column_warnings import column_warnings, main


def box(i, text, x1, y1, x2, y2):
    return {'index': i, 'text': text, 'polygon_pixels': [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]}


def sample():
    return {'method': 'ocr_une_page_rapidocr_v1', 'original_sha256': 'a' * 64,
            'page': {'page': 1, 'width_pixels': 100, 'height_pixels': 100, 'png_sha256': 'b' * 64},
            'boxes': [box(0, '123456789', 35, 10, 65, 20), box(1, '789', 60, 10, 80, 20),
                      box(2, '30', 5, 50, 20, 60), box(3, '31/12/2021', 30, 30, 70, 40),
                      box(4, '−1 234', 50, 60, 60, 70)]}


def test_flags_crossing_and_overlap_without_splitting():
    r = column_warnings(sample(), 50)
    assert r['crossing_boundary'] == [0]
    assert r['overlapping_numeric_boxes'] == [[0, 1]]
    assert r['numeric_boxes_examined'] == 4
    assert r['qualification'] == 'non_evaluee'
    assert 'observations' not in r


@pytest.mark.parametrize('boundary', [0, 100, -1, float('nan'), float('inf'), True])
def test_invalid_boundary(boundary):
    with pytest.raises(ValueError):
        column_warnings(sample(), boundary)


def test_reject_duplicate_and_bad_coordinates():
    data = sample(); data['boxes'][1]['index'] = 0
    with pytest.raises(ValueError): column_warnings(data, 50)
    data = sample(); data['boxes'][0]['polygon_pixels'][0][0] = float('nan')
    with pytest.raises(ValueError): column_warnings(data, 50)


def test_no_warnings_is_not_validation():
    data = sample(); data['boxes'] = [copy.deepcopy(data['boxes'][2])]
    result = column_warnings(data, 50)
    assert not result['crossing_boundary'] and not result['overlapping_numeric_boxes']
    assert result['qualification'] == 'non_evaluee'


def test_cli(tmp_path, capsys):
    path = tmp_path / 'ocr.json'; path.write_text(json.dumps(sample()))
    assert main([str(path), '--boundary', '50']) == 0
    output = json.loads(capsys.readouterr().out)
    assert len(output['ocr_json_sha256']) == 64
    assert main([str(path), '--boundary', '0']) == 1


def test_overlap_output_is_bounded():
    data = sample()
    data['boxes'] = [box(i, '1', 20, 20, 80, 80) for i in range(150)]
    result = column_warnings(data, 50)
    assert len(result['overlapping_numeric_boxes']) == 10_000
    assert result['overlaps_truncated'] is True
