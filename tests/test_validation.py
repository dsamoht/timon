"""What makes a run configuration and a sample sheet acceptable."""

import pytest

from conftest import write_fastq
from timon.app.config import PIPELINES
from timon.app.model import validation


# ── the run configuration ────────────────────────────────────────────────────

PIPE = {"name": "p", "columns": ["sample_id"], "params": []}


def config_errors(exp_id="run_1", values=None, fields=()):
    return validation.validate_configuration(PIPE, exp_id, values or {}, list(fields))


def test_a_select_whose_database_offers_nothing_is_refused():
    field = {"id": "bracken_length", "label": "Bracken read length", "type": "select",
             "options_from": "bracken_lengths", "enum": []}
    errors = config_errors(values={"bracken_length": "300"}, fields=[field])
    assert errors == ["'Bracken read length': the installed database offers no value for it"]


def test_a_run_identifier_is_required():
    assert "run identifier is required" in config_errors(exp_id="")


def test_a_run_identifier_may_not_carry_path_separators():
    """It becomes a directory name under the input folder."""
    assert config_errors(exp_id="../escape")
    assert config_errors(exp_id="with space")
    assert not config_errors(exp_id="run-1_A")


def test_a_run_identifier_has_to_be_long_enough_to_recognise():
    assert config_errors(exp_id="ab")
    assert config_errors(exp_id="x" * 65)


def test_a_number_outside_its_declared_range_is_refused():
    field = {"id": "q", "label": "min. Q", "type": "number", "step": 1, "min": 0, "max": 60}
    assert config_errors(values={"q": "61"}, fields=[field])
    assert config_errors(values={"q": "-1"}, fields=[field])
    assert not config_errors(values={"q": "9"}, fields=[field])


@pytest.mark.parametrize("raw", ["nan", "inf", "-inf", "1e400", "1e3", "1_000", "abc", "9" * 40,
                                 "0,5", "1,000"])
def test_a_number_that_is_not_plain_decimal_is_refused(raw):
    """NaN compares false against both bounds, so it has to be refused before them."""
    field = {"id": "c", "label": "confidence", "type": "number", "step": "any", "min": 0, "max": 1}
    errors = config_errors(values={"c": raw}, fields=[field])
    assert any("plain number" in e for e in errors), errors


def test_a_number_declared_without_a_floor_still_refuses_a_negative():
    field = {"id": "n", "label": "n", "type": "number", "step": 1, "default": 5}
    assert config_errors(values={"n": "-1"}, fields=[field])


def test_the_range_error_names_both_bounds():
    field = {"id": "q", "label": "min. Q", "type": "number", "step": 1, "min": 0, "max": 60}
    assert "'min. Q' must be between 0 and 60" in config_errors(values={"q": "600"}, fields=[field])


def test_a_whole_number_field_refuses_a_fraction():
    field = {"id": "n", "label": "n", "type": "number", "step": 1, "min": 0}
    assert any("whole number" in e for e in config_errors(values={"n": "1.5"}, fields=[field]))


def test_a_number_with_a_default_is_required():
    field = {"id": "n", "label": "n", "type": "number", "step": 1, "default": 5}
    assert any("required" in e for e in config_errors(values={"n": ""}, fields=[field]))


def test_a_number_the_pipeline_leaves_unset_may_be_left_empty():
    field = {"id": "cpus", "label": "CPUs", "type": "number", "step": 1, "default": None, "min": 1}
    assert not config_errors(values={"cpus": ""}, fields=[field])
    assert not config_errors(values={"cpus": None}, fields=[field])
    # Given, it is judged like any other number.
    assert config_errors(values={"cpus": "0"}, fields=[field])


def test_a_float_field_accepts_a_fraction():
    field = {"id": "c", "label": "confidence", "type": "number", "step": "any",
             "min": 0, "max": 1}
    assert not config_errors(values={"c": "0.05"}, fields=[field])


