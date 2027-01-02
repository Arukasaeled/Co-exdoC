"""Small D3D11 full-screen pass. Windows supplies the compiler, GPU and WARP.
All immediate context calls belong to a single thread. Read the BGRA staging texture
with its native stride. Alpha drives the top-level window's hit region.
"""
import ctypes as C
from functools import lru_cache
from pathlib import Path
import sys
from PIL import Image

from prism.scene import LABEL_SIZE, SLOTS

P, U, F = C.c_void_p, C.c_uint, C.c_float
ref = C.byref
BGRA8, RGBA8, R8 = 87, 28, 61
HARDWARE, WARP = 1, 5
DO_NOT_WAIT = 0x100000
STILL_DRAWING = 0x887A000A

# Drivers usually pad staging rows. Copy them into the tightly packed DIB in
# one native call instead of crossing the Python boundary per scanline.
try:
    copy_rows = C.WinDLL("mfplat.dll",winmode=0x800).MFCopyImage  # System32
    copy_rows.argtypes = (P,C.c_long,P,C.c_long,U,U)
    copy_rows.restype = C.c_long
except (OSError,AttributeError):
    copy_rows = None  # Windows N without the Media Feature Pack


def method(obj, index, *args, result=None):
    vtable = C.cast(obj, C.POINTER(C.POINTER(P))).contents
    return C.WINFUNCTYPE(result, P, *args)(vtable[index])


def release(obj):
    if obj:
        method(obj, 2, result=U)(obj)
        obj.value = None


def checked(hr, name):
    if hr < 0:
        raise OSError(f"{name} (0x{hr & 0xffffffff:08x})")


def create(obj, index, name, *args):
    out = P()
    call = method(obj, index, *(P for _ in args), P, result=C.c_long)
    checked(call(obj, *args, ref(out)), name)
    return out


def contents(blob):
    ptr = method(blob, 3, result=P)(blob)
    length = method(blob, 4, result=C.c_size_t)(blob)
    return C.string_at(ptr, length)


@lru_cache(maxsize=2)
def compile_shader(stage):
    # Compiling the complete paint pass with D3DCompiler takes several seconds.
    # The one-file build carries device-independent Shader Model 5 bytecode.
    if getattr(sys, "frozen", False):
        return Path(__file__).with_name(f"paint.{stage.decode()}.cso").read_bytes()
    source = Path(__file__).with_name("paint.hlsl").read_bytes()
    source = source.replace(b'#include "circuit.hlsl"',Path(__file__).with_name("circuit.hlsl").read_bytes())
    compiler = C.WinDLL("d3dcompiler_47").D3DCompile
    compiler.argtypes = [P, C.c_size_t, P, P, P, P, P, U, U, P, P]
    shader, errors = P(), P()
    try:
        hr = compiler(source, len(source), b"paint.hlsl", None, None,
                      stage, stage + b"_5_0", 0, 0, ref(shader), ref(errors))
        if hr < 0 and errors:
            raise OSError(contents(errors).decode("utf8", "replace").rstrip("\0"))
        checked(hr, "D3DCompile")
        return contents(shader)
    finally:
        release(shader)
        release(errors)


class Mapped(C.Structure):
    _fields_ = [("data", P), ("pitch", U), ("depth", U)]


