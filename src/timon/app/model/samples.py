"""Finding the reads already sitting in the input folder.

A scan is a starting point for the sample sheet, not an answer: it guesses a
sample name from how the files are laid out, and the user corrects it.
"""

import csv
import gzip
import io
import os
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from ..config import Config

FASTQ_RE = re.compile(r'\.f(ast)?q(\.gz)?$', re.IGNORECASE)
GZIP_MAGIC = b'\x1f\x8b'

# Checking a file is a stat, an open and a few kilobytes inflated: nearly all
# of it waiting on the disk, which on an external drive or a network share is
# most of a scan. Waits overlap in threads; the GIL is not what is held.
SCAN_WORKERS = 8


class Unreadable(Exception):
    """A file that is there and cannot be read as what its name says."""


class BadSheet(ValueError):
    """An imported sample sheet timon cannot take rows from; says why."""


# A sample sheet is a few kilobytes. These only stop a file dropped by
# mistake (a FastQ, a genome) from being read into memory and drawn as rows.
MAX_SHEET_BYTES = 2_000_000
MAX_SHEET_ROWS = 5_000


def read_sheet(data: bytes, columns: list[str]) -> tuple[list[dict], list[str]]:
    """The rows of a sample sheet someone already has, under the pipeline's
    own column names, and the columns of theirs that it does not read.

    Matched by header, case aside, so a sheet written for the pipeline by
    hand or by another tool comes in whatever order its columns are in; a
    column the pipeline does not read is reported rather than refused, and
    one it reads that the sheet lacks is left empty for the user to fill.
    Comma- or tab-separated. Nothing is checked here beyond that: the rows
    go to the table, and the save judges them like any typed in.
    """
    if len(data) > MAX_SHEET_BYTES:
        raise BadSheet("that file is too large to be a sample sheet")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise BadSheet("that file is not a text sample sheet (CSV or TSV)") from None
    first = text.split("\n", 1)[0]
    delimiter = "\t" if "\t" in first and "," not in first else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    header = [name.strip() for name in next(reader, [])]
    if not any(header):
        raise BadSheet("the sample sheet is empty")

    position = {name.lower(): i for i, name in reversed(list(enumerate(header))) if name}
    matched = {c: position[c.lower()] for c in columns if c.lower() in position}
    if not matched:
        raise BadSheet("none of its columns is one this workflow reads: "
                       + ", ".join(columns))

    rows = []
    for record in reader:
        if not any(cell.strip() for cell in record):
            continue
        if len(rows) == MAX_SHEET_ROWS:
            raise BadSheet(f"more than {MAX_SHEET_ROWS} samples in one sheet")
        rows.append({c: record[matched[c]].strip()
                     if c in matched and matched[c] < len(record) else ""
                     for c in columns})
    if not rows:
        raise BadSheet("the sample sheet has a header but no samples")
    known = {c.lower() for c in columns}
    return rows, [name for name in header if name and name.lower() not in known]


def holds_data(path: str) -> bool:
    """Whether a file has anything in it once decompressed.

    Size alone does not say: an empty FastQ gzipped is twenty bytes, and it is
    what a nanopore run leaves in a barcode nothing was read into.
    """
    try:
        # Nothing at all is empty whatever the name says, and costs no open.
        if os.stat(path).st_size == 0:
            if path.endswith(".gz"):
                raise Unreadable("is not gzip-compressed")
            return False
        with open(path, "rb") as handle:
            gzipped = handle.read(2) == GZIP_MAGIC
        if path.endswith(".gz") and not gzipped:
            raise Unreadable("is not gzip-compressed")
        opener = gzip.open if gzipped else open
        with opener(path, "rb") as handle:
            return handle.read(1) != b""
    except (OSError, EOFError) as exc:
        # gzip.BadGzipFile is an OSError; a truncated stream is an EOFError.
        raise Unreadable(f"cannot be read ({exc})") from exc


