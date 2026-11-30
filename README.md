# timon
<img src="src/timon/app/static/img/wheel1.svg" alt="A ship's wheel" height="120">

**t**oolkit of **i**ntegrated **m**icrobi**o**me analysis with support for lo**n**g reads.

A local GUI to prepare and launch microbiomics pipelines:
[roshab-cli](https://github.com/dsamoht/roshab-cli),
[mag-ont](https://github.com/dsamoht/mag-ont) and
[isolate-wf](https://github.com/dsamoht/isolate-wf).

## Installation

timon needs [Nextflow](https://www.nextflow.io/) and a running container engine
([Docker](https://www.docker.com/products/docker-desktop/) by default).

**With conda** (timon and Nextflow together):

```console
$ curl -O https://raw.githubusercontent.com/dsamoht/timon/main/environment.yaml
$ conda env create -f environment.yaml
$ conda activate timon
```

**With uv or pipx** (timon only; [install Nextflow](https://www.nextflow.io/docs/latest/install.html) separately):

```console
$ uv tool install timon-gui        # or: pipx install timon-gui
```

## Usage

```console
$ cd my_project && timon
```

The app opens in your browser. Reads go in `imports/`, results land in `timon_results/`.

To check your setup, pick roshab-cli or isolate-wf and press **quick test** (quick test is not supported for mag-ont).

## Acknowledgment
✏️🎨 logo by Raphaëlle B. Germain
