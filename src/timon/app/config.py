import os
import secrets

class Config:
    SECRET_KEY    = os.getenv("TIMON_SECRET_KEY") or secrets.token_hex(32)
    IMPORT_FOLDER = os.getenv("INPUT_DIR",  "imports")
    # Where runs write, which is deliberately not where the reads are: a
    # folder called "imports" holding the results of an analysis is a folder
    # nobody can read the layout of. Everything of timon's own that a run
    # needs and nobody asked for — nextflow's work directory, the resource
    # ceiling, the sample sheet — goes in here under a leading dot, so what
    # the results view walks is the runs themselves.
    OUTPUT_FOLDER = os.getenv("OUTPUT_DIR", "timon_results")
    # Container engine Nextflow provisions tasks with. timon supports docker,
    # singularity, apptainer and conda (model.nextflow.CONTAINER_BINARIES), and
    # every pipeline declares which of those it supports; see "profiles" below.
    PROFILE       = os.getenv("TIMON_PROFILE", "docker")
    # Where timon itself is published. The version in the page links into it,
    # so a user can read what the build they are running is — declared here
    # rather than in the template, because it is the same fact pyproject's
    # Homepage states and neither half should be guessing it.
    REPO_URL      = "https://github.com/dsamoht/timon"

# ── reference databases ──────────────────────────────────────────────────────
#
# Every database a pipeline reads is timon's to find: timon.paths.REFERENCE_DATA
# says where each one is (db_root(), unless its environment variable names a
# copy elsewhere), and a pipeline entry only lists which it reads under
# "reference_data". Nothing is asked for in the form — one database, one place,
# whichever pipeline reads it.
#
# A database timon cannot find is the commonest thing between a fresh install
# and a first run, and the fix is always the same act: fetch a large file and
# leave it where timon looks. So where each one can be got is declared here,
# and model/downloads.py is the one place that carries a download out.
#
# Keyed by the database, a key of timon.paths.REFERENCE_DATA. A database with
# no entry is still reported missing; it is simply not something the button can
# fetch.
#
#   label        what the page calls the download
#   size         how large it is. Someone deciding whether to start one at all
#                is deciding on this number, so it is written by hand from the
#                publisher's own page — a HEAD request would report it only
#                after the user had committed to asking
#   url          what is fetched, over https
#   archive      True for a `.tar.gz` unpacked once it has landed; False for a
#                file that is used exactly as it arrives
#   install_as   the name it takes under timon.paths.db_root(). It *must* be
#                one of the names paths.py looks for, or the download would
#                land somewhere timon never looks (tests/test_config.py)
#   description  one line: what is in it and what it is enough for
#   md5          the MD5 the publisher gives for the file at ``url``, checked
#                as it arrives; a file that does not match is never unpacked
#                or installed. Required, and None only where the publisher
#                replaces the file in place (``latest``), so that leaving it
#                out is a decision someone wrote down rather than a gap.
#                MD5 is what the publishers offer; TLS is what keeps a third
#                party out, and this is what catches a damaged or swapped file
#
# Optional, and only where the publisher offers the same database in more than
# one build:
#
#   variants     the builds, each its own source. A variant carries "id" and
#                whatever it changes — url, size, install_as, label, note — and
#                inherits the rest from the entry around it, so what the builds
#                share is written once. The page offers them as a choice and
#                sends back an id; ``default`` names the one chosen for a user
#                who expresses no preference, and the bundle button fetches
#                that one
#   default      the id of that default variant
#
# A database published one way declares neither, and is its own single variant
# — model/downloads.py normalises both shapes to the same thing, so nothing
# past it has two to reason about.
DB_SOURCES = {
    # As published at https://benlangmead.github.io/aws-indexes/k2. Dated
    # builds: the date is part of the URL and of the name each is installed
    # under, so a newer index is a new variant beside these rather than a
    # silent change. Sizes in GiB, as the publisher's page gives them; both
    # variants are kept on the same date, since which of the two someone
    # picked should not also decide how current their index is.
    "kraken_db": {
        "label": "Kraken2 PlusPF",
        "archive": True,
        "description": "Archaea, bacteria, viruses, plasmids, human, protozoa, fungi.",
        # Two builds of the same collection, from the same date. The cap is
        # how much memory Kraken2 needs to hold the index while it classifies,
        # so this is a choice about the machine and not about the analysis: a
        # laptop with 8 GB cannot run the larger one at all, and the smaller
        # one is more heavily hashed, so it classifies a little less. Which
        # was installed is not recorded anywhere and no run reads it — both
        # land under a name paths.py looks for, and a Kraken2 index is a
        # Kraken2 index to the pipeline.
        "default": "16GB",
        "variants": [
            {
                "id": "16GB",
                "label": "Kraken2 PlusPF-16",
                "size": "11.1 GB",
                "url": "https://genome-idx.s3.amazonaws.com/kraken/k2_pluspf_16_GB_20260626.tar.gz",
                "install_as": "k2_pluspf_16_GB_20260626",
                # From pluspf_16_GB_20260626/pluspf_16_GB.md5, beside the tarball.
                "md5": "da469f587c8404e686bf1248e130f8da",
                "note": "needs 16 GB of RAM",
            },
            {
                "id": "8GB",
                "label": "Kraken2 PlusPF-8",
                "size": "5.5 GB",
                "url": "https://genome-idx.s3.amazonaws.com/kraken/k2_pluspf_08_GB_20260626.tar.gz",
                "install_as": "k2_pluspf_08_GB_20260626",
                # From pluspf_08_GB_20260626/pluspf_08_GB.md5, beside the tarball.
                "md5": "79a153b99f045bc2ae95e6d57c17a02d",
                "note": "needs 8 GB of RAM, slightly less sensitive",
            },
        ],
    },
    # One package, and the project publishes it as "latest" rather than per
    # release: GTDB-Tk checks the data version it is given at startup, so the
    # pipeline's own image decides what it will accept.
    "gtdbtk_db": {
        "label": "GTDB-Tk reference data",
        "size": "~100 GB",
        "url": "https://data.ace.uq.edu.au/public/gtdb/data/releases/latest/"
               "auxillary_files/gtdbtk_package/full_package/gtdbtk_data.tar.gz",
        "archive": True,
        "install_as": "gtdbtk_data",
        # "latest" is replaced in place at every GTDB release, so no checksum
        # written here could stay true; it rests on TLS alone.
        "md5": None,
        "description": "Full package; needs twice the space while unpacking.",
    },
    # timon's own: 220 dereplicated cyanobacterial genomes, published on
    # Zenodo under a record that names this exact set, so the URL is as fixed
    # as a dated Kraken2 build. The tarball wraps them in one directory, which
    # is unwrapped on install — CoverM is handed the directory and names each
    # genome after its file, so what it reads is the .fna files themselves.
    "genomes_db": {
        "label": "cyanobacterial genome set",
        "size": "278 MB",
        "url": "https://zenodo.org/records/19522349/files/"
               "cyanobacteriota_ncbi_dRep_n220.tar.gz",
        "archive": True,
        "install_as": "cyanobacteriota_ncbi_dRep_n220",
        # As Zenodo's record API states it for this file.
        "md5": "4c4f709c2643c62456dba170d2360a7c",
        "description": "220 dereplicated cyanobacterial genomes.",
    },
    # The geNomad authors' own Zenodo record (DOI 10.5281/zenodo.14886553),
    # the same file `genomad download-database` fetches from their NERSC
    # mirror, byte for byte. v1.9 because that is what geNomad 1.13 — the
    # version isolate-wf 0.2.0 runs — asks for in the authors' releases.txt.
    # A versioned record, so the checksum stays true. The tarball wraps one
    # genomad_db/ directory, which is unwrapped on install.
    # Not a file anyone publishes: antiSMASH fetches its databases itself,
    # with `download-antismash-databases`, and prepares them for the version
    # that will read them. So it is built the way the pipeline's own
    # installer builds it (modules/local/antismash/download at roshab-cli
    # v0.1.0) — that command, in the very image the pipeline's antiSMASH
    # step runs — with the container engine runs use, and lands complete or
    # not at all like every download. Nothing to checksum: what arrives is
    # whatever antiSMASH's downloader fetches and checks for itself.
    "antismash_db": {
        "label": "antiSMASH databases",
        # antiSMASH says no figure for it, and it grows with each release.
        "size": "several GB",
        "image": "quay.io/nf-core/antismash:8.0.1--pyhdfd78af_0",
        "command": ["download-antismash-databases", "--database-dir", "{out}"],
        "install_as": "antismash_db_8.0.1",
        "md5": None,
        "description": "Built by antiSMASH 8.0.1 in its own container; fetched from antiSMASH's servers.",
    },
    "genomad_db": {
        "label": "geNomad database v1.9",
        "size": "842 MB",
        "url": "https://zenodo.org/records/14886553/files/genomad_db_v1.9.tar.gz",
        "archive": True,
        "install_as": "genomad_db_v1.9",
        # As Zenodo's record API states it for this file.
        "md5": "67244b528bb8bed464d1ca147136d33e",
        "description": "1.4 GB once unpacked.",
    },
}

