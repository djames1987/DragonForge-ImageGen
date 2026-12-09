import struct
import tempfile
import time
import unittest
import zlib
from pathlib import Path

import controls
from studio import Studio, Uncertain, generation_options, workflow


def mask_pixels(png):
    block = png.index(b'IDAT')
    n = int.from_bytes(png[block-4:block], 'big')
    return zlib.decompress(png[block+4:block+4+n])


class ControlTests(unittest.TestCase):
    def test_flux_pipeline_and_existing_defaults(self):
        base = generation_options({'prompt':'Blue sky','seed':34})
        self.assertEqual(workflow(base, 'base')['5']['inputs']['steps'],32)
        cfg = controls.controls({'model':'flux','steps':22,'guidance':4.5})
        g = workflow(base, 'flux', cfg)
        self.assertEqual(g['1']['inputs']['unet_name'],controls.FLUX_WEIGHTS[0][1])
        self.assertEqual(g['10']['inputs'],{'steps':22,'width':1024,'height':1024})
        self.assertEqual(g['11']['inputs']['cfg'],4.5)
        self.assertEqual(g['7']['inputs']['noise_seed'],34)
        self.assertEqual(g['9']['inputs']['filename_prefix'],'flux')
        with tempfile.TemporaryDirectory() as root:
            s=Studio(Path(root),None)
            with self.assertRaisesRegex(ValueError,'not installed'):
                s.start({'prompt':'A', 'model':'flux'})
            self.assertIsNone(s.get_job())

    def test_controls_bounds_and_exclusive_modes(self):
        valid = dict(caption='mug',x=100,y=200,width=350,height=500)
        edit = {'image':'dfi_'+'a'*24+'_00001_.png','brush':100,'strokes':[[[500,500]]],'strength':0.8}
        for bad in ({'model':[]},{'steps':True},{'steps':51},{'guidance':float('inf')},
                    {'guidance':float('nan')},{'layout':[{**valid,'width':950}]},{'layout':[{**valid,'caption':' '}]},
                    {'layout':[valid]*7},{'layout':[valid],'model':'flux'},{'model':'flux','quality':'detail'},
                    {'edit':edit,'quality':'detail'},{'edit':edit,'layout':[valid]},
                    {'edit':{**edit,'image':'../outside.png'}},{'edit':{**edit,'brush':True}},
                    {'edit':{**edit,'strokes':[[[500,500]]*513]}},{'edit':{**edit,'strokes':[[[1001,0]]]}},
                    {'edit':{**edit,'strokes':[[]]}},{'edit':{**edit,'strength':0}},{'edit':edit,'model':'flux'}):
            with self.subTest(bad=str(bad)[:200]),self.assertRaises(ValueError):
                controls.controls(bad)
        g=workflow(generation_options({'prompt':'An image','seed':1}), 'result', controls.controls({'layout':[valid],'steps':12,'guidance':7}))
        self.assertEqual(g['20']['inputs']['text'],'mug')
        self.assertEqual(g['23']['inputs']['x'],102)
        self.assertEqual(g['24']['inputs']['set_cond_area'],'default')
        self.assertEqual(g['22']['class_type'],'FeatherMask')
        self.assertEqual(g['5']['inputs']['positive'],['25',0])
        self.assertEqual(g['5']['inputs']['steps'],12)
        self.assertEqual(g['5']['inputs']['cfg'],7)

    def test_mask_bounds_and_pixel_feather(self):
        w,h=768,672
        png=controls.mask_bytes(w,h,100,[[[500,500],[700,500]]])
        self.assertTrue(png.startswith(controls.PNG_MAGIC))
        self.assertEqual(struct.unpack('>2I',png[16:24]),(w,h))
        raw=mask_pixels(png)
        self.assertEqual(len(raw),h*(w+1))
        self.assertEqual(raw[(w+1)*336+385],255)
        self.assertEqual(raw[(w+1)*336+540],255)
        self.assertEqual(raw[(w+1)*2+2],0)
        self.assertTrue(any(0<x<255 for x in raw))

    def test_area_redo_never_overwrites_gallery_original(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root)
            private=root/'inputs'; private.mkdir()
            src=root/('dfi_'+'a'*24+'_00001_.png')
            # Exercise the header gate and staging, using a fake renderer below.
            source=controls.PNG_MAGIC+struct.pack('>I4s2I5BI',13,b'IHDR',768,768,8,2,0,0,0,0)
            src.write_bytes(source)
            edit={'image':src.name,'brush':120,'strokes':[[[500,500]]],'strength':0.6}
            def probe(graph):
                self.assertEqual(graph['5']['inputs']['denoise'],0.6)
                self.assertEqual(graph['24']['inputs']['destination'],['20',0])
                self.assertEqual(graph['9']['inputs']['images'],['24',0])
                orig=private/graph['20']['inputs']['image']
                self.assertEqual(orig.read_bytes(),source)
                self.assertTrue((private/graph['21']['inputs']['image']).is_file())
                prefix=graph['9']['inputs']['filename_prefix']
                output=root/(prefix+'_00001_.png')
                output.write_bytes(b'intentionally distinct simulated result')
                return output.name
            studio=Studio(root,probe,private)
            studio.start({'prompt':'Draw a cup','edit':edit})
            for _ in range(100):
                if studio.get_job()['state']!='working' and not list(private.iterdir()):
                    break
                time.sleep(.02)
            self.assertEqual(studio.get_job()['state'],'done')
            self.assertNotEqual(studio.get_job()['image'],src.name)
            self.assertEqual(src.read_bytes(),source)
            self.assertEqual(list(private.iterdir()),[])
            def interrupted(graph):
                raise Uncertain()
            other=Studio(root,interrupted,private)
            other.start({'prompt':'Draw a plant','edit':edit})
            for _ in range(100):
                if other.get_job()['state']!='working':break
                time.sleep(.02)
            self.assertEqual(other.get_job()['state'],'uncertain')
            self.assertEqual(len(list(private.iterdir())),2)
            self.assertIsNone(other.start({'prompt':'A duplicate'}))
            self.assertEqual(src.read_bytes(),source)
