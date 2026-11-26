# timon
<img src="src/timon/app/static/img/wheel1.svg" alt="A ship's wheel" height="120">

**t**oolkit of **i**ntegrated **m**icrobi**o**me analysis with support for lo**n**g reads.

timon is a local GUI made to prepare and launch nextflow pipelines. It now supports :
   - [roshab-cli](https://github.com/dsamoht/roshab-cli)
   - [mag-ont](https://github.com/dsamoht/mag-ont)

## Requirements

- Python ≥ 3.10
- [Nextflow](https://www.nextflow.io/)
- [Docker](https://www.docker.com/products/docker-desktop/)


## Installation

```console
$ pip install timon-gui
```
Installs the `timon` command. Nextflow and container engines are not python
packages — install them yourself, or use the conda
environment:

```console
$ conda env create -f environment.yaml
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
