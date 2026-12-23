"""mem.py <pid> <seconds between>: the largest memory (PSS) of a process with all its children, until it ends."""
import os, sys, time
top, parts = 0, {}
def tree(pid):
    out = [pid]
    try:
        for t in os.listdir(f"/proc/{pid}/task"):
            for c in open(f"/proc/{pid}/task/{t}/children").read().split():
                out += tree(int(c))
    except OSError:
        pass
    return out
pid = int(sys.argv[1])
while os.path.exists(f"/proc/{pid}") and "Z" not in open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()[0]:
    now = {}
    for p in tree(pid):
        try:
            now[p] = (int(next(z for z in open(f"/proc/{p}/smaps_rollup") if z.startswith("Pss:")).split()[1]) // 1024, open(f"/proc/{p}/cmdline").read().replace("\0", " ")[-60:])
        except (OSError, StopIteration):
            pass
    s = sum(x[0] for x in now.values())
    if s > top:
        top, parts = s, now
    time.sleep(float(sys.argv[2]))
print(f"largest memory {top} MB in {len(parts)} processes: " + "; ".join(f"{m} MB {c.strip()}" for m, c in sorted(parts.values(), reverse=True)[:4]))
