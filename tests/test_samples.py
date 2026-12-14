"""Scanning the input folder for reads, and collapsing what is found.

A scan is a suggestion the user then corrects, so what matters here is that
it groups the way a sequencer lays files out — a barcode directory is one
sample, chunked files are one sample — that what it suggests is a value the
pipeline would take, and that it never invents a path that does not resolve.
"""

import os

import pytest

from conftest import write_fastq
from timon.app.model.samples import (Unreadable, detect_samples_files, holds_data,
                                     sample_value)


def make(root, *relative, reads=1):
    for name in relative:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        write_fastq(path, reads)
    return root


# ── what is in a read file ───────────────────────────────────────────────────

def test_a_gzipped_fastq_with_no_reads_is_empty_though_it_has_bytes(tmp_path):
    make(tmp_path, "empty.fastq.gz", reads=0)
    assert (tmp_path / "empty.fastq.gz").stat().st_size > 0
    assert not holds_data(str(tmp_path / "empty.fastq.gz"))


def test_a_fastq_with_a_read_holds_data(tmp_path):
    make(tmp_path, "a.fastq.gz", "b.fastq")
    assert holds_data(str(tmp_path / "a.fastq.gz"))
    assert holds_data(str(tmp_path / "b.fastq"))


def test_a_file_named_gz_that_is_not_gzip_is_unreadable(tmp_path):
    (tmp_path / "a.fastq.gz").write_text("@r\nACGT\n+\nIIII\n")
    with pytest.raises(Unreadable, match="not gzip"):
        holds_data(str(tmp_path / "a.fastq.gz"))


# ── one value for a sample's files ───────────────────────────────────────────

def test_one_file_is_left_alone():
    assert sample_value(["/d/a.fastq.gz"], folders_ok=True) == "/d/a.fastq.gz"


def test_files_alone_in_their_folder_are_named_by_the_folder(tmp_path):
    make(tmp_path, "s/run_01.fastq.gz", "s/run_02.fastq.gz")
    paths = sorted(str(p) for p in (tmp_path / "s").iterdir())
    assert sample_value(paths, folders_ok=True) == str(tmp_path / "s")


def test_a_folder_shared_with_another_sample_does_not_stand_for_one(tmp_path):
    """The pipeline would read the other sample's reads too."""
    make(tmp_path, "s/a_1.fastq.gz", "s/a_2.fastq.gz", "s/b.fastq.gz")
    paths = [str(tmp_path / "s/a_1.fastq.gz"), str(tmp_path / "s/a_2.fastq.gz")]
    assert sample_value(paths, folders_ok=True) == ",".join(paths)


def test_a_pipeline_taking_one_file_is_given_the_list(tmp_path):
    """Which the save then explains: there is no one path to give it."""
    make(tmp_path, "s/run_01.fastq.gz", "s/run_02.fastq.gz")
    paths = sorted(str(p) for p in (tmp_path / "s").iterdir())
    assert sample_value(paths, folders_ok=False) == ",".join(paths)


def test_a_value_is_never_a_wildcard(tmp_path):
    make(tmp_path, "s/run_01.fastq.gz", "s/run_02.fastq.gz", "s/other.fastq.gz")
    paths = [str(tmp_path / "s/run_01.fastq.gz"), str(tmp_path / "s/run_02.fastq.gz")]
    for folders_ok in (True, False):
        assert "*" not in sample_value(paths, folders_ok)


# ── the scan ─────────────────────────────────────────────────────────────────

def test_a_missing_input_folder_is_not_an_error(tmp_path):
    assert detect_samples_files(str(tmp_path / "absent")) == {}


def test_a_barcode_directory_is_one_sample_named_by_its_folder(tmp_path):
    """And by nothing else: the flow cell and the run id are the same for
    every sample of a run, and only clutter the sheet."""
    make(tmp_path, "barcode01/FAX12345_pass_barcode01_a1b2c3d4_0.fastq.gz",
                   "barcode01/FAX12345_pass_barcode01_a1b2c3d4_1.fastq.gz")
    found = detect_samples_files(str(tmp_path))
    assert found == {"barcode01": str(tmp_path / "barcode01")}


