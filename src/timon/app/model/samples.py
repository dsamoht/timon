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

from ..config import Config

FASTQ_RE = re.compile(r'\.f(ast)?q(\.gz)?$', re.IGNORECASE)
GZIP_MAGIC = b'\x1f\x8b'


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


def _has_reads(path: str) -> bool:
    # Unreadable is kept: dropped here it would be a sample that silently
    # went missing, kept it is a row the save explains.
    try:
        return holds_data(path)
    except Unreadable:
        return True


def sample_value(paths: list[str], folders_ok: bool) -> str:
    """One sample-sheet value naming every file of a sample.

    Never a wildcard — nf-schema refuses a pattern in a path column. A folder
    stands for the files only when it holds those and no others with reads,
    since a pipeline taking one gathers all of them. What cannot be said as
    one path is handed back as a list, which the save then explains rather
    than a scan quietly dropping a file.
    """
    if len(paths) == 1:
        return paths[0]
    folder = os.path.commonpath(paths)
    if folders_ok and os.path.isdir(folder):
        under = {p for p in files_under(folder, FASTQ_RE) if _has_reads(p)}
        if under == set(paths):
            return folder
    return ",".join(paths)


def detect_samples_files(folder=None, folders_ok=True):
    """
    Detects fastq files up to 2 levels deep, ignoring those with no reads.
    Uses folder context for 'barcode*' directories and
    common prefix grouping for others.
    """
    target = folder or Config.IMPORT_FOLDER
    if not os.path.exists(target):
        return {}

    root_base = os.path.abspath(target)
    base_level = root_base.count(os.sep)

    chunk_suffix_pattern = re.compile(r'([._-](part\d+|\d+|[Rr][12]))$', re.IGNORECASE)

    samples_map = defaultdict(list)

    for root, dirs, files in os.walk(root_base):
        current_depth = root.count(os.sep) - base_level
        if current_depth >= 2:
            dirs[:] = []

        # A folder whose reads are all empty is a barcode nothing was read
        # into, not a sample: it is left out with them.
        current_fastq = [f for f in sorted(files)
                         if FASTQ_RE.search(f) and _has_reads(os.path.join(root, f))]
        if not current_fastq:
            continue

        folder_name = os.path.basename(root)

        if folder_name.lower().startswith("barcode"):
            names_only = [FASTQ_RE.sub('', f) for f in current_fastq]
            prefix = os.path.commonprefix(names_only)
            sample_name = re.sub(r'[._-]+$', '', prefix)

            if len(sample_name) < 2:
                sample_name = folder_name

            for f in current_fastq:
                samples_map[sample_name].append(os.path.join(root, f))

        else:
            for f in current_fastq:
                basename = FASTQ_RE.sub('', f)
                sample_identity = chunk_suffix_pattern.sub('', basename)
                sample_name = re.sub(r'[._-]+$', '', sample_identity)
                samples_map[sample_name].append(os.path.join(root, f))

    return {sample: sample_value(sorted(paths), folders_ok)
            for sample, paths in samples_map.items()}
