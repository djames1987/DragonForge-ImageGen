"""Bounded controls and stock ComfyUI workflows for the local ImageGen studio."""
import math
import re
import struct
import zlib

FLUX_WEIGHTS = (
    ('diffusion_models', 'flux-2-klein-base-4b-fp8.safetensors', 4089498488),
    ('text_encoders', 'qwen_3_4b.safetensors', 8044982048),
    ('vae', 'flux2-vae.safetensors', 336211292),
)
IMAGE_NAME = re.compile(r'dfi_[0-9a-f]{24}_[0-9]{5,}_\.png')
PNG_MAGIC = b'\x89PNG\r\n\x1a\n'


def flux_available(models):
    for folder, filename, size in FLUX_WEIGHTS:
        p = models/folder/filename
        try:
            if not p.is_file() or p.stat().st_size != size:
                return False
        except OSError:
            return False
    return True


def within(val, lower, upper):
    return type(val) is int and lower <= val <= upper


def number(val, lower, upper):
    return type(val) in (int, float) and lower <= val <= upper


def controls(data):
    model = data.get('model', 'sdxl')
    if model not in ('sdxl', 'flux'):
        raise ValueError('Choose an available model.')
    quality = data.get('quality', 'quality')
    steps, guidance = data.get('steps'), data.get('guidance')
    if steps is not None and not within(steps, 8, 50):
        raise ValueError('Steps must be a whole number from 8 to 50.')
    if guidance is not None and not number(guidance, 1, 10):
        raise ValueError('Guidance must be a number from 1 to 10.')
    layout = data.get('layout', [])
    if not isinstance(layout, list) or len(layout) > 6:
        raise ValueError('Use up to six labeled layout boxes.')
    for box in layout:
        if not isinstance(box, dict) or set(box) != {'x', 'y', 'width', 'height', 'caption'}:
            raise ValueError('Invalid layout box.')
        x, y, w, h, label = (box[k] for k in ('x', 'y', 'width', 'height', 'caption'))
        if not within(x, 0, 950) or not within(y, 0, 950) or not within(w, 50, 1000) or not within(h, 50, 1000) or x+w > 1000 or y+h > 1000:
            raise ValueError('Layout boxes must fit the image and be at least 5% wide and tall.')
        if not isinstance(label, str) or not label.strip() or len(label) > 240:
            raise ValueError('Give each layout box a description of 1 to 240 characters.')
    edit = data.get('edit')
    if edit is not None:
        if not isinstance(edit, dict) or set(edit) != {'image', 'brush', 'strokes', 'strength'}:
            raise ValueError('Invalid area edit.')
        filename, brush, strokes, strength = (edit[k] for k in ('image', 'brush', 'strokes', 'strength'))
        if not isinstance(filename, str) or not IMAGE_NAME.fullmatch(filename):
            raise ValueError('Choose a saved image from this gallery.')
        if not within(brush, 20, 250) or not number(strength, 0.15, 0.95):
            raise ValueError('Check brush size and edit strength.')
        if not isinstance(strokes, list) or not 1 <= len(strokes) <= 16:
            raise ValueError('Paint the area to redo with up to 16 strokes.')
        count = 0
        for line in strokes:
            if not isinstance(line, list) or not line:
                raise ValueError('Paint an area to redo.')
            count += len(line)
            if count > 512 or any(not isinstance(p, list) or len(p) != 2 or not all(within(v, 0, 1000) for v in p) for p in line):
                raise ValueError('The painted area is too complex. Try fewer, broader strokes.')
    if model == 'flux' and (layout or edit is not None or quality == 'detail'):
        raise ValueError('Use SDXL for layout, area redo, or Extra detail.')
    if edit is not None and (layout or quality == 'detail'):
        raise ValueError('Use layout boxes or area redo one at a time, without Extra detail for area redo.')
    return model, steps, guidance, layout, edit


def node(kind, **inputs):
    return {'class_type': kind, 'inputs': inputs}


def flux_workflow(prompt, negative, size, seed, prefix, steps=None, guidance=None, compact=False):
    w, h = size
    return {
        '1':node('UNETLoader',unet_name=FLUX_WEIGHTS[0][1],weight_dtype='default'),
        '2':node('CLIPLoader',clip_name=FLUX_WEIGHTS[1][1],type='flux2',device='default'),
        '3':node('VAELoader',vae_name=FLUX_WEIGHTS[2][1]),
        '4':node('CLIPTextEncode',clip=['2',0],text=prompt),
        '5':node('CLIPTextEncode',clip=['2',0],text=negative),
        '6':node('EmptyFlux2LatentImage',width=w,height=h,batch_size=1),
        '7':node('RandomNoise',noise_seed=seed),
        '8':node('KSamplerSelect',sampler_name='euler'),
        '10':node('Flux2Scheduler',steps=steps if steps is not None else (16 if compact else 20),width=w,height=h),
        '11':node('CFGGuider',model=['1',0],positive=['4',0],negative=['5',0],cfg=guidance if guidance is not None else 5.0),
        '12':node('SamplerCustomAdvanced',noise=['7',0],guider=['11',0],sampler=['8',0],sigmas=['10',0],latent_image=['6',0]),
        '13':node('VAEDecodeTiled',samples=['12',0],vae=['3',0],tile_size=512,overlap=64,temporal_size=64,temporal_overlap=8),
        '9':node('SaveImage',images=['13',0],filename_prefix=prefix),
    }