def test_a_select_only_takes_what_it_declared():
    field = {"id": "mode", "label": "mode", "type": "select", "enum": ["reads", "both"]}
    assert config_errors(values={"mode": "assembly"}, fields=[field])
    assert not config_errors(values={"mode": "both"}, fields=[field])


def test_a_required_text_field_says_so_plainly():
    field = {"id": "model", "label": "Medaka model", "type": "text", "required": True}
    assert "'Medaka model' is required" in config_errors(values={"model": ""}, fields=[field])


def test_a_conditionally_required_field_names_what_asked_for_it():
    field = {"id": "db", "label": "antiSMASH databases", "type": "text",
             "required_when": {"mode": ["both"]}}
    mode = {"id": "mode", "label": "screening mode", "type": "select", "enum": ["reads", "both"]}
    errors = config_errors(values={"mode": "both", "db": ""}, fields=[field, mode])
    assert any("'screening mode' is 'both'" in e for e in errors)
    assert not config_errors(values={"mode": "reads", "db": ""}, fields=[field, mode])


def test_a_missing_database_is_not_a_mistake_in_the_form():
    """Nothing about a database is submitted — timon finds it — so a saved
    configuration can be waiting for an install without being refused."""
    assert not config_errors(values={"kraken_db": ""})


# ── the sample sheet ─────────────────────────────────────────────────────────

def roshab_row(**cells):
    return {"sample_id": "s1", "group": "g", "info": "lake", "date": "2026-01-01",
            "reads": "", **cells}


def magont_row(**cells):
    return {"sample_id": "s1", "group": "g", "assembly_fasta": "", "long_reads": "",
            "short_reads_1": "", "short_reads_2": "", **cells}

def test_an_empty_sheet_is_refused(roshab):
    assert validation.validate_samples([], roshab) == [
        "sample sheet is empty — add at least one sample"]


def test_every_column_is_required_unless_the_pipeline_says_otherwise(roshab):
    """roshab-cli's own schema requires all five, so it declares nothing."""
    assert validation.required_columns(roshab) == roshab["columns"]
    errors = validation.validate_samples(
        [{"sample_id": "s1", "group": "g", "info": "", "date": "2026-01-01",
          "reads": "reads_*.fastq.gz"}], roshab)
    assert "row 1 · 'info' is required" in errors


def test_a_long_read_only_sheet_is_accepted_where_the_pipeline_accepts_one(magont, reads):
    """mag-ont marks the short reads and the assembly optional; so must timon."""
    path = reads("imports/demo/a.fastq.gz")
    assert validation.validate_samples(
        [{"sample_id": "s1", "group": "g", "assembly_fasta": "",
          "long_reads": str(path), "short_reads_1": "", "short_reads_2": ""}],
        magont) == []


def test_a_row_with_neither_reads_nor_an_assembly_is_refused(magont):
    errors = validation.validate_samples(
        [{"sample_id": "s1", "group": "g", "assembly_fasta": "", "long_reads": "",
          "short_reads_1": "", "short_reads_2": ""}], magont)
    assert any("'assembly_fasta' or 'long_reads'" in e for e in errors)


def test_a_missing_read_file_is_refused(roshab):
    errors = validation.validate_samples(
        [{"sample_id": "s1", "group": "g", "info": "lake", "date": "2026-01-01",
          "reads": "/nowhere/reads.fastq.gz"}], roshab)
    assert any("path not found" in e for e in errors)


@pytest.mark.parametrize("value", ["imports/reads_*.fastq.gz", "imports/r?.fq",
                                   "imports/{a,b}.fastq.gz"])
def test_a_wildcard_is_refused(roshab, value):
    """nf-schema expands it into a list and turns the run away: a path column
    is never a file path pattern at either pinned revision."""
    errors = validation.validate_samples([roshab_row(reads=value)], roshab)
    assert any("is a pattern" in e for e in errors)


