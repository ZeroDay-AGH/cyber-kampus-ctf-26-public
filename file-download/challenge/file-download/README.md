# File Download Data (fdd)

A small, dependency-free command line download manager.
Resumable downloads, checksum verification, retries.

## Install

    pip install -e .

## Usage

    fdd get https://example.com/data.zip

    fdd get https://example.com/data.zip --sha256 <hash>

## Features

- resumable downloads (HTTP Range)
- retries with exponential backoff
- sha256 verification
- progress bar

## Contributing

PRs welcome. Run `pytest` before submitting.
