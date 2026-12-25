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
        if k!='vless':p.certificate(d,st)
        srv,node=p.render(st,d)
        cfg=p.client(node,'android')
        arr=p.frames(k,cfg)
        assert t.decode([scan(s) for s in arr])==(k,cfg)
        inputs={'QRS':arr}
        if k in ('tuic','anytls'):
            st.pop('pin')
            node=p.render(st,d)[1]
        val=scan(p.link(st))
        p.verify(st,val,node)
        inputs['URI']=[val]
        remote=p.remote("https://example.net/p/secret.json","测试")
        assert parse_qs(urlsplit(scan(remote)).query)['url'][0]=="https://example.net/p/secret.json"
        inputs['SFA']=[remote]
        assert '<svg' in p.qrhtml(inputs)
        print(k,len(arr),'QRS + URI + remote QR OK')