def test_a_folder_of_reads_is_what_roshab_takes(roshab, reads):
    folder = reads("imports/barcode01/a_0.fastq.gz").parent
    reads("imports/barcode01/a_1.fastq.gz")
    assert validation.validate_samples([roshab_row(reads=str(folder))], roshab) == []


def test_a_folder_is_judged_by_its_reads_at_any_depth(roshab, reads):
    """concatenate_reads.py gathers a folder by rglob."""
    folder = reads("imports/run/pass/barcode01/a_0.fastq.gz").parents[2]
    assert validation.validate_samples([roshab_row(reads=str(folder))], roshab) == []


def test_a_folder_with_no_reads_in_it_is_refused(roshab, workspace):
    (workspace / "imports/notes").mkdir(parents=True)
    (workspace / "imports/notes/readme.txt").write_text("x")
    errors = validation.validate_samples([roshab_row(reads="imports/notes")], roshab)
    assert any("holds no file the pipeline would read" in e for e in errors)


def test_a_folder_of_only_empty_reads_is_refused(roshab, workspace):
    (workspace / "imports/b2").mkdir(parents=True)
    write_fastq(workspace / "imports/b2/a_0.fastq.gz", reads=0)
    errors = validation.validate_samples([roshab_row(reads="imports/b2")], roshab)
    assert any("only empty" in e for e in errors)


def test_an_empty_read_file_is_refused(roshab, workspace):
    (workspace / "imports").mkdir()
    write_fastq(workspace / "imports/a.fastq.gz", reads=0)
    errors = validation.validate_samples([roshab_row(reads="imports/a.fastq.gz")], roshab)
    assert "row 1 · 'reads': 'imports/a.fastq.gz' is empty" in errors


def test_a_file_that_is_not_fastq_is_refused(roshab, workspace):
    (workspace / "imports").mkdir()
    (workspace / "imports/a.fasta").write_text(">c\nACGT\n")
    errors = validation.validate_samples([roshab_row(reads="imports/a.fasta")], roshab)
    assert any("expected a FastQ file" in e for e in errors)


def test_a_file_named_gz_that_is_not_gzip_is_refused(magont, workspace):
    (workspace / "imports").mkdir()
    (workspace / "imports/a.fastq.gz").write_text("@r\nACGT\n+\nIIII\n")
    errors = validation.validate_samples([magont_row(long_reads="imports/a.fastq.gz")], magont)
    assert any("not gzip-compressed" in e for e in errors)


def test_a_path_with_a_space_is_refused(roshab, reads):
    path = reads("imports/my reads/a.fastq.gz")
    errors = validation.validate_samples([roshab_row(reads=str(path))], roshab)
    assert any("no spaces in the path" in e for e in errors)


def test_mag_ont_takes_one_file_and_not_a_folder(magont, reads):
    folder = reads("imports/barcode01/a_0.fastq.gz").parent
    errors = validation.validate_samples([magont_row(long_reads=str(folder))], magont)
    assert any("is a folder" in e for e in errors)


def test_mag_ont_takes_plain_fastq(magont, reads):
    """Gzipped only up to 1.4.0; the schema takes either from 1.5.0."""
    path = reads("imports/a.fastq")
    assert validation.validate_samples([magont_row(long_reads=str(path))], magont) == []


def test_a_list_of_files_is_told_to_be_concatenated(magont, reads):
    a, b = reads("imports/a_0.fastq.gz"), reads("imports/a_1.fastq.gz")
    errors = validation.validate_samples([magont_row(long_reads=f"{a},{b}")], magont)
    assert any("concatenate them into one file first" in e for e in errors)


def test_short_reads_come_in_pairs(magont, reads):
    r1 = reads("imports/s_R1.fastq.gz")
    errors = validation.validate_samples(
        [magont_row(long_reads=str(reads("imports/a.fastq.gz")), short_reads_1=str(r1))], magont)
    assert any("go together" in e for e in errors)