def sdxl_layout(graph, layout):
    # Preserve full-frame attention. Cropping the denoising regions produced
    # hard joins and distorted subjects in the desktop qualification.
    size=graph['4']['inputs']
    width, height=size['width'],size['height']
    graph['19']=node('SolidMask',value=0.0,width=width,height=height)
    positive=['2',0]
    for i, box in enumerate(layout):
        n=[str(20+6*i+j) for j in range(6)]
        x,y=box['x']*width//1000,box['y']*height//1000
        w=max(1,(box['x']+box['width'])*width//1000-x)
        h=max(1,(box['y']+box['height'])*height//1000-y)
        fade=max(2,min(48,min(w,h)//6))
        graph[n[0]]=node('CLIPTextEncode',clip=['1',1],text=box['caption'].strip())
        graph[n[1]]=node('SolidMask',value=1.0,width=w,height=h)
        graph[n[2]]=node('FeatherMask',mask=[n[1],0],left=fade if x else 0,top=fade if y else 0,
                           right=fade if x+w<width else 0,bottom=fade if y+h<height else 0)
        graph[n[3]]=node('MaskComposite',destination=['19',0],source=[n[2],0],x=x,y=y,operation='add')
        graph[n[4]]=node('ConditioningSetMask',conditioning=[n[0],0],mask=[n[3],0],strength=2.5,set_cond_area='default')
        graph[n[5]]=node('ConditioningCombine',conditioning_1=positive,conditioning_2=[n[4],0])
        positive=[n[5],0]
    graph['5']['inputs']['positive']=positive
    if '7' in graph:
        graph['7']['inputs']['positive']=positive


def sdxl_edit(graph, original, mask, strength):
    del graph['4']
    graph.update({
        '20': node('LoadImage',image=original),
        '21': node('LoadImageMask',image=mask,channel='red'),
        '22': node('VAEEncodeTiled',pixels=['20',0],vae=['1',2],tile_size=512,overlap=64,temporal_size=64,temporal_overlap=8),
        '23': node('SetLatentNoiseMask',samples=['22',0],mask=['21',0]),
        '24': node('ImageCompositeMasked',destination=['20',0],source=['8',0],mask=['21',0],x=0,y=0,resize_source=False),
    })
    graph['5']['inputs'].update(latent_image=['23',0],denoise=strength)
    graph['9']['inputs']['images'] = ['24',0]


def image_dimensions(path):
    with path.open('rb') as body:
        prefix = body.read(33)
    if len(prefix)!=33 or prefix[:16]!=PNG_MAGIC+b'\0\0\0\rIHDR':
        raise ValueError('Choose a saved ImageGen PNG.')
    w,h,depth,color,*_ = struct.unpack('>2I5B',prefix[16:29])
    # Only generated 8-bit RGB files; bound decompression and preserve dimensions.
    if depth!=8 or color!=2 or not (256<=w<=1536 and 256<=h<=1536) or w%8 or h%8:
        raise ValueError('This PNG is not a supported ImageGen size or format for area redo.')
    return w,h


def mask_bytes(width, height, brush, strokes):
    buf = bytearray(width*height)
    radius = max(2,round(brush*min(width,height)/2000))
    # Feather within the brush edge without writing outside the painted region.
    inner = max(1,radius-max(2,min(10,radius//5)))
    def dab(cx,cy):
        cx,cy = round(cx),round(cy)
        for y in range(max(0,cy-radius),min(height,cy+radius+1)):
            reach = math.isqrt(radius*radius-(y-cy)**2)
            core = math.isqrt(max(0,inner*inner-(y-cy)**2))
            lo,hi = max(0,cx-reach),min(width,cx+reach+1)
            a,b = max(lo,cx-core),min(hi,cx+core+1)
            if abs(y-cy) >= inner:
                a=b=lo
            if b>a:
                buf[y*width+a:y*width+b]=b'\xff'*(b-a)
            for start,end in ((lo,a),(b,hi)):
                for x in range(start,end):
                    value=round(255*(radius-math.hypot(x-cx,y-cy))/(radius-inner))
                    idx=y*width+x
                    if value>buf[idx]:buf[idx]=min(255,value)
    for line in strokes:
        prev=None
        for x,y in line:
            point=(x*(width-1)/1000,y*(height-1)/1000)
            if prev is None:
                dab(*point)
            else:
                dx,dy=point[0]-prev[0],point[1]-prev[1]
                count=max(1,math.ceil(math.hypot(dx,dy)/max(1,radius*0.45)))
                for step in range(1,count+1):
                    dab(prev[0]+dx*step/count,prev[1]+dy*step/count)
            prev=point
    def png_chunk(tag,data):
        return struct.pack('>I',len(data))+tag+data+struct.pack('>I',zlib.crc32(tag+data))
    return (PNG_MAGIC+png_chunk(b'IHDR',struct.pack('>2I5B',width,height,8,0,0,0,0))
            +png_chunk(b'IDAT',zlib.compress(b''.join(b'\0'+buf[i:i+width] for i in range(0,len(buf),width))))
            +png_chunk(b'IEND',b''))
