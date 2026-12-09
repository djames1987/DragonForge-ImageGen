
import base64
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from urllib import error, request

from studio import Comfy, Studio, Uncertain, generation_options, handler, workflow, comfy_command, model_read_override

PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/XioAAAAASUVORK5CYII=')


class StudioTests(unittest.TestCase):
    def test_workflow(self):
        expected = {'square': [(768,768), (1024,1024), (1280,1280)],
                    'portrait': [(672,896), (896,1152), (1120,1440)],
                    'landscape': [(896,672), (1152,896), (1440,1120)]}
        for shape, sizes in expected.items():
            for q, size in zip(('compact','quality','detail'), sizes):
                with self.subTest(shape=shape, quality=q):
                    spec = generation_options({'prompt':'Blue jay','negative':'Watermark','seed':0,'shape':shape,'quality':q})
                    w = workflow(spec, 'dfi_test')
                    dims = w['6' if q == 'detail' else '4']['inputs']
                    self.assertEqual((dims['width'],dims['height']),size)
                    self.assertEqual(w['4']['inputs']['batch_size'],1)
                    self.assertEqual(w['5']['inputs']['seed'],0)
                    self.assertEqual(w['2']['inputs']['text'],'Blue jay')
                    self.assertEqual(w['3']['inputs']['text'],'Watermark')
                    self.assertEqual(w['8']['inputs']['samples'],['7' if q=='detail' else '5',0])
                    self.assertEqual(w['9']['class_type'],'SaveImage')

    def test_invalid_request(self):
        bad = ({'prompt':[]},{'prompt':'  '},{'prompt':'x'*1801},{'prompt':'ok','seed':True},
               {'prompt':'ok','seed':2**32},{'prompt':'ok','quality':[]},{'prompt':'ok','shape':'tall'},
               {'prompt':'ok','negative':'x'*601},{'prompt':'ok','nodes':{}})
        for x in bad:
            with self.subTest(x=x), self.assertRaises(ValueError):
                generation_options(x)

    def test_compatibility_targets_only_the_pinned_checkpoint(self):
        here = Path(__file__).resolve().parent
        model = here / 'sd_xl_base_1.0.safetensors'
        calls = []
        def original(*args, **kwargs):
            calls.append((args, kwargs))
            return 'same object'
        opening = model_read_override(original, model)
        self.assertEqual(opening(model, 'pt', device='cpu'), 'same object')
        self.assertEqual(calls[-1][1], {'device': 'cpu', 'backend': 'pread'})
        opening(here/'other.safetensors', 'pt', device='cpu')
        self.assertEqual(calls[-1][1], {'device': 'cpu'})
        opening(model, 'np', device='cpu')
        self.assertEqual(calls[-1][1], {'device': 'cpu'})
        normal = comfy_command(here, here, here, 12345, 1.0)
        safe = comfy_command(here, here, here, 12345, 1.0, safe_model_load=True)
        self.assertEqual(safe[3], '--renderer-safe-read')
        self.assertEqual(safe[:2] + safe[4:], normal)

    def test_uncertain_job_never_resubmits(self):
        def fail(_graph):
            raise Uncertain()
        with tempfile.TemporaryDirectory() as root:
            studio = Studio(Path(root), fail)
            studio.start({'prompt':'Test image'})
            until = time.monotonic()+2
            while studio.get_job()['state']=='working' and time.monotonic()<until:
                time.sleep(.01)
            self.assertEqual(studio.get_job()['state'],'uncertain')
            self.assertIsNone(studio.start({'prompt':'Should not start'}))
            self.assertEqual(studio.gallery(),[])

    def test_http_full_workflow_with_mock_comfy(self):
        with tempfile.TemporaryDirectory() as root:
            out = Path(root)
            release = threading.Event()
            submitted = []
            def render(graph):
                submitted.append(graph)
                release.wait(5)
                name = graph['9']['inputs']['filename_prefix']+'_00001_.png'
                (out/name).write_bytes(PNG)
                return name
            studio = Studio(out, render)
            with ThreadingHTTPServer(('127.0.0.1',0),handler(studio)) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                base = f'http://127.0.0.1:{server.server_port}'
                def call(path, payload=None, origin=None, **headers):
                    if payload is not None:
                        headers['Content-Type']='application/json'
                    if origin:
                        headers['Origin']=origin
                    req=request.Request(base+path,data=None if payload is None else json.dumps(payload).encode(),headers=headers)
                    try:
                        with request.urlopen(req,timeout=3) as response:
                            return response.status,response.read(),response.headers
                    except error.HTTPError as exc:
                        with exc:
                            return exc.code,exc.read(),exc.headers
                try:
                    self.assertIn(b'DragonForge ImageGen',call('/')[1])
                    self.assertEqual(call('/',Host='some-other-host')[0],403)
                    self.assertEqual(call('/api/generate',{'prompt':'A lighthouse'},'https://example.test')[0],403)
                    self.assertEqual(call('/api/generate',{'prompt':'  '},base)[0],400)
                    result=call('/api/generate',{'prompt':'A lighthouse','seed':11},base)
                    self.assertEqual(result[0],202)
                    self.assertEqual(call('/api/generate',{'prompt':'Duplicate'},base)[0],409)
                    release.set()
                    until=time.monotonic()+3
                    while True:
                        data=json.loads(call('/api/state')[1])
                        if data['job']['state']!='working' or time.monotonic()>=until: break
                        time.sleep(.01)
                    self.assertEqual(data['job']['state'],'done')
                    self.assertEqual(data['job']['seed'],11)
                    self.assertEqual(len(submitted),1)
                    name=data['job']['image']
                    self.assertEqual(data['images'],[name])
                    code,png,meta=call('/images/'+name)
                    self.assertEqual((code,png,meta.get_content_type()),(200,PNG,'image/png'))
                    self.assertEqual(call('/images/%2e%2e/studio.py')[0],404)
                    self.assertEqual(call('/runtime/render.log')[0],404)
                    self.assertEqual(Studio(out,render).gallery(),[name])
                finally:
                    release.set()
                    server.shutdown()
                    thread.join()


if __name__=='__main__':
    unittest.main()