def test_an_assembly_has_to_be_fasta(magont, reads):
    path = reads("imports/a.fastq.gz")
    errors = validation.validate_samples([magont_row(assembly_fasta=str(path))], magont)
    assert any("one FASTA file" in e for e in errors)


def test_mag_ont_takes_the_sample_names_its_own_schema_takes(magont, reads):
    """'^\\S+$' there — stricter would refuse a sheet the pipeline accepts."""
    path = reads("imports/a.fastq.gz")
    assert validation.validate_samples(
        [magont_row(sample_id="_lake.A", long_reads=str(path))], magont) == []


def test_a_label_with_a_space_is_refused(roshab, reads):
    path = reads("imports/a.fastq.gz")
    errors = validation.validate_samples(
        [roshab_row(info="lake shore", reads=str(path))], roshab)
    assert any("'info'" in e and "no spaces" in e for e in errors)


def test_a_date_column_wants_an_unambiguous_date(roshab, reads):
    path = reads("imports/a.fastq.gz")
    row = {"sample_id": "s1", "group": "g", "info": "lake", "reads": str(path)}
    assert any("YYYY-MM-DD" in e
               for e in validation.validate_samples([{**row, "date": "01/02/2026"}], roshab))
    assert validation.validate_samples([{**row, "date": "2026-02-01"}], roshab) == []


def test_duplicate_sample_ids_are_refused(roshab, reads):
    path = reads("imports/a.fastq.gz")
    row = {"sample_id": "s1", "group": "g", "info": "lake", "date": "2026-01-01",
           "reads": str(path)}
    errors = validation.validate_samples([row, dict(row)], roshab)
    assert "duplicate sample_id: 's1'" in errors


def test_a_sample_id_may_not_carry_a_path_separator(roshab, reads):
    path = reads("imports/a.fastq.gz")
    errors = validation.validate_samples(
        [{"sample_id": "a/b", "group": "g", "info": "lake", "date": "2026-01-01",
          "reads": str(path)}], roshab)
    assert any("sample_id" in e for e in errors)


@pytest.mark.parametrize("sample_id", [".hidden", "-flag", "_private"])
def test_a_sample_id_must_start_with_a_letter_or_a_digit(roshab, reads, sample_id):
    """roshab-cli refuses these itself, after the run has started."""
    path = reads("imports/a.fastq.gz")
    errors = validation.validate_samples(
        [{"sample_id": sample_id, "group": "g", "info": "lake", "date": "2026-01-01",
          "reads": str(path)}], roshab)
    assert any("starting with a letter or digit" in e for e in errors)


def test_a_sample_id_may_still_carry_dots_hyphens_and_underscores_after_that(roshab, reads):
    path = reads("imports/a.fastq.gz")
    assert validation.validate_samples(
        [{"sample_id": "lake_A-2.1", "group": "g", "info": "lake", "date": "2026-01-01",
          "reads": str(path)}], roshab) == []


# ── across rows: what the pipelines check before their first task ───────────
#
# Asked of sheet_errors directly: these are about how rows sit together, and
# read nothing from disk, so the paths need not exist.

def group_errors(rows, pipe, values=None):
    return validation.sheet_errors(rows, pipe, values)


def test_mag_ont_refuses_one_read_file_for_two_samples_of_a_group(magont):
    rows = [magont_row(sample_id="a", long_reads="/r/x.fastq.gz"),
            magont_row(sample_id="b", long_reads="/r/./x.fastq.gz")]
    [error] = group_errors(rows, magont)
    assert error.startswith("group 'g' · read file")
    assert "a, b" in error


def test_a_file_claimed_as_long_and_as_short_reads_is_still_one_file(magont):
    rows = [magont_row(sample_id="a", long_reads="/r/x.fastq.gz"),
            magont_row(sample_id="b", long_reads="/r/y.fastq.gz",
                       short_reads_1="/r/x.fastq.gz", short_reads_2="/r/z.fastq.gz")]
    assert any("read file '/r/x.fastq.gz'" in e for e in group_errors(rows, magont))


