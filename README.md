# timon
<img src="src/timon/app/static/img/wheel1.svg" alt="A ship's wheel" height="120">

**t**oolkit of **i**ntegrated **m**icrobi**o**me analysis with support for lo**n**g reads.

timon is a local GUI made to prepare and launch nextflow pipelines. It now supports :
   - [roshab-cli](https://github.com/dsamoht/roshab-cli)
   - [mag-ont](https://github.com/dsamoht/mag-ont)

## Installation

timon needs three things on the machine that runs it: timon itself,
[Nextflow](https://www.nextflow.io/) (which runs on Java 17 or later), and a
container engine — [Docker](https://www.docker.com/products/docker-desktop/)
by default. Pick one of the two routes below; the second one leaves the
container engine to you either way.

### With conda — timon, Nextflow and Java in one go

```console
$ curl -O https://raw.githubusercontent.com/dsamoht/timon/main/environment.yaml
$ conda env create -f environment.yaml
$ conda activate timon
```

### With uv or pipx — timon only

```console
$ uv tool install timon-gui        # or: pipx install timon-gui
```

uv fetches a recent enough Python on its own, which matters on macOS: the
Python it ships is too old for timon. Nextflow then comes separately:

```console
$ conda install -c conda-forge -c bioconda "nextflow>=26.04.0"
```

or by [Nextflow's own instructions](https://www.nextflow.io/docs/latest/install.html).

### The container engine

Install [Docker Desktop](https://docs.docker.com/desktop/setup/install/mac-install/)
on macOS or [Docker Engine](https://docs.docker.com/engine/install/) on Linux,
and make sure it is **running** before you start a workflow. On a cluster
without Docker, `TIMON_PROFILE=apptainer timon` (or `singularity`) uses that
instead.

Nothing has to be right before timon starts. Whatever is missing is shown on
the page — and printed in the terminal — with the command that fixes it.

### From a checkout

```console
$ git clone https://github.com/dsamoht/timon && cd timon
$ uv run timon                     # or: pip install -e ".[dev]" && timon
```

## Usage
```console
$ timon
timon <version> → http://127.0.0.1:54123/?token=…   (Ctrl-C to quit)
```
The app opens in your browser at that link. The token in it is what tells
timon the page is yours: other websites open in the same browser cannot talk
to it. If you open the page yourself, use the full link, token included.
Closing the last timon tab quits the server after 30 seconds. A running
workflow keeps going either way.

On a remote machine, start timon there with `--no-browser` and open the
printed link through an SSH tunnel. Change the port in the link to your
local end of the tunnel:

```console
$ ssh -L 8888:127.0.0.1:54123 server     # then open http://localhost:8888/?token=…
```

With `--no-browser` the server keeps running until you stop it.
`--host 0.0.0.0` puts timon on the network, where anyone who has the link
can browse your files and launch workflows as you. Prefer the tunnel.

## Test your setup
 > [!NOTE]  
 > this functionality is only supported for roshab-cli for now

A new install can be checked before any real data use (this is not mandatory).

Select **roshab-cli** and press **quick test**, beside the workflow picker — no
sample sheet, no parameters, no databases to install first.

It runs the selected pipeline's test profile, which fetches every files it needs. The whole chain is tested: nextflow, docker, the live console and results. It downloads a few hundred megabytes the first time and takes a few minutes to run. If everything runs succesfully, you are good to go on your data.

## Acknowledgment
##### ✏️🎨 logo by: Raphaëlle B. Germain  