def test_loose_minknow_files_are_named_by_their_barcode(tmp_path):
    make(tmp_path, "FAX12345_pass_barcode07_a1b2c3d4_0.fastq.gz",
                   "FAX12345_pass_barcode07_a1b2c3d4_1.fastq.gz",
                   "FAX12345_pass_unclassified_a1b2c3d4_0.fastq.gz")
    assert sorted(detect_samples_files(str(tmp_path))) == ["barcode07", "unclassified"]


def test_a_name_a_person_chose_is_not_cut_down_to_its_barcode(tmp_path):
    make(tmp_path, "soil_barcode12_0.fastq.gz", "soil_barcode12_1.fastq.gz")
    assert list(detect_samples_files(str(tmp_path))) == ["soil_barcode12"]


def test_the_same_barcode_from_two_runs_is_two_samples(tmp_path):
    """Named by the barcode alone they would be merged into one sample."""
    make(tmp_path, "run1/barcode01/a_0.fastq.gz", "run2/barcode01/b_0.fastq.gz",
                   "run2/barcode02/c_0.fastq.gz")
    found = detect_samples_files(str(tmp_path))
    assert sorted(found) == ["barcode02", "run1_barcode01", "run2_barcode01"]
    assert found["run1_barcode01"].endswith("a_0.fastq.gz")


def test_a_barcode_with_only_empty_reads_is_ignored(tmp_path):
    """What MinKNOW leaves for a barcode nothing was read into."""
    make(tmp_path, "barcode01/a_0.fastq.gz")
    make(tmp_path, "barcode02/b_0.fastq.gz", "barcode02/b_1.fastq.gz", reads=0)
    found = detect_samples_files(str(tmp_path))
    assert len(found) == 1
    assert "barcode02" not in " ".join(found.values())


def test_an_empty_chunk_beside_good_ones_does_not_lose_the_sample(tmp_path):
    make(tmp_path, "barcode01/a_0.fastq.gz", "barcode01/a_1.fastq.gz")
    make(tmp_path, "barcode01/a_2.fastq.gz", reads=0)
    (value,) = detect_samples_files(str(tmp_path)).values()
    assert value == str(tmp_path / "barcode01")


def test_an_empty_file_is_not_a_sample(tmp_path):
    make(tmp_path, "lake_A.fastq.gz")
    make(tmp_path, "lake_B.fastq.gz", reads=0)
    assert list(detect_samples_files(str(tmp_path))) == ["lake_A"]


def test_chunked_files_beside_each_other_are_one_sample(tmp_path):
    make(tmp_path, "lake_A_1.fastq.gz", "lake_A_2.fastq.gz")
    found = detect_samples_files(str(tmp_path))
    assert list(found) == ["lake_A"]


def test_separate_samples_stay_separate(tmp_path):
    make(tmp_path, "lake_A.fastq.gz", "lake_B.fastq.gz")
    assert sorted(detect_samples_files(str(tmp_path))) == ["lake_A", "lake_B"]


def test_plain_fastq_is_found_as_well_as_gzipped(tmp_path):
    make(tmp_path, "lake_A.fq", "lake_B.fastq")
    assert sorted(detect_samples_files(str(tmp_path))) == ["lake_A", "lake_B"]


def test_files_that_are_not_reads_are_ignored(tmp_path):
    (tmp_path / "notes.txt").write_text("x")
    (tmp_path / "assembly.fasta").write_text(">c\nACGT\n")
    assert detect_samples_files(str(tmp_path)) == {}


def test_the_scan_does_not_descend_past_a_run_directory(tmp_path):
    """Two levels is a barcode inside a run; deeper is someone else's results."""
    make(tmp_path, "run/barcode01/a.fastq.gz", "run/barcode01/deep/b.fastq.gz")
    values = " ".join(detect_samples_files(str(tmp_path)).values())
    assert "deep" not in values


def test_every_path_the_scan_reports_can_be_opened(tmp_path):
    """A scan that guessed a path wrong would fail validation, not the scan."""
    make(tmp_path, "lake_A.fastq.gz", "barcode01/x_0.fastq.gz", "barcode01/x_1.fastq.gz")
    for value in detect_samples_files(str(tmp_path)).values():
        assert os.path.exists(value)