def test_mag_ont_lets_two_groups_read_the_same_file(magont):
    """Its own check is per group, and refusing more locks the user out."""
    rows = [magont_row(sample_id="a", group="g1", long_reads="/r/x.fastq.gz"),
            magont_row(sample_id="b", group="g2", long_reads="/r/x.fastq.gz")]
    assert group_errors(rows, magont) == []


def test_mapping_everything_against_everything_reads_each_file_once(magont):
    """Under `all` every sample is mapped against every assembly, so one file
    under two sample ids is the same coverage counted twice (validateRun)."""
    rows = [magont_row(sample_id="a", group="g1", long_reads="/r/x.fastq.gz"),
            magont_row(sample_id="b", group="g2", long_reads="/r/x.fastq.gz")]
    [error] = group_errors(rows, magont, {"binning_map_mode": "all"})
    assert error.startswith("sample sheet · read file '/r/x.fastq.gz' is given to more than one sample")


def test_a_group_has_one_assembly(magont):
    rows = [magont_row(sample_id="a", assembly_fasta="/a/1.fa", long_reads="/r/a.fastq.gz"),
            magont_row(sample_id="b", assembly_fasta="/a/2.fa", long_reads="/r/b.fastq.gz")]
    assert any("more than one 'assembly_fasta'" in e for e in group_errors(rows, magont))


def test_a_group_assembly_is_given_on_every_row_of_it(magont):
    rows = [magont_row(sample_id="a", assembly_fasta="/a/1.fa", long_reads="/r/a.fastq.gz"),
            magont_row(sample_id="b", long_reads="/r/b.fastq.gz")]
    [error] = group_errors(rows, magont)
    assert "missing for b" in error


def test_a_shared_assembly_is_fine(magont):
    rows = [magont_row(sample_id="a", assembly_fasta="/a/1.fa", long_reads="/r/a.fastq.gz"),
            magont_row(sample_id="b", assembly_fasta="/a/1.fa", long_reads="/r/b.fastq.gz")]
    assert group_errors(rows, magont) == []


def test_an_assembly_needs_reads_to_bin_it_with(magont):
    [error] = group_errors([magont_row(assembly_fasta="/a/1.fa")], magont)
    assert "has 'assembly_fasta' but no" in error
    assert group_errors([magont_row(assembly_fasta="/a/1.fa", short_reads_1="/r/1.fastq.gz",
                                    short_reads_2="/r/2.fastq.gz")], magont) == []


def test_a_group_is_not_mapped_with_two_read_types(magont):
    rows = [magont_row(sample_id="a", assembly_fasta="/a/1.fa", long_reads="/r/a.fastq.gz"),
            magont_row(sample_id="b", assembly_fasta="/a/1.fa",
                       short_reads_1="/r/b1.fastq.gz", short_reads_2="/r/b2.fastq.gz")]
    [error] = group_errors(rows, magont)
    assert "mixes long reads only and paired-end reads" in error


def test_a_group_with_paired_end_reads_wants_them_from_every_sample_with_long_reads(magont):
    """From mag-ont 1.5.0 such a group maps its paired-end reads alone, so a
    sample with long reads and no pair would add no coverage — even beside a
    sample that has both."""
    rows = [magont_row(sample_id="a", long_reads="/r/a.fastq.gz"),
            magont_row(sample_id="b", long_reads="/r/b.fastq.gz",
                       short_reads_1="/r/b1.fastq.gz", short_reads_2="/r/b2.fastq.gz")]
    [error] = group_errors(rows, magont)
    assert "long reads only: a; paired-end reads: b" in error


