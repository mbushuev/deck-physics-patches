"""Build the Pepper Grinder opacity texture from the installed PC game."""
import ctypes
import functools
import hashlib
import json
import math
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
MASK_HASH = "f9f3dad3e44c84b4ce9305bc094793c78cb66fa1b1ec35bad36160a563d4cca4"


def unpack_chunk(path, offset):
    with path.open("rb") as stream:
        stream.seek(offset)
        tag, block, packed, size = struct.unpack("<4I", stream.read(16))
        if tag != 0x9E2A83C1 or block not in (65536, 131072) or not 0 < size <= 4 * 1024**2:
            raise ValueError(f"Unsupported texture chunk in {path.name}")
        count = (size + block - 1) // block
        sizes = list(struct.iter_unpack("<II", stream.read(count * 8)))
        if sum(c for c, _ in sizes) != packed or sum(n for _, n in sizes) != size:
            raise ValueError(f"Invalid chunk table in {path.name}")
        decoder = ctypes.CDLL("liblzo2.so.2").lzo1x_decompress_safe
        decoder.argtypes = (ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p,
                            ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p)
        result = bytearray()
        for compressed, plain in sizes:
            if not 0 < plain <= block or not 0 < compressed <= block + 8192:
                raise ValueError(f"Invalid texture block in {path.name}")
            data = stream.read(compressed)
            if len(data) != compressed:
                raise ValueError(f"Truncated block in {path.name}")
            output = ctypes.create_string_buffer(plain)
            written = ctypes.c_size_t(plain)
            if decoder(data, len(data), output, ctypes.byref(written), None) or written.value != plain:
                raise ValueError(f"Unsupported texture compression in {path.name}")
            result.extend(output.raw)
        return result


def linear(channel):
    x = channel / 255
    return x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4


def red_channel(data, width):
    pixels = [0.] * (width * width)
    pitch = (width + 3) // 4
    for block, (endpoint_a, endpoint_b, selectors) in enumerate(struct.iter_unpack("<HHI", data)):
        a, b = endpoint_a >> 11, endpoint_b >> 11
        if width < 4:
            a, b = a * 255 / 31, b * 255 / 31
            palette = (a, b, (2*a+b)/3, (a+2*b)/3) if endpoint_a > endpoint_b else (a,b,(a+b)/2,0)
            colors = [linear(round(x)) for x in palette]
        else:
            a, b = (a << 3) | (a >> 2), (b << 3) | (b >> 2)
            palette = (a,b,(2*a+b)//3,(a+2*b)//3) if endpoint_a > endpoint_b else (a,b,(a+b)//2,0)
            colors = [linear(x) for x in palette]
        x, y = 4*(block % pitch), 4*(block // pitch)
        for j in range(min(4, width)):
            for i in range(min(4, width)):
                pixels[(y+j)*width+x+i] = colors[(selectors >> (2*(4*j+i))) & 3]
    return pixels


def resample(image, width, target):
    if width == target:
        return image
    taps = []
    for i in range(target):
        coord = (i + .5) * width / target - .5
        base = math.floor(coord)
        taps.append((base % width, (base+1) % width, coord-base))
    result = []
    for y0,y1,fy in taps:
        for x0,x1,fx in taps:
            a = image[y0*width+x0]*(1-fx) + image[y0*width+x1]*fx
            b = image[y1*width+x0]*(1-fx) + image[y1*width+x1]*fx
            result.append(a*(1-fy) + b*fy)
    return result


def encode(block):
    hi = math.ceil(255*max(block))
    lo = math.floor(255*min(block))
    palette = [hi,lo] + [((7-k)*hi+k*lo)/7 for k in range(1,7)]
    palette = [x/255 for x in palette]
    bits = 0
    for i, pixel in enumerate(block):
        index = min(range(8), key=lambda j: abs(palette[j]-pixel))
        bits |= index << (3*i)
    return bytes((hi,lo)) + bits.to_bytes(6,"little")


def build(cooked):
    chunks = functools.lru_cache(maxsize=8)(unpack_chunk)
    levels = {}
    for stage, entries in json.loads((HERE/"textures.json").read_text()).items():
        stage = int(stage)
        for mip, (file, chunk, offset, length, digest) in enumerate(entries):
            data = chunks(cooked/file, chunk)[offset:offset+length]
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"Unsupported {file} texture data (sampler {stage}, mip {mip})")
            width = max(1, 512 >> (stage-2+mip))
            levels[stage,mip] = (red_channel(data, width), width)
    mask = bytearray()
    for mip in range(10):
        w = 512 >> mip
        a,b,c = [resample(*levels[s,max(0,mip-(s-2))],w) for s in (2,3,4)]
        values = [(x+.2*y)*z for x,y,z in zip(a,b,c)]
        for y in range(0,w,4):
            for x in range(0,w,4):
                mask.extend(encode([values[min(y+j,w-1)*w+min(x+i,w-1)]
                                    for j in range(4) for i in range(4)]))
    if hashlib.sha256(mask).hexdigest() != MASK_HASH:
        raise ValueError("Generated opacity texture differs from the validated mask")
    return mask


if __name__ == "__main__":
    exe = Path(sys.argv[2]).resolve(strict=True)
    mask = build(exe.parents[2]/"AliceGame"/"CookedPC")
    (HERE/"mask-bc4.bin").write_bytes(mask)