class Painter:
    def __init__(self, software=False):
        self.objects = []
        self.targets = []
        self.size = None
        self.atlas_key = None
        self.pending = False
        try:
            self.initialize(software)
        except Exception:
            self.close()
            raise

    def initialize(self, software):
        self.device, self.ctx = P(), P()
        dll = C.WinDLL("d3d11")
        self.dll = dll
        for driver in ([WARP] if software else [HARDWARE, WARP]):
            hr = dll.D3D11CreateDevice(None, driver, None, 32, ref(U(0xb000)), 1, 7,
                                       ref(self.device), None, ref(self.ctx))
            if hr >= 0:
                break
        checked(hr, "D3D11CreateDevice")
        self.software = driver == WARP
        self.objects.extend([self.device, self.ctx])
        # These vtable entries remain valid for this device context's lifetime.
        self.update = method(self.ctx,48,P,U,P,P,U,U)
        self.draw = method(self.ctx,13,U,U)
        self.copy = method(self.ctx,47,P,P)
        self.flush = method(self.ctx,111)
        self.map = method(self.ctx,14,P,U,U,U,P,result=C.c_long)
        self.unmap = method(self.ctx,15,P,U)
        self.mapped = Mapped()
        for stage, slot, setter in [(b"vs", 12, 11), (b"ps", 15, 9)]:
            code = compile_shader(stage)
            shader = create(self.device, slot, "CreateShader", code, len(code), None)
            self.objects.append(shader)
            method(self.ctx, setter, P, P, U)(self.ctx, shader, None, 0)
        method(self.ctx, 24, U)(self.ctx, 4)  # TRIANGLELIST
        self.params = create(self.device, 3, "CreateBuffer", (U*6)(1024, 0, 4), None)
        self.objects.append(self.params)
        method(self.ctx, 16, U, U, P)(self.ctx, 0, 1, ref(self.params))
        w,h=LABEL_SIZE
        self.glyphs = self.shader_texture(0,w,h*SLOTS,R8)
        materials=("Nocturne.png","Orbit.png","Gate.png","Inlay.png","Keycap.png","Current.webp","Pigment.webp")
        for slot,name in enumerate(materials,1):
            with Image.open(Path(__file__).parent.parent/"assets"/name) as image:
                texture=self.shader_texture(slot,*image.size,RGBA8)
                self.update(self.ctx,texture,0,None,
                    image.convert("RGBA").tobytes(),4*image.width,0)
        # Signed Euclidean distance to Nocturne's 50% contour, in half-texels
        # biased by 24. Keep coverage in the unmodified RGBA chassis texture.
        with Image.open(Path(__file__).parent.parent/"assets/Contour.png") as contour:
            texture=self.shader_texture(8,*contour.size,R8)
            self.update(self.ctx,texture,0,None,
                contour.tobytes(),contour.width,0)
        # Bilinear, clamp to edge, one mip level. Separate color, coverage and
        # metal lighting in the pixel shader so rotation never moves the cutout.
        sampler=create(self.device,23,"CreateSamplerState",(U*13)(0x15,3,3,3,0,1,1))
        self.objects.append(sampler)
        method(self.ctx,10,U,U,P)(self.ctx,0,1,ref(sampler))

    def shader_texture(self,slot,w,h,fmt):
        texture=self.texture(w,h,fmt,0,8,0)
        self.objects.append(texture)
        view = create(self.device, 7, "CreateShaderResourceView", texture, None)
        self.objects.append(view)
        method(self.ctx, 8, U, U, P)(self.ctx, slot, 1, ref(view))
        return texture

    def texture(self, w, h, fmt, usage, flags, cpu):
        desc = (U*11)(w, h, 1, 1, fmt, 1, 0, usage, flags, cpu, 0)
        return create(self.device, 5, "CreateTexture2D", desc, None)

    def resize(self, w, h):
        method(self.ctx, 33, U, P, P)(self.ctx, 0, None, None)
        while self.targets:
            release(self.targets.pop())
        self.surface = self.texture(w, h, BGRA8, 0, 32, 0)
        self.targets.append(self.surface)
        self.staging = self.texture(w, h, BGRA8, 3, 0, 0x20000)
        self.targets.append(self.staging)
        view = create(self.device, 9, "CreateRenderTargetView", self.surface, None)
        self.targets.append(view)
        method(self.ctx, 33, U, P, P)(self.ctx, 1, ref(view), None)
        method(self.ctx, 44, U, P)(self.ctx, 1, (F*6)(0, 0, w, h, 0, 1))
        self.size = w, h

    def submit(self, size, values, atlas, *, flush=False):
        if self.pending:
            raise RuntimeError("Read the submitted frame before drawing the next one")
        w, h = size
        if self.size != size:
            self.resize(w, h)
        ctx = self.ctx
        if self.atlas_key != atlas[0]:
            self.update(ctx, self.glyphs, 0, None, atlas[1], LABEL_SIZE[0], 0)
            self.atlas_key = atlas[0]
        self.update(ctx, self.params, 0, None, (F*256)(*values), 0, 0)
        self.draw(ctx, 3, 0)
        self.copy(ctx, self.staging, self.surface)
        # A blocking Map submits queued commands implicitly. Explicitly submit
        # the batch when the desktop renderer will poll the staging texture.
        if flush:
            self.flush(ctx)
        self.pending = True

    def readback(self, dest, *, wait=True):
        w, h = self.size
        ctx = self.ctx
        mapped = self.mapped
        hr = self.map(ctx, self.staging, 0, 1, 0 if wait else DO_NOT_WAIT, ref(mapped))
        if not wait and (hr & 0xffffffff) == STILL_DRAWING:
            return False
        self.pending = False
        checked(hr, "Map")
        try:
            if mapped.pitch == 4*w:
                C.memmove(dest, mapped.data, w*h*4)
            elif copy_rows:
                checked(copy_rows(dest,4*w,mapped.data,mapped.pitch,4*w,h),"MFCopyImage")
            else:
                for y in range(h):
                    C.memmove(dest + y*w*4, mapped.data + y*mapped.pitch, w*4)
        finally:
            self.unmap(ctx, self.staging, 0)
        return True

    def render(self, size, values, atlas, dest):
        self.submit(size,values,atlas)
        self.readback(dest)

    def close(self):
        for group in (self.targets, self.objects):
            while group:
                release(group.pop())