# What the **install databases** button fetches: installed once on a machine
# and read by every run after. A run that reads one of them cannot start until
# it is there, so the button is the first thing a fresh install offers and is
# frozen once there is nothing left for it to do.
#
# GTDB-Tk is deliberately not in it. At ~100 GB it would make every install
# pay for a step only mag-ont's bin classification takes, and a run that skips that step
# never reads it; it is offered on its own, and only to a run that needs it.
DATABASE_BUNDLE = ["kraken_db", "genomes_db"]

# ── linked pipelines ─────────────────────────────────────────────────────────
#
# Each entry links a Nextflow pipeline to timon. Required keys:
#
#   name, description, icon   what the workflow card shows
#   pipeline                  GitHub "owner/repo", passed to `nextflow run`
#   revision                  the release tag the run is pinned to — a tag, never
#                             a branch or a bare commit, so what a run used has a
#                             name upstream (tests/test_config.py holds that).
#                             None refuses to run (see model.nextflow.build_command)
#   profiles                  container engines the pipeline supports, of those
#                             timon does (model.nextflow.CONTAINER_BINARIES): a
#                             pipeline declaring more is listed with the
#                             intersection, and a profile absent here is refused
#   columns, file_column      sample-sheet columns, and which one holds reads
#   reference_data            the databases the pipeline reads, by the keys of
#                             timon.paths.REFERENCE_DATA, each passed under its
#                             flag in model.nextflow.REFERENCE_FLAGS. Never
#                             asked for: timon knows where they are, and a run
#                             that reads a missing one cannot start. So they
#                             are never declared in "params" either — that
#                             would be a second source
#   params                    the run-configuration form
#
# "params" is written by hand, and is a *selection*: a pipeline accepts far
# more than a user should have to look at, and everything left out simply
# keeps the pipeline's own default. Add a parameter here when a run actually
# turns on it. Each entry is:
#
#   id            the Nextflow parameter, passed as --<id>. Required.
#   type          "bool" | "number" | "text" | "select"   (default: text)
#   label         what the form shows; defaults to the id
#   default       must match the pipeline's own default at the pinned
#                 revision, or the form will lie about what a run does.
#                 None, for a number, is a pipeline that sets no value of its
#                 own: the field may be left empty and nothing is passed
#   description   one line under the field
#   help_text     the part that actually decides a value; disclosed on demand
#   min/max/step  numbers only. step "any" means the value is a float, not an
#                 integer, and is cast as one (see model.params.coerce)
#   enum          selects only: the whole set of accepted values
#   options_from  selects only, instead of enum: the options are what an
#                 installed database holds, read by the reader of that name in
#                 timon.paths.DATABASE_OPTIONS. Until the database can be
#                 looked into, the default is the only option
#   placeholder   text fields only: hint shown while the field is empty
#   path          text fields only: the value is a filesystem path, so the
#                 field gets the same browse button the sample sheet's path
#                 columns have. "dir" picks a folder, "file" picks a file,
#                 "any" takes either — a database shipped as a directory or
#                 as a tarball
#   required      refuse to save the configuration without a value
#   required_when {other param id: [values]} — required only while that other
#                 parameter holds one of those values (a checkbox is True)
#   active_when   {other param id: [values]} — part of the run only while
#                 *every* one of those parameters holds one of the listed
#                 values. Anything else drops out of the form, out of
#                 validation and off the command line: a QC threshold under
#                 "skip QC", the assembly options of a route this mode does
#                 not take. Conditions chain — a parameter whose controller
#                 has itself dropped out goes with it
#   group         section heading; blurbs come from "param_groups" below
#
# Optional keys:
#
#   required_columns  sample-sheet columns that must be filled on every row.
#                     Defaults to *all* of "columns". Declared only where the
#                     pipeline's own assets/schema_input.json asks for less:
#                     a column timon insists on that the pipeline treats as
#                     optional locks the user out of a sheet the pipeline
#                     would have accepted — a nanopore run with no short reads
#                     beside it, say
#   one_of_columns    groups of columns of which at least one must be filled on
#                     each row, for a schema's "anyOf" — a row needing either
#                     reads to assemble or an assembly already made
#   paired_columns    groups of columns filled all together or not at all, for
#                     a schema's "dependentRequired" — paired short reads
#   column_rules      {column: rule}, what one cell accepts, copied from the
#                     pipeline's own assets/schema_input.json at the pinned
#                     revision — a sheet timon saved and the pipeline then
#                     turned away is an error reported hours too late, and
#                     one timon refused that the pipeline would have taken
#                     locks the user out. A rule has any of:
#                       pattern   regex the whole value must match: the schema's
#                       accepts   what a good value is, said to the user when
#                                 one is turned away
#                       path      "file" | "dir" | "any" — the value names one on
#                                 disk (format file-path / directory-path /
#                                 path). Never a wildcard or a list: nf-schema
#                                 refuses a pattern for all three
#                       name      regex the *files* that count must match. A
#                                 folder is judged by the files under it,
#                                 at any depth, which is how a pipeline that
#                                 takes one gathers its reads
#                       type      the schema's own "type" — the JSON types a cell
#                                 may be read as. nf-schema reads every cell
#                                 as JSON would (validation.cell_type), so a
#                                 group of 45 is a number, and a column that
#                                 takes only "string" turns it away
#                       nonempty  the file — or one under the folder — holds
#                                 data. An empty FastQ is a sample the run will
#                                 fail on far from where the mistake was
#                     A column without one is only checked for being filled,
#                     and the file_column for existing
#   sheet_rules       the checks the pipeline makes across rows, copied from its
#                     own initialisation code at the pinned revision — where
#                     they stop a run only once nextflow has pulled it. Each is
#                     {"rule": ..., and its keys}, carried out by
#                     validation.sheet_errors:
#                       unique    no value of "columns" given to two samples,
#                                 pooled across them; "files" compares them
#                                 as paths, "what" names one in the error
#                       same      every row gives "column" one value, or none
#                       needs     where "column" is given, one of "any_of" is
#                       one_kind  "kinds" ({name, filled, empty}) do not mix:
#                                 each row is the first kind it is, or with
#                                 "per" each group of rows the first kind any
#                                 of them is
#                     and optionally "within" (a column: checked per value of
#                     it, as a pipeline checks per group), "when" (an
#                     active_when: only for runs under those parameters) and
#                     "why" (said with the error). Sample ids are always
#                     unique, which every linked pipeline asks for
#   param_groups     {group: blurb} for the section headings used by "params"
#   db_optional_when  {db key: [flags]} — a database under "reference_data"
#                     that is only read while none of those flags is set: not
#                     passed, and not missing, for a run that skips its step
#   db_active_when    {db key: active_when} — the same, for a step a run has to
#                     ask for: the database is read only while that condition
#                     holds, as a parameter's "active_when" would
#   db_steps          {db key: step} — the step(s) of this pipeline that read
#                     it, a few words for the databases card. Per pipeline,
#                     because the same GTDB-Tk copy classifies bins in one and
#                     isolates in another
#   test_profile      the pipeline's own smoke-test profile, launched as
#                     `-profile <test_profile>,<engine>` by the quick test
#                     button. Declared only for a pipeline whose test profile
#                     fetches its own reads and its own databases: timon hands
#                     it no sample sheet, no parameters and no database, so a
#                     profile expecting any of them would fail at once. A
#                     pipeline without this key is offered no quick test
#   selectable        False leaves a declared pipeline out of the workflow
#                     picker, and refuses a switch to it. For one written down
#                     before it can be run — the entry stays, so nothing has to
#                     be reconstructed when it can

