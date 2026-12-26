"""Tests the same loopback transfer used by upgrade preflight."""
from pathlib import Path
import os,sys,tempfile
import profilegen as p
from diagnose import loopback as check

if __name__=="__main__":
    bad=[]
    for k in sys.argv[1:] or p.TYPES:
        with tempfile.TemporaryDirectory() as tmp:
            try:check(k,Path(tmp),os.environ.get("SING_BOX","sing-box"))
            except Exception as e:
                print(k,type(e).__name__,str(e)[:95],flush=True)
                bad.append(k)
    raise SystemExit(bool(bad))