def files_under(folder: str, name: re.Pattern | None = None):
    """Every file below a folder, at any depth, as a pipeline gathering a
    folder's reads by rglob sees them."""
    for root, _dirs, files in os.walk(folder):
        for f in sorted(files):
            if name is None or name.search(f):
                yield os.path.join(root, f)


def _has_reads(path: str, known: dict | None = None) -> bool:
    # Unreadable is kept: dropped here it would be a sample that silently
    # went missing, kept it is a row the save explains.
    if known is not None and path in known:
        return known[path]
    try:
        answer = holds_data(path)
    except Unreadable:
        answer = True
    if known is not None:
        known[path] = answer
    return answer


def _check_all(paths: list[str], known: dict) -> None:
    """Answer _has_reads for every path at once, into `known`."""
    todo = [p for p in paths if p not in known]
    if len(todo) < 2:
        for p in todo:
            _has_reads(p, known)
        return
    with ThreadPoolExecutor(max_workers=min(SCAN_WORKERS, len(todo))) as pool:
        for p, answer in zip(todo, pool.map(_has_reads, todo)):
            known[p] = answer


def sample_value(paths: list[str], folders_ok: bool,
                 known: dict | None = None) -> str:
    """One sample-sheet value naming every file of a sample.

    Never a wildcard — nf-schema refuses a pattern in a path column. A folder
    stands for the files only when it holds those and no others with reads,
    since a pipeline taking one gathers all of them. What cannot be said as
    one path is handed back as a list, which the save then explains rather
    than a scan quietly dropping a file.

    `paths` are taken to be the sample's reads, as the scan found them, so
    only the *other* files under the folder are looked at, and the first of
    those with reads settles it: a sample sitting beside others in a deep
    tree is answered without walking the tree. `known` carries what the scan
    already learned about each file, so none is opened twice.
    """
    if len(paths) == 1:
        return paths[0]
    folder = os.path.commonpath(paths)
    if folders_ok and os.path.isdir(folder):
        own = set(paths)
        if not any(_has_reads(p, known) for p in files_under(folder, FASTQ_RE)
                   if p not in own):
            return folder
    return ",".join(paths)


# What a sequencer calls a sample, wherever it sits in a file or folder name.
# MinKNOW writes `<flowcell>_pass_barcode07_<run id>_<chunk>.fastq.gz` into
# `barcode07/`, and only the barcode is the sample: the flow cell and the run
# are the same for every file of the run, and are noise in a sheet a person
# reads. Bounded by anything but a letter or digit, since `_` is a separator
# here and not part of a word.
BARCODE_RE = re.compile(r'(?<![A-Za-z0-9])(barcode\d+|unclassified)(?![A-Za-z0-9])',
                        re.IGNORECASE)
CHUNK_RE = re.compile(r'([._-](part\d+|\d+|[Rr][12]))$', re.IGNORECASE)
# The rest of a MinKNOW name, for a run that was not barcoded: flow cell ids
# (FAX12345, PAK…), pass/fail, and the run id's hex digits. Only stripped from
# a name that has a pass/fail or runid field, so a name a person chose is
# never cut up by a guess that it was MinKNOW's.
MINKNOW_FIELD_RE = re.compile(
    r'^([A-Z]{3}\d{3,}|pass|fail|fastq|runid|(?=[0-9a-f]*\d)[0-9a-f]{8,})$', re.IGNORECASE)

# A sample this far under the others is worth a second look before hours of
# compute: a barcode MinKNOW assigned a few misread reads to, a library that
# failed. Bytes on disk, not reads, because counting reads means inflating
# every file and a scan has to stay a stat. A megabyte of gzipped FastQ is in
# the order of a thousand nanopore reads — too little for anything these
# pipelines do — and a tenth of the median is far out of line with the run
# whatever its depth. Said, never acted on: the user may know better.
THIN_BYTES = 1_000_000
THIN_SHARE = 0.1


