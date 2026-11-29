#!/usr/bin/env python3
"""Split a FASTA file into N byte ranges that each start at a '>' header line, without copying the file.

Each range is later streamed with `dd iflag=skip_bytes,count_bytes` into hmmsearch, so the 220 GB GTDB protein
file is read in place and never duplicated.
Usage: make_chunks.py proteins.faa N chunks.tsv     (writes columns: chunk, start, length)
"""
import os
import sys


def next_header(f, pos, size):
    """Byte offset of the first header line that starts at or after pos."""
    if pos == 0:
        return 0
    f.seek(pos - 1)
    f.readline()  # finish the line holding byte pos-1, so a header starting exactly at pos is kept
    while True:
        p = f.tell()
        line = f.readline()
        if not line:
            return size
        if line.startswith(b">"):
            return p


def main():
    fa, n, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    size = os.path.getsize(fa)
    with open(fa, "rb") as f:
        if not f.read(1) == b">":
            sys.exit(f"{fa} does not start with a FASTA header")
        starts = sorted(set(next_header(f, size * i // n, size) for i in range(n)) - {size})
    ends = starts[1:] + [size]
    with open(out, "w") as o:
        o.write("chunk\tstart\tlength\n")
        for i, (s, e) in enumerate(zip(starts, ends), 1):
            o.write(f"{i}\t{s}\t{e - s}\n")
    print(f"{len(starts)} chunks, {size} bytes, mean {size // len(starts)} bytes/chunk")


if __name__ == "__main__":
    main()
