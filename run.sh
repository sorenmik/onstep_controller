#!/bin/bash
ONSTEP_ADDR="30:C6:F7:91:84:6A"


mkdir -p log/
logfile="log/$(date +'%Y-%m-%d_%H-%M-%S').txt"

exec > >(ts '%Y-%m-%d %H:%M:%S' | tee -a "$logfile") 2>&1

sudo rfcomm release 0
sudo rfcomm bind "/dev/rfcomm0" "$ONSTEP_ADDR"

pushd src/
    python3 -u main.py
popd