def test_a_scan_opens_each_read_file_once(tmp_path, monkeypatch):
    """Opening is what makes a scan slow on a big run or a slow drive, and a
    folder standing for a sample used to be checked by opening its files
    again, and every file beside it, once per sample."""
    from timon.app.model import samples
    for s in ("A", "B", "C"):
        make(tmp_path, f"lake_{s}_1.fastq.gz", f"lake_{s}_2.fastq.gz")
    make(tmp_path, "barcode01/x_0.fastq.gz", "barcode01/x_1.fastq.gz")
    opened = []
    real = samples.holds_data
    monkeypatch.setattr(samples, "holds_data", lambda p: opened.append(p) or real(p))
    found = detect_samples_files(str(tmp_path))
    assert sorted(found) == ["barcode01", "lake_A", "lake_B", "lake_C"]
    assert found["barcode01"] == str(tmp_path / "barcode01")
    assert len(opened) == len(set(opened)) == 8

def test_a_sample_far_smaller_than_the_others_is_called_thin(tmp_path, monkeypatch):
    from timon.app.model import samples
    monkeypatch.setattr(samples, "THIN_BYTES", 0)
    make(tmp_path, "barcode01/a.fastq.gz", "barcode02/b.fastq.gz", reads=2000)
    make(tmp_path, "barcode03/c.fastq.gz", reads=1)
    found = samples.scan(str(tmp_path))
    assert list(samples.thin(found)) == ["barcode03"]


def test_a_sample_under_a_megabyte_is_thin_whatever_the_others(tmp_path):
    from timon.app.model import samples
    make(tmp_path, "barcode01/a.fastq.gz", "barcode02/b.fastq.gz")
    assert sorted(samples.thin(samples.scan(str(tmp_path)))) == ["barcode01", "barcode02"]


def test_a_run_of_even_samples_has_none_thin(tmp_path, monkeypatch):
    from timon.app.model import samples
    monkeypatch.setattr(samples, "THIN_BYTES", 0)
    make(tmp_path, "barcode01/a.fastq.gz", "barcode02/b.fastq.gz", reads=50)
    assert samples.thin(samples.scan(str(tmp_path))) == {}


# ── importing a sheet someone already has ────────────────────────────────────

from timon.app.model.samples import BadSheet, MAX_SHEET_BYTES, read_sheet  # noqa: E402

COLUMNS = ["sample_id", "long_reads", "short_reads_1", "short_reads_2"]


def test_a_sheet_is_read_by_its_headers_in_whatever_order_they_come():
    rows, ignored = read_sheet(b"Long_Reads,sample_id\n/r/a.fq,a\n/r/b.fq,b\n", COLUMNS)
    assert rows == [
        {"sample_id": "a", "long_reads": "/r/a.fq", "short_reads_1": "", "short_reads_2": ""},
        {"sample_id": "b", "long_reads": "/r/b.fq", "short_reads_1": "", "short_reads_2": ""}]
    assert ignored == []


def test_a_tab_separated_sheet_and_a_byte_order_mark_are_read_too():
    rows, _ = read_sheet("﻿sample_id\tlong_reads\na\t/r/a.fq\n".encode(), COLUMNS)
    assert rows[0]["sample_id"] == "a" and rows[0]["long_reads"] == "/r/a.fq"


def test_a_column_the_pipeline_does_not_read_is_reported_not_refused():
    rows, ignored = read_sheet(b"sample_id,long_reads,barcode\na,/r/a.fq,07\n\n", COLUMNS)
    assert len(rows) == 1 and ignored == ["barcode"]


@pytest.mark.parametrize("data, says", [
    (b"", "empty"),
    (b"name,reads\nx,y\n", "none of its columns"),
    (b"sample_id,long_reads\n", "no samples"),
    (b"\xff\xfe\x00binary", "not a text sample sheet"),
    (b"x" * (MAX_SHEET_BYTES + 1), "too large"),
])
def test_what_cannot_be_a_sheet_is_refused_with_a_reason(data, says):
    with pytest.raises(BadSheet, match=says):
        read_sheet(data, COLUMNS)
