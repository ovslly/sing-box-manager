import numpy as np, zxingcpp
import profilegen as p
import test_sbm as t
import os, pathlib, tempfile, json, subprocess
from urllib.parse import urlsplit,parse_qs
def scan(data):
    a=np.array(p.matrix(data),dtype=np.uint8)
    r=zxingcpp.read_barcode(np.kron(255-255*a,np.ones((4,4),dtype=np.uint8)))
    assert r and r.text==data
    return r.text
with tempfile.TemporaryDirectory() as td:
    d=pathlib.Path(td)
    for k in p.TYPES:
        st=p.create(k,'2001:db8::2',443,'example.net',os.environ['SING_BOX'])
        from test_menu import m
        from unittest.mock import patch
        root=d/k
        root.mkdir()
        (root/"service").mkdir()
        if k!="vless":p.certificate(root/"service",st)
        with patch.object(m,"android_strategy",return_value="prefer_ipv4"):
            m.generate(root,st,os.environ["SING_BOX"])
        st=json.loads((root/"state.json").read_bytes())
        cfg=json.loads((root/"export/android.json").read_bytes())
        node=cfg["outbounds"][0]
        # Read the exported standalone SVG back as pixels, then decode the QR.
        import re,contextlib,io
        from unittest.mock import patch
        from test_menu import m
        # Decode the terminal cells as top/bottom pixels, not the original matrix.
        for grid in m.static_grids("SBM-"+k,cfg):
            lines=m.qr_lines(grid)
            dots=np.array([[" ▄▀█".index(c) for c in line] for line in lines],dtype=np.uint8)
            image=np.empty((2*len(lines),len(grid)),dtype=np.uint8)
            image[0::2]=255-255*(dots>>1)
            image[1::2]=255-255*(dots&1)
            r=zxingcpp.read_barcode(np.kron(image,np.ones((5,5),dtype=np.uint8)))
            assert r and t.decode([r.text])==("SBM-"+k,cfg)
            print(k,"SSH OK",len(grid)+1,len(lines)+2)
        mk=tempfile.mkstemp
        def local_file(**kw):
            kw["dir"]=d
            return mk(**kw)
        with patch.object(m,"state",return_value=st),patch.object(m,"CURRENT",root),patch.object(m,"BIN",os.environ["SING_BOX"]),patch.object(tempfile,"mkstemp",side_effect=local_file),patch.dict(os.environ,{},clear=False),contextlib.redirect_stdout(io.StringIO()):
            os.environ.pop("SUDO_UID",None)
            m.qr_file()
        svg,=d.glob("sbm-android-*.svg")
        xml=svg.read_text()
        size=int(re.search(r'viewBox="0 0 (\d+)',xml)[1])
        pixels=np.full((size,size),255,dtype=np.uint8)
        for x,y in re.findall(r'M(\d+) (\d+)h1v1h-1z',xml):
            pixels[int(y),int(x)]=0
        r=zxingcpp.read_barcode(np.kron(pixels,np.ones((5,5),dtype=np.uint8)))
        assert r and t.decode([r.text])==("SBM-"+k,cfg)
        print(k,"static SVG OK",size)
        svg.unlink()
        arr=p.frames(k,cfg)
        assert t.decode([scan(s) for s in arr])==(k,cfg)
        inputs={'QRS':arr}
        if k in ('tuic','anytls'):
            st.pop('pin')
            node=p.render(st,root/"service")[1]
        val=scan(p.link(st))
        p.verify(st,val,node)
        inputs['URI']=[val]
        remote=p.remote("https://example.net/p/secret.json","测试")
        assert parse_qs(urlsplit(scan(remote)).query)['url'][0]=="https://example.net/p/secret.json"
        inputs['SFA']=[remote]
        assert '<svg' in p.qrhtml(inputs)
        print(k,len(arr),'QRS + URI + remote QR OK')