# The cell rules more than one linked schema uses.
_TEXT      = {"pattern": r"^\S+$", "type": ["string"],
              "accepts": "a name with no spaces that is not a number, true, false or null"}
_FASTQ     = {"pattern": r"^\S+\.f(ast)?q(\.gz)?$", "path": "file", "nonempty": True, "type": ["string"],
              "accepts": "one FastQ file (.fastq or .fq, optionally gzipped), with no "
                         "spaces in the path"}

# roshab-cli's labels take a whole number as well ("type": ["string",
# "integer"]), which a decimal or true/false still is not.
_ROSHAB_LABEL = {"pattern": r"^\S+$", "type": ["string", "integer"],
                 "accepts": "a value with no spaces that is not a decimal number, "
                            "true, false or null"}

PIPELINES = {
    "roshab-cli": {
        "name": "roshab-cli",
        "description": "Taxonomic classification and assessment of cyanotoxin biosynthesis potential from nanopore reads",
        "icon": "img/bloom_orig.png",
        "pipeline": "dsamoht/roshab-cli",
        # Bumping it is a timon release, and the defaults below have to be
        # rechecked against that tag's nextflow_schema.json. v0.2.0 changed no
        # parameter and no sample-sheet column of v0.1.0's; v0.2.1 changed only
        # kraken_confidence's default, to 0.02, and the MultiQC section title.
        "revision": "v0.2.1",
        "profiles": ["docker", "singularity", "apptainer"],
        # conf/test.config at this revision names its own sample sheet and
        # every database it reads — the viral Kraken2 index by URL, the CoverM
        # genomes and the gene database from the pipeline itself — so
        # the quick test needs nothing from the form. It checks the install
        # rather than a configuration, and what it downloads is the same
        # 569 MB index the roshab-cli example run asks the user for.
        "test_profile": "test",
        "file_column": "reads",
        # Found by timon and installed by the install databases button — see
        # timon.paths.REFERENCE_DATA. Not the gene database:
        # from v0.1.0 the pipeline ships its own (assets/cyanotoxin_genes_
        # mibig-4.0_two-class_v2.faa), whose sixth header field tells toxin
        # genes from the rest, and the reports are written against that panel.
        "reference_data": ["kraken_db", "genomes_db", "antismash_db"],
        # Only the contig route runs antiSMASH; `reads` never assembles.
        "db_active_when": {"antismash_db": {"mode": ["assembly", "both"]}},
        "db_steps": {"kraken_db": "Kraken2/Bracken read classification",
                     "genomes_db": "CoverM genome abundance",
                     "antismash_db": "antiSMASH BGC detection, on the assembly routes"},
        # Matches assets/schema_input.json at this revision, which requires
        # every one of them — so no "required_columns" here.
        "columns": ["sample_id", "group", "info", "date", "reads"],
        "column_rules": {
            "sample_id": {"pattern": r"^[A-Za-z0-9][A-Za-z0-9._-]*$", "type": ["string", "integer"],
                          "accepts": "a name starting with a letter or digit, then only "
                                     "letters, digits, hyphens, dots and underscores"},
            "group":     _ROSHAB_LABEL,
            "info":      _ROSHAB_LABEL,
            # Stricter than the schema's own "^\S+$": the page draws the column
            # as a date field, which writes nothing else, and a date the
            # figures cannot order is worth refusing before the run.
            "date":      {"pattern": r"^\d{4}-\d{2}-\d{2}$", "type": ["string", "integer"],
                          "accepts": "a date as YYYY-MM-DD"},
            # A file or a folder: bin/concatenate_reads.py takes either, and
            # gathers *.fastq, *.fq and their .gz forms from a folder by
            # rglob, so at any depth and by case.
            "reads":     {"pattern": r"^\S+$", "path": "any", "type": ["string"], "name": r"\.f(ast)?q(\.gz)?$",
                          "nonempty": True,
                          "accepts": "a FastQ file (.fastq or .fq, optionally gzipped) or a "
                                     "folder holding them, with no spaces in the path"},
        },
        # The `--db_dir` install route is deliberately absent: setting it runs
        # the database download *instead of* an analysis, which is not what
        # this form builds.
        "param_groups": {
            "workflow": "Which gene screening route the run takes. Taxonomic profiling runs in every mode.",
            "read QC": "Chopper trimming and filtering thresholds.",
            "taxonomic profiling": "Kraken2, Bracken and CoverM options.",
            "read screening": "The `reads` route: cyanotoxin genes called straight off the QC'd reads with DIAMOND.",
            "assembly": "The `assembly` and `both` routes: how the reads are assembled before they are screened.",
            "BGC screening": "Detection of biosynthetic gene clusters in the assembled contigs. "
                             "antiSMASH reads timon's own copy of its databases, from the databases card.",
        },
        "params": [
            {"id": "mode", "label": "screening mode", "type": "select", "default": "reads",
             "enum": ["reads", "assembly", "both"], "group": "workflow",
             "description": "Cyanotoxin screening route.",
             "help_text": "`reads` runs `diamond blastx` on the QC reads (minutes). `assembly` assembles the reads "
                          "and screens the contigs for biosynthetic gene clusters (hours, high memory). `both` runs "
                          "the two routes on the same reads."},
            {"id": "skip_qc",       "label": "skip QC",       "type": "bool", "default": False, "group": "workflow",
             "description": "Skip the read QC steps (NanoPlot and Chopper)."},
            {"id": "skip_nanoplot", "label": "skip Nanoplot", "type": "bool", "default": False, "group": "workflow",
             "active_when": {"skip_qc": [False]},
             "description": "Skip the NanoPlot quality assessment but still run Chopper."},

            # Chopper is the whole of this group, so skipping QC empties it.
            #
            # Every number declares both bounds (tests/test_config.py insists).
            # Where the pipeline sets none, "max" is timon's own ceiling on what
            # a typo can send: generous past any real run, short of absurd.
            {"id": "chopper_headcrop",  "label": "headcrop",              "type": "number", "default": 80,  "min": 0, "max": 10000,
             "group": "read QC", "active_when": {"skip_qc": [False]},
             "description": "Bases trimmed from the start of each read."},
            {"id": "chopper_tailcrop",  "label": "tailcrop",              "type": "number", "default": 50,  "min": 0, "max": 10000,
             "group": "read QC", "active_when": {"skip_qc": [False]},
             "description": "Bases trimmed from the end of each read."},
            {"id": "chopper_minlength", "label": "min. length",           "type": "number", "default": 500, "min": 1, "max": 1000000,
             "group": "read QC", "active_when": {"skip_qc": [False]},
             "description": "Minimum read length kept after trimming."},
            {"id": "chopper_minq",      "label": "min. Q-score (Phred)",  "type": "number", "default": 9,   "min": 0, "max": 60,
             "group": "read QC", "active_when": {"skip_qc": [False]},
             "description": "Minimum average read quality kept."},

            # A fraction the pipeline declares as a float: step "any" keeps
            # 0.05 from being saved back as 0.
            {"id": "kraken_confidence", "label": "Kraken2 confidence", "type": "number", "default": 0.02,
             "min": 0, "max": 1, "step": "any", "group": "taxonomic profiling",
             "description": "Kraken2 confidence score threshold, between 0 and 1.",
             "help_text": "Fraction of a read's k-mers that must map to a taxon's clade for the read to be assigned "
                          "to it. `0.02` is the default here; `0` keeps Kraken2's own behaviour, and higher values "
                          "make classification more conservative at the cost of sensitivity."},
            # Only a length the installed Kraken2 index has a distribution
            # for is a length Bracken can run with, so the options are read
            # off the index (timon.paths.DATABASE_OPTIONS) and not written here.
            {"id": "bracken_length", "label": "Bracken read length", "type": "select", "default": "300",
             "options_from": "bracken_lengths", "group": "taxonomic profiling",
             "description": "Read length Bracken was built for, also used as the SeqKit window and step size.",
             "help_text": "Long reads are cut into non-overlapping windows of this length before Kraken2 "
                          "classification, so that the read lengths match the Bracken k-mer distribution."},

            {"id": "diamond_blastx_id", "label": "blastx min. identity (%)", "type": "number", "default": 70,
             "min": 0, "max": 100, "group": "read screening",
             "active_when": {"mode": ["reads", "both"]},
             "description": "Minimum percentage identity of the read-level `diamond blastx` alignments."},
            # Both read by PLOT_GENE_DIAMOND_READS alone (conf/modules.config),
            # so they go with the read route.
            {"id": "diamond_min_aln_length", "label": "min. alignment length (aa)", "type": "number", "default": 25,
             "min": 1, "max": 10000, "group": "read screening", "active_when": {"mode": ["reads", "both"]},
             "description": "Minimum alignment length kept when summarising the DIAMOND hits.",
             "help_text": "A short alignment over a conserved NRPS/PKS domain is not diagnostic on its own: 25 aa "
                          "is roughly the span of a single adenylation-domain core motif, shared across "
                          "essentially every NRPS."},
            # A fraction the pipeline declares as a float, as kraken_confidence.
            {"id": "diamond_range_overlap_frac", "label": "range overlap fraction", "type": "number", "default": 0.5,
             "min": 0, "max": 1, "step": "any", "group": "read screening",
             "active_when": {"mode": ["reads", "both"]},
             "description": "Overlap at which two alignments on one read count as the same gene.",
             "help_text": "One long read yields several alignments along different segments. Alignments "
                          "overlapping by at least this fraction of the shorter one compete for the same range "
                          "and only the best-scoring is counted; the rest count as separate gene occurrences."},

            # The assembly and BGC groups belong to the contig route: the
            # `reads` mode never assembles, so nothing in them is asked for.
            {"id": "assembler", "label": "assembler", "type": "select", "default": "flye",
             "enum": ["flye", "metamdbg"], "group": "assembly",
             "active_when": {"mode": ["assembly", "both"]},
             "description": "Assembler used for the contig-level route."},
            # Each passed to its own assembler only (conf/modules.config), and
            # typically starts with a dash — build_command joins such a value
            # to its flag so nextflow does not read it as a flag of its own.
            {"id": "flye_args", "label": "extra Flye arguments", "type": "text", "default": "",
             "placeholder": "e.g. --iterations 2", "group": "assembly",
             "active_when": {"mode": ["assembly", "both"], "assembler": ["flye"]},
             "description": "Added to `flye`, after the `--meta` the pipeline always passes."},
            {"id": "metamdbg_args", "label": "extra metaMDBG arguments", "type": "text", "default": "",
             "placeholder": "e.g. --min-read-quality 12", "group": "assembly",
             "active_when": {"mode": ["assembly", "both"], "assembler": ["metamdbg"]},
             "description": "Added to `metaMDBG asm`."},
            # No default of its own: unset, the heavy steps keep the
            # process_high label's CPUs.
            {"id": "assembly_cpus", "label": "assembly CPUs", "type": "number", "default": None, "min": 1, "max": 1024,
             "group": "assembly", "active_when": {"mode": ["assembly", "both"]},
             "description": "CPUs given to the assembly and antiSMASH steps. Leave empty for the pipeline's own.",
             "help_text": "Overrides the `process_high` CPU default for Flye, metaMDBG and antiSMASH. Memory and "
                          "time still come from that label."},
            {"id": "min_contig_length", "label": "min. contig length", "type": "number", "default": 1000, "min": 1, "max": 10000000,
             "group": "assembly", "active_when": {"mode": ["assembly", "both"]},
             "description": "Minimum contig length kept for screening, also passed to antiSMASH as `--minlength`."},
            {"id": "coassemble_by_group", "label": "co-assemble by group", "type": "bool", "default": False,
             "group": "assembly", "active_when": {"mode": ["assembly", "both"]},
             "description": "Co-assemble all the samples of a group instead of one assembly per sample."},

            {"id": "antismash_genefinding", "label": "antiSMASH gene finding", "type": "select", "default": "prodigal-m",
             "enum": ["glimmerhmm", "prodigal", "prodigal-m", "none", "error"], "group": "BGC screening",
             "active_when": {"mode": ["assembly", "both"]},
             "description": "antiSMASH `--genefinding-tool`."},
            # v0.1.0 took the BGC route down to antiSMASH alone: DIAMOND
            # blastp, GECCO, DeepBGC, BiG-SCAPE and the merge between them are
            # gone, and so are their parameters and databases.

        ]
    },
    "mag-ont": {
        "name": "mag-ont",
        "description": "Long reads-first metagenome assembly and binning with support for short reads",
        "icon": "img/mag-icon.png",
        "pipeline": "dsamoht/mag-ont",
        # Bumping it is a timon release, and the defaults below have to be
        # rechecked against that tag's nextflow_schema.json. The pipeline
        # refuses a run that names --medaka_model or --skip_medaka with any
        # assembler but flye, which is what the active_when on those two keeps
        # off the command line. From 1.5.0 the release tags carry no "v".
        "revision": "1.5.2",
        # Those of the tag's nextflow.config that timon supports (see
        # model.nextflow.CONTAINER_BINARIES). The pipeline declares more —
        # podman, shifter, charliecloud, wave, mamba — and "debug", "gpu" and
        # "drac" besides, which are not container engines at all.
        "profiles": ["docker", "singularity", "apptainer", "conda"],
        "file_column": "long_reads",
        "reference_data": ["gtdbtk_db"],
        # The pipeline's own rule for gtdbtk_db: required unless --skip_gtdbtk
        # is set. Demanding it from a run that skips the step it feeds would
        # lock the user out of a configuration the pipeline accepts.
        # --only_qc stops before binning, so nothing reads it then either.
        # Not --skip_bin_qa: from 1.5.0 that skips CheckM2 alone, and GTDB-Tk
        # still classifies the bins.
        "db_optional_when": {"gtdbtk_db": ["skip_gtdbtk", "only_qc"]},
        "db_steps": {"gtdbtk_db": "GTDB-Tk classification of the bins"},
        # Matches assets/schema_input.json at this revision, which requires
        # only the two identifiers and then either something to assemble or
        # something already assembled. Short reads are an optional extra used
        # for binning coverage, so a long-read-only sheet — the ordinary
        # nanopore case — has to be accepted.
        "columns": ["sample_id", "group", "assembly_fasta", "long_reads", "short_reads_1", "short_reads_2"],
        "required_columns": ["sample_id", "group"],
        "one_of_columns": [["assembly_fasta", "long_reads"]],
        "paired_columns": [["short_reads_1", "short_reads_2"]],
        # Every path is one file, never a folder: a sample sequenced in chunks
        # has to be concatenated before it can be named here. Reads may be
        # left uncompressed from 1.5.0.
        "column_rules": {
            "sample_id":      _TEXT,
            "group":          _TEXT,
            "assembly_fasta": {"pattern": r"^\S+\.(fa|fasta|fna)(\.gz)?$", "path": "file", "type": ["string"],
                               "nonempty": True,
                               "accepts": "one FASTA file (.fa, .fasta or .fna, optionally "
                                          "gzipped), with no spaces in the path"},
            "long_reads":     _FASTQ,
            "short_reads_1":  _FASTQ,
            "short_reads_2":  _FASTQ,
        },
        # validateGroup and validateRun in subworkflows/local/pipeline_
        # initialisation at this revision. A group is assembled and binned as
        # one, so its rows have to agree: one assembly or none, reads to bin
        # it with, and one mapper — which `all` makes one for the whole run.
        # The group's own "no assembly and no long reads" is implied by
        # one_of_columns on every row, and its unique sample ids by timon's
        # own, which are unique across the whole sheet.
        "sheet_rules": [
            {"rule": "unique", "within": "group", "files": True, "what": "read file",
             "columns": ["long_reads", "short_reads_1", "short_reads_2"]},
            {"rule": "same", "within": "group", "column": "assembly_fasta"},
            {"rule": "needs", "within": "group", "column": "assembly_fasta",
             "any_of": ["long_reads", "short_reads_1"],
             "why": "a given assembly is binned with the group's reads"},
            # A group with paired-end reads maps those alone, so a sample of it
            # with long reads and no pair would add no coverage. A row with
            # both is paired-end, as the pipeline counts it; one with only an
            # assembly is neither.
            {"rule": "one_kind", "within": "group",
             "kinds": [{"name": "paired-end reads", "filled": ["short_reads_1", "short_reads_2"]},
                       {"name": "long reads only", "filled": ["long_reads"]}],
             "why": "a group with paired-end reads is mapped with those alone, so give "
                    "every sample of it paired-end reads, or none"},
            {"rule": "one_kind", "per": "group", "when": {"binning_map_mode": ["all"]},
             "kinds": [{"name": "paired-end reads", "filled": ["short_reads_1", "short_reads_2"]},
                       {"name": "long reads"}],
             "why": "coverage mapping 'all' maps every sample against every assembly, "
                    "so the whole run is mapped with one read type"},
            {"rule": "unique", "when": {"binning_map_mode": ["all"]}, "files": True, "what": "read file",
             "columns": ["long_reads", "short_reads_1", "short_reads_2"]},
        ],
        "param_groups": {
            "read QC":  "Quality control and filtering of long reads.",
            "assembly": "How the long reads are assembled, and — with Flye — polished.",
            "binning":  "How the reads are mapped back to the assemblies, and which binners run. "
                        "MetaBAT2 always runs; COMEBin and SemiBin2 can be left out.",
            "bin QC & reporting": "Quality assessment and classification of the recovered bins, and the run report. "
                                  "GTDB-Tk reads timon's own copy of its database; skipping it means the "
                                  "database is not needed at all.",
        },
        "params": [
            # "skip QC" is the switch for the whole group: with it set, the
            # thresholds and the per-tool skips below are all moot.
            {"id": "chopper_minlength", "label": "min. length",           "type": "number", "default": 1000, "min": 0, "max": 1000000,
             "group": "read QC", "active_when": {"skip_qc": [False]},
             "description": "Minimum read length kept by Chopper."},
            {"id": "chopper_minq",      "label": "min. Q-score (Phred)",  "type": "number", "default": 10,   "min": 0, "max": 60,
             "group": "read QC", "active_when": {"skip_qc": [False]},
             "description": "Minimum average read quality kept by Chopper."},
            {"id": "skip_qc",           "label": "skip QC",               "type": "bool",   "default": False, "group": "read QC",
             "description": "Skip long read quality control entirely."},
            # The switch for everything *after* QC. Not made to hang off
            # "skip QC", though the pipeline refuses the two together: a
            # condition that drops takes whatever hangs off it along, and
            # every assembly and binning field hangs off this one — so
            # ticking "skip QC" would silently take the rest of the run with
            # it. The pipeline says so at startup instead.
            {"id": "only_qc",           "label": "only QC",               "type": "bool",   "default": False, "group": "read QC",
             "description": "Stop after read QC: no assembly, binning or bin QA. Cannot be combined with skip QC.",
             "help_text": "Runs NanoPlot, Porechop_ABI and Chopper, and publishes the QC'd reads and the MultiQC "
                          "report. Samples that come with their own assembly skip read QC, so nothing runs for them."},
            {"id": "skip_nanoplot",     "label": "skip Nanoplot",         "type": "bool",   "default": False, "group": "read QC",
             "active_when": {"skip_qc": [False]},
             "description": "Skip NanoPlot read quality reports."},
            {"id": "skip_porechop",     "label": "skip Porechop",         "type": "bool",   "default": False, "group": "read QC",
             "active_when": {"skip_qc": [False]},
             "description": "Skip Porechop_ABI adapter removal."},

            {"id": "assembler",     "label": "assembler",   "type": "select", "default": "flye",
             "enum": ["flye", "metamdbg"], "active_when": {"only_qc": [False]}, "group": "assembly",
             "description": "Long read assembler to use."},
            {"id": "flye_read_type", "label": "Flye read type", "type": "select", "default": "nano-hq",
             "enum": ["nano-hq", "nano-raw", "nano-corr", "pacbio-hifi", "pacbio-raw", "pacbio-corr"],
             "group": "assembly", "active_when": {"only_qc": [False], "assembler": ["flye"]},
             "description": "Read type given to Flye.",
             "help_text": "`nano-hq` is for Nanopore reads basecalled with Guppy 5+ or Dorado (error rate below "
                          "5%), `nano-raw` for older Nanopore reads. The PacBio types are for HiFi "
                          "(`pacbio-hifi`) and CLR (`pacbio-raw`) reads."},
            # Medaka polishes Flye assemblies only — metaMDBG produces a
            # consensus of its own — and the pipeline refuses a run that names
            # either Medaka parameter with any other assembler rather than
            # ignoring it. So both leave the form with `flye`, which is also
            # what keeps them off the command line. The model is asked for on
            # top of that only by a run that actually polishes.
            {"id": "medaka_model",  "label": "Medaka model", "type": "text",  "default": "r1041_e82_400bps_hac_v5.2.0",
             "group": "assembly", "required": True,
             "active_when": {"only_qc": [False], "assembler": ["flye"], "skip_medaka": [False]},
             "description": "Medaka model used to polish the assembly.",
             "help_text": "Only used once 'skip Medaka' is unticked. Must match the flow cell, kit and basecaller used to produce the reads. "
                          "Run `medaka tools list_models` to see the models available in the container."},
            # Skipped by default from v1.4.0: Medaka is a haploid consensus
            # model, and on a co-assembly it can rewrite a low-coverage genome
            # with the sequence of a high-coverage relative.
            {"id": "skip_medaka",   "label": "skip Medaka",  "type": "bool",  "default": True, "group": "assembly",
             "active_when": {"only_qc": [False], "assembler": ["flye"]},
             "description": "Skip Medaka polishing of the assembly.",
             "help_text": "On by default: Medaka is a haploid consensus model, and on a co-assembly it can "
                          "rewrite a low-coverage genome with the sequence of a high-coverage relative. Untick "
                          "to polish anyway, with a Medaka model that matches the basecaller."},

            # The single-contig MAG hold-out is decided by CheckM2, so the
            # whole of it sits under "skip bin QA" in the pipeline (main.nf).
            {"id": "sc_mag_minimum", "label": "single-contig MAG length",   "type": "number", "default": 500000, "min": 0, "max": 100000000,
             "group": "binning", "active_when": {"only_qc": [False], "skip_bin_qa": [False]},
             "description": "Contigs at least this long are assessed on their own as candidate single-contig MAGs."},
            # A percentage the pipeline declares as a float: step "any" keeps
            # 92.5 from being saved back as 92.
            {"id": "sc_mag_min_completeness", "label": "single-contig MAG min. completeness (%)", "type": "number",
             "default": 90, "min": 0, "max": 100, "step": "any", "group": "binning",
             "active_when": {"only_qc": [False], "skip_bin_qa": [False]},
             "description": "CheckM2 completeness a long contig must reach to be held out of binning "
                            "and kept as a single-contig MAG."},
            # Co-binning across groups. Its rules — one read type for the
            # whole run, sample ids unique across it — are the pipeline's to
            # enforce, and it does so before anything is submitted.
            {"id": "binning_map_mode", "label": "coverage mapping", "type": "select", "default": "group",
             "enum": ["group", "all"], "group": "binning", "active_when": {"only_qc": [False]},
             "description": "`group` maps a group's own samples against its assembly; `all` maps every sample "
                            "of the run against every assembly.",
             "help_text": "With `all`, each binning run sees one coverage column per sample of the run instead of "
                          "one per sample of the group, which gives the binners a differential coverage signal even "
                          "for a group holding a single sample. It costs one mapping job per assembly and per "
                          "sample, and every group of the run has to use the same read type."},
            # Read by MINIMAP alone (conf/modules.config): a group with
            # paired-end reads is mapped with those instead, and ignores it.
            {"id": "minimap2_preset", "label": "minimap2 preset", "type": "select", "default": "map-ont",
             "enum": ["map-ont", "lr:hq", "map-hifi", "map-pb"], "group": "binning",
             "active_when": {"only_qc": [False]},
             "description": "minimap2 preset used to map the long reads against the assemblies.",
             "help_text": "`map-ont` suits every Nanopore read. `lr:hq` is minimap2's preset for Nanopore Q20+ "
                          "reads (R10.4.1 with a sup or hac basecaller, or duplex); `map-hifi` and `map-pb` are "
                          "for PacBio HiFi and CLR reads."},
            # COMEBin replaced MaxBin2 and CONCOCT in 1.5.0.
            {"id": "skip_comebin", "label": "skip COMEBin",  "type": "bool", "default": False, "active_when": {"only_qc": [False]}, "group": "binning",
             "description": "Skip binning with COMEBin.",
             "help_text": "COMEBin has no Conda environment: a run under the `conda` profile has to skip it."},
            {"id": "skip_semibin", "label": "skip SemiBin2", "type": "bool", "default": False, "active_when": {"only_qc": [False]}, "group": "binning",
             "description": "Skip binning with SemiBin2."},

            {"id": "skip_bin_qa", "label": "skip bin QA",  "type": "bool", "default": False, "active_when": {"only_qc": [False]}, "group": "bin QC & reporting",
             "description": "Skip CheckM2: no quality assessment of the bins, and no single-contig MAGs held out of binning.",
             "help_text": "The single-contig MAG candidates are sorted on CheckM2 completeness, so without CheckM2 "
                          "every contig goes to the binners. GTDB-Tk and the MAG summary still run; the summary's "
                          "quality columns are then empty."},
            # Its own switch from 1.5.0, no longer under "skip bin QA" — and
            # with it goes gtdbtk_db, through "db_optional_when" above.
            {"id": "skip_gtdbtk", "label": "skip GTDB-Tk", "type": "bool", "default": False, "group": "bin QC & reporting",
             "active_when": {"only_qc": [False]},
             "description": "Skip taxonomic classification with GTDB-Tk."},
            {"id": "skip_multiqc", "label": "skip MultiQC", "type": "bool", "default": False, "group": "bin QC & reporting",
             "description": "Skip the MultiQC report."},
        ]
    },
    "isolate-wf": {
        "name": "isolate-wf",
        "description": "Workflow for consensus isolate genome assembly",
        "icon": "img/isolate-icon.png",
        "pipeline": "dsamoht/isolate-wf",
        # Bumping it is a timon release, and the defaults below have to be
        # rechecked against that tag's nextflow_schema.json. The tag's
        # manifest asks for nextflow >= 26.04.0, and says so itself at launch.
        "revision": "0.2.0",
        # Those of the tag's nextflow.config that timon supports. Its modules
        # carry environment.yml files, but several run images of the
        # pipeline's own (docker.io/dsamoht/…), so conda is not offered.
        "profiles": ["docker", "singularity", "apptainer"],
        # conf/test.config at this revision names a sample sheet whose reads
        # are fetched by URL from the pipeline's own repository, and skips
        # every step that reads a database, so the quick test needs nothing
        # from the form. It runs three assemblers rather than nine and sizes
        # itself for a 4-CPU, 15 GB runner.
        "test_profile": "test",
        "file_column": "long_reads",
        # timon's own GTDB-Tk copy, the same one mag-ont reads. The pipeline
        # reads it only under --run_gtdbtk, which is off by default — so the
        # ~100 GB is asked for only by a run that classifies.
        #
        # geNomad runs by default, so its database is read unless "skip
        # geNomad" is ticked. The pipeline would quietly skip the step when
        # no database is given; timon finds one instead, as it does every
        # other, and ticking the box is how a run goes without.
        "reference_data": ["gtdbtk_db", "genomad_db"],
        "db_active_when": {"gtdbtk_db": {"run_gtdbtk": [True]}},
        "db_optional_when": {"genomad_db": ["skip_genomad"]},
        "db_steps": {"gtdbtk_db": "GTDB-Tk classification of the isolates",
                     "genomad_db": "geNomad plasmid and virus detection"},
        # Matches assets/schema_input.json at this revision: an identifier and
        # long reads on every row, Autocycler assembling from those alone.
        # Short reads are accepted as a pair or not at all.
        "columns": ["sample_id", "long_reads", "short_reads_1", "short_reads_2"],
        "required_columns": ["sample_id", "long_reads"],
        "paired_columns": [["short_reads_1", "short_reads_2"]],
        # Every path is one FastQ file, gzipped or not — never a folder.
        "column_rules": {
            "sample_id":     _TEXT,
            "long_reads":    _FASTQ,
            "short_reads_1": _FASTQ,
            "short_reads_2": _FASTQ,
        },
        # validateSamples in subworkflows/local/pipeline_initialisation at
        # this revision: each sample's outputs are named after it, so two
        # sharing a read file are the same isolate counted twice.
        "sheet_rules": [
            {"rule": "unique", "files": True, "what": "read file", "columns": ["long_reads"]},
        ],
        "param_groups": {
            "read QC":    "Quality control and filtering of the long reads before assembly.",
            "assembly":   "How Autocycler builds its consensus, and what is done with it after.",
            "assemblers": "Every read subset is assembled by each assembler left on, and Autocycler "
                          "reconciles them. At least one has to stay on; Canu and NECAT are the "
                          "slowest and the hungriest for memory.",
            "genome QC":  "Quality assessment of each final assembly. geNomad is switched on "
                          "and off beside its database.",
            "run-level":  "Steps run once over the final assemblies of every sample. GTDB-Tk "
                          "classification is switched on beside its database.",
        },
        "params": [
            {"id": "chopper_minlength", "label": "min. length",           "type": "number", "default": 1000, "min": 0, "max": 1000000,
             "group": "read QC", "active_when": {"skip_qc": [False]},
             "description": "Minimum read length kept by Chopper."},
            {"id": "chopper_minq",      "label": "min. Q-score (Phred)",  "type": "number", "default": 10,   "min": 0, "max": 60,
             "group": "read QC", "active_when": {"skip_qc": [False]},
             "description": "Minimum average read quality kept by Chopper."},
            {"id": "skip_qc",           "label": "skip QC",               "type": "bool",   "default": False, "group": "read QC",
             "description": "Skip long read quality control entirely."},
            {"id": "skip_nanoplot",     "label": "skip NanoPlot",         "type": "bool",   "default": False, "group": "read QC",
             "active_when": {"skip_qc": [False]},
             "description": "Skip NanoPlot read quality reports."},
            {"id": "skip_porechop",     "label": "skip Porechop",         "type": "bool",   "default": False, "group": "read QC",
             "active_when": {"skip_qc": [False]},
             "description": "Skip Porechop_ABI adapter removal."},

            {"id": "read_type", "label": "read type", "type": "select", "default": "ont_r10",
             "enum": ["ont_r9", "ont_r10", "pacbio_clr", "pacbio_hifi"], "group": "assembly",
             "description": "Sequencing chemistry of the long reads.",
             "help_text": "Passed to the Autocycler assembly helper scripts, which pick each assembler's "
                          "settings for the chemistry."},
            {"id": "skip_dnaapler", "label": "skip Dnaapler", "type": "bool", "default": False, "group": "assembly",
             "description": "Skip Dnaapler reorientation of the final assembly."},
            # Defaults to true, so unticking it is what puts `--skip_failed_samples
            # false` on the command line (build_command).
            {"id": "skip_failed_samples", "label": "carry on past a failed sample", "type": "bool", "default": True,
             "group": "assembly",
             "description": "Let a sample whose task fails stop on its own while the others carry on.",
             "help_text": "A task that still fails after its retries ends its sample only, and the sample's "
                          "summary log says where it stopped. Untick to stop the whole run at the first failure."},

            {"id": "skip_flye",        "label": "skip Flye",        "type": "bool", "default": False, "group": "assemblers"},
            {"id": "skip_plassembler", "label": "skip Plassembler", "type": "bool", "default": False, "group": "assemblers"},
            {"id": "skip_canu",        "label": "skip Canu",        "type": "bool", "default": False, "group": "assemblers"},
            {"id": "skip_metamdbg",    "label": "skip metaMDBG",    "type": "bool", "default": False, "group": "assemblers"},
            {"id": "skip_miniasm",     "label": "skip miniasm",     "type": "bool", "default": False, "group": "assemblers"},
            {"id": "skip_myloasm",     "label": "skip Myloasm",     "type": "bool", "default": False, "group": "assemblers"},
            {"id": "skip_raven",       "label": "skip Raven",       "type": "bool", "default": False, "group": "assemblers"},
            {"id": "skip_necat",       "label": "skip NECAT",       "type": "bool", "default": False, "group": "assemblers"},
            {"id": "skip_nextdenovo",  "label": "skip NextDenovo",  "type": "bool", "default": False, "group": "assemblers"},

            {"id": "skip_checkm2", "label": "skip CheckM2", "type": "bool", "default": False, "group": "genome QC",
             "description": "Skip CheckM2 completeness and contamination estimates."},
            # Percentages the pipeline declares as numbers, not integers: step
            # "any" keeps 92.5 from being saved back as 92. Both only flag an
            # assembly in the summary logs; neither drops one.
            {"id": "checkm2_min_completeness",  "label": "min. completeness (%)",  "type": "number", "default": 90,
             "min": 0, "max": 100, "step": "any", "group": "genome QC", "active_when": {"skip_checkm2": [False]},
             "description": "Flag assemblies under this CheckM2 completeness in the summary logs."},
            {"id": "checkm2_max_contamination", "label": "max. contamination (%)", "type": "number", "default": 5,
             "min": 0, "max": 100, "step": "any", "group": "genome QC", "active_when": {"skip_checkm2": [False]},
             "description": "Flag assemblies over this CheckM2 contamination in the summary logs.",
             "help_text": "High contamination in an isolate often means a mixed culture."},
            {"id": "skip_genomad", "label": "skip geNomad", "type": "bool", "default": False, "group": "genome QC",
             "description": "Skip geNomad identification of plasmids, viruses and proviruses."},

            {"id": "run_gtdbtk", "label": "classify with GTDB-Tk", "type": "bool", "default": False, "group": "run-level",
             "description": "Classify the final assemblies with GTDB-Tk classify_wf.",
             "help_text": "Runs once for the whole run, with `--skip_ani_screen`. Needs the GTDB-Tk reference "
                          "data (~100 GB), installed from the databases card."},
            {"id": "run_dedup", "label": "flag duplicate isolates", "type": "bool", "default": False, "group": "run-level",
             "description": "Compare every pair of final assemblies with skani and flag the duplicates."},
            {"id": "dedup_min_ani", "label": "min. ANI (%)", "type": "number", "default": 99.9,
             "min": 0, "max": 100, "step": "any", "group": "run-level", "active_when": {"run_dedup": [True]},
             "description": "Minimum ANI for two isolates to be flagged as the same strain."},
            {"id": "dedup_min_af", "label": "min. aligned fraction (%)", "type": "number", "default": 95,
             "min": 0, "max": 100, "step": "any", "group": "run-level", "active_when": {"run_dedup": [True]},
             "description": "Minimum aligned fraction, in both directions, for two isolates to be the same strain."},
            {"id": "skip_multiqc", "label": "skip MultiQC", "type": "bool", "default": False, "group": "run-level",
             "description": "Skip the MultiQC report."},
        ]
    }
}