def name_of_file(stem: str) -> str:
    """The sample a read file belongs to, from its name without extension.

    Only a name MinKNOW wrote (it has a pass, fail or runid field) is cut
    down to its barcode, or to what is left without the run's fields; a name
    a person chose is kept as they wrote it, less the chunk number.
    """
    name = re.sub(r'[._-]+$', '', CHUNK_RE.sub('', stem))
    fields = re.split(r'[._-]+', name)
    if not any(f.lower() in ("pass", "fail", "runid") for f in fields):
        return name
    barcode = BARCODE_RE.search(name)
    if barcode:
        return barcode.group(1).lower()
    kept = [f for f in fields if not MINKNOW_FIELD_RE.match(f)]
    return "_".join(kept) or name


def _origin_label(folder: str) -> str:
    # A folder name as a sample-name prefix: the sheet takes letters, digits
    # and . _ - only.
    return re.sub(r'[^A-Za-z0-9._-]+', '_', os.path.basename(folder)).strip('._-')


class Found:
    """One sample a scan found: its name, its sheet value, its bytes."""

    def __init__(self, name: str, value: str, size: int):
        self.name, self.value, self.size = name, value, size


def scan(folder=None, folders_ok=True) -> list[Found]:
    """
    Every sample under a folder, from FastQ files up to 2 levels deep,
    ignoring those with no reads. A `barcode*` folder is one sample named by
    the folder; loose files are grouped by what is left of their names once
    the chunk number and MinKNOW's run fields are taken off.
    """
    target = folder or Config.IMPORT_FOLDER
    if not os.path.exists(target):
        return []

    root_base = os.path.abspath(target)
    base_level = root_base.count(os.sep)

    # The walk only names files; whether each holds reads is asked of all of
    # them together afterwards, so the slow part overlaps instead of queuing.
    found = []
    for root, dirs, files in os.walk(root_base):
        current_depth = root.count(os.sep) - base_level
        if current_depth >= 2:
            dirs[:] = []
        fastq = [f for f in sorted(files) if FASTQ_RE.search(f)]
        if fastq:
            found.append((root, fastq))

    known: dict[str, bool] = {}
    _check_all([os.path.join(root, f) for root, fastq in found for f in fastq], known)

    # Keyed by where a sample was found as well as its name: two runs of the
    # same kit both have a barcode01, and they are two samples, not one.
    groups = defaultdict(list)
    for root, fastq in found:
        # A folder whose reads are all empty is a barcode nothing was read
        # into, not a sample: it is left out with them.
        current_fastq = [f for f in fastq if known[os.path.join(root, f)]]
        if not current_fastq:
            continue

        folder_name = os.path.basename(root)
        if BARCODE_RE.fullmatch(folder_name):
            key = (os.path.dirname(root), folder_name.lower())
            for f in current_fastq:
                groups[key].append(os.path.join(root, f))
        else:
            for f in current_fastq:
                groups[(root, name_of_file(FASTQ_RE.sub('', f)))].append(
                    os.path.join(root, f))

    # Only a name found in more than one place says where it was found.
    places = defaultdict(set)
    for origin, name in groups:
        places[name].add(origin)
    samples = []
    for (origin, name), paths in groups.items():
        if len(places[name]) > 1 and _origin_label(origin):
            name = f"{_origin_label(origin)}_{name}"
        paths = sorted(paths)
        size = sum(os.path.getsize(p) for p in paths)
        samples.append(Found(name, sample_value(paths, folders_ok, known), size))
    return sorted(samples, key=lambda s: s.name)


def thin(samples: list[Found]) -> dict[str, int]:
    """The samples with too little data to be worth running as they are,
    by name, with their bytes (see THIN_BYTES)."""
    if not samples:
        return {}
    sizes = sorted(s.size for s in samples)
    median = sizes[len(sizes) // 2]
    return {s.name: s.size for s in samples
            if s.size < THIN_BYTES or s.size < THIN_SHARE * median}


def detect_samples_files(folder=None, folders_ok=True):
    """Every sample under a folder, as name → sample-sheet value."""
    return {s.name: s.value for s in scan(folder, folders_ok)}
