#!/bin/bash
# stops the driver of the long run by the number in its own file, after a look whether this number still is the driver, and starts it again
cd "$(dirname "$0")/.."; f=.work/long/drive.pid
if [ -f "$f" ]; then p=$(cat "$f"); if [ -d "/proc/$p" ] && tr '\0' ' ' < "/proc/$p/cmdline" | grep -q "long_run.py drive"; then kill -TERM "$p"; for _ in $(seq 60); do [ -d "/proc/$p" ] || break; sleep .5; done; [ -d "/proc/$p" ] && { echo "$p does not stop"; exit 1; }; fi; fi
nohup nice -n 10 .work/venv/bin/python -u -X utf8 check/long_run.py drive >> .work/long/drive.log 2>&1 &
echo "driver $!"