def test_a_sample_with_both_read_types_sits_with_paired_end_reads(magont):
    rows = [magont_row(sample_id="a", short_reads_1="/r/a1.fastq.gz", short_reads_2="/r/a2.fastq.gz"),
            magont_row(sample_id="b", long_reads="/r/b.fastq.gz",
                       short_reads_1="/r/b1.fastq.gz", short_reads_2="/r/b2.fastq.gz")]
    assert group_errors(rows, magont) == []


def test_mapping_everything_against_everything_takes_one_read_type_for_the_run(magont):
    rows = [magont_row(sample_id="a", group="g1", long_reads="/r/a.fastq.gz"),
            magont_row(sample_id="b", group="g2", long_reads="/r/b.fastq.gz",
                       short_reads_1="/r/b1.fastq.gz", short_reads_2="/r/b2.fastq.gz")]
    assert group_errors(rows, magont) == []
    [error] = group_errors(rows, magont, {"binning_map_mode": "all"})
    assert error.startswith("sample sheet · mixes ")
    assert "long reads: g1" in error and "paired-end reads: g2" in error
    # A run that stops after QC maps nothing, whatever the mode says.
    assert group_errors(rows, magont, {"binning_map_mode": "all", "only_qc": True}) == []


def test_isolate_wf_refuses_one_read_file_for_two_isolates():
    pipe = PIPELINES["isolate-wf"]
    rows = [{"sample_id": "a", "long_reads": "/r/x.fastq"},
            {"sample_id": "b", "long_reads": "/r/x.fastq"}]
    [error] = group_errors(rows, pipe)
    assert "read file '/r/x.fastq' is given to more than one sample: a, b" in error


def test_the_rules_across_rows_are_part_of_the_save(magont, reads):
    path = str(reads("imports/a.fastq.gz"))
    rows = [magont_row(sample_id="a", long_reads=path), magont_row(sample_id="b", long_reads=path)]
    assert any("read file" in e for e in validation.validate_samples(rows, magont))


# ── how nf-schema reads a cell ───────────────────────────────────────────────

@pytest.mark.parametrize("value, read_as", [
    ("45", "integer"), ("-3", "integer"), ("0", "integer"),
    ("007", "string"), ("-012", "string"),          # org.json refuses a leading zero
    ("1.5", "number"), ("1e5", "number"), ("-0", "number"), ("1.", "number"), ("2.5f", "number"),
    ("TRUE", "boolean"), ("false", "boolean"), ("Null", "null"),
    ("g45", "string"), ("45a", "string"), ("1.2.3", "string"), (".5", "string"),
    ("+5", "string"), ("1e", "string"), ("NaN", "string"), ("-Infinity", "string"),
    ("2026-01-01", "string"), ("/r/45.fastq.gz", "string"),
])
def test_a_cell_is_read_as_nf_schema_reads_it(value, read_as):
    assert validation.cell_type(value) == read_as


def test_mag_ont_refuses_a_group_that_is_a_number(magont, reads):
    """What a run of it said, once nextflow had already pulled the pipeline."""
    path = str(reads("imports/a.fastq.gz"))
    errors = validation.validate_samples([magont_row(group="45", long_reads=path)], magont)
    assert errors == ["row 1 · 'group': '45' is read by the pipeline as a number, and this "
                      "column takes text — expected a name with no spaces that is not a "
                      "number, true, false or null"]
    assert validation.validate_samples([magont_row(group="g45", long_reads=path)], magont) == []


def test_isolate_wf_refuses_a_sample_id_that_is_true():
    rule = PIPELINES["isolate-wf"]["column_rules"]["sample_id"]
    assert "true or false" in validation._cell_errors("true", rule)[0]


def test_roshab_takes_a_whole_number_where_its_schema_does(roshab, reads):
    path = str(reads("imports/a.fastq.gz"))
    assert validation.validate_samples(
        [roshab_row(sample_id="45", group="2", reads=path)], roshab) == []
    errors = validation.validate_samples([roshab_row(group="2.5", reads=path)], roshab)
    assert any("read by the pipeline as a number" in e for e in errors)
