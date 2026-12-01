static IDirect3DBaseTexture9 *verified_mask[3];
static const char *mask_digest[] = {
    "7de643c666999c7cb9d9d1f751384da472ad13ba",
    "6693449287d650d3fad60413e5ce6f4daf2939b9",
    "57efade1f325ae844c2b2a4074b5b24aefc7babc",
};

static BOOL match_masks(IDirect3DDevice9 *d)
{
    for (unsigned i = 0; i < 3; ++i) {
        IDirect3DBaseTexture9 *base = NULL;
        if (FAILED(device_original->GetTexture(d, 2 + i, &base)) || !base)
            return FALSE;
        BOOL match = base == verified_mask[i];
        if (!match && IDirect3DBaseTexture9_GetType(base) == D3DRTYPE_TEXTURE) {
            IDirect3DTexture9 *tex = (IDirect3DTexture9 *)base;
            D3DSURFACE_DESC info;
            UINT size = 512u >> i;
            D3DLOCKED_RECT lock;
            if (SUCCEEDED(IDirect3DTexture9_GetLevelDesc(tex, 0, &info)) &&
                info.Width == size && info.Height == size && info.Format == D3DFMT_DXT1 &&
                SUCCEEDED(IDirect3DTexture9_LockRect(tex, 0, &lock, NULL, D3DLOCK_READONLY))) {
                BYTE *bytes = malloc(size*size/2);
                if (bytes) {
                    for (UINT y=0; y<size/4; ++y)
                        memcpy(bytes+y*size*2, (const BYTE *)lock.pBits+y*lock.Pitch, size*2);
                    BYTE digest[20];
                    if (BCryptHash(hash_algorithm, NULL, 0, bytes, size*size/2, digest, 20) == 0) {
                        char hex[41];
                        for (unsigned j=0; j<20; ++j) sprintf_s(hex+2*j, 41-2*j, "%02x", digest[j]);
                        match = strcmp(hex, mask_digest[i]) == 0;
                    }
                    free(bytes);
                }
                IDirect3DTexture9_UnlockRect(tex, 0);
                if (match) {
                    if (verified_mask[i]) IDirect3DBaseTexture9_Release(verified_mask[i]);
                    verified_mask[i] = base;
                    IDirect3DBaseTexture9_AddRef(base);
                }
            }
        }
        IDirect3DBaseTexture9_Release(base);
        if (!match) return FALSE;
    }
    return TRUE;
}

static BOOL same_mask_samplers(IDirect3DDevice9 *d)
{
    static const D3DSAMPLERSTATETYPE keys[]={D3DSAMP_ADDRESSU,D3DSAMP_ADDRESSV,D3DSAMP_MAGFILTER,D3DSAMP_MINFILTER,
        D3DSAMP_MIPFILTER,D3DSAMP_MIPMAPLODBIAS,D3DSAMP_MAXMIPLEVEL,D3DSAMP_MAXANISOTROPY,D3DSAMP_SRGBTEXTURE};
    for (unsigned i=0;i<_countof(keys);++i) {
        DWORD a,b,c;
        if (FAILED(device_original->GetSamplerState(d,2,keys[i],&a)) || FAILED(device_original->GetSamplerState(d,3,keys[i],&b)) ||
            FAILED(device_original->GetSamplerState(d,4,keys[i],&c)) || a!=b || a!=c) return FALSE;
    }
    DWORD wrap_u,wrap_v,mip;
    return SUCCEEDED(device_original->GetSamplerState(d,2,D3DSAMP_ADDRESSU,&wrap_u)) && wrap_u==D3DTADDRESS_WRAP &&
        SUCCEEDED(device_original->GetSamplerState(d,2,D3DSAMP_ADDRESSV,&wrap_v)) && wrap_v==D3DTADDRESS_WRAP &&
        SUCCEEDED(device_original->GetSamplerState(d,2,D3DSAMP_MIPFILTER,&mip)) && mip==D3DTEXF_POINT;
}
static BOOL cutout_material(IDirect3DDevice9 *d)
{
    D3DVIEWPORT9 vp;
    DWORD zwrite, stencil, srgb, filter, mask, blend, src, dst, op, bias, base;
    return SUCCEEDED(device_original->GetViewport(d,&vp)) && vp.Width>=1000 && vp.Height>=600 &&
        SUCCEEDED(device_original->GetRenderState(d,D3DRS_ZWRITEENABLE,&zwrite)) && !zwrite &&
        SUCCEEDED(device_original->GetRenderState(d,D3DRS_STENCILENABLE,&stencil)) && !stencil &&
        SUCCEEDED(device_original->GetRenderState(d,D3DRS_COLORWRITEENABLE,&mask)) && (mask==7 || mask==15) &&
        SUCCEEDED(device_original->GetRenderState(d,D3DRS_ALPHABLENDENABLE,&blend)) && blend &&
        SUCCEEDED(device_original->GetRenderState(d,D3DRS_SRCBLEND,&src)) && src==D3DBLEND_SRCALPHA &&
        SUCCEEDED(device_original->GetRenderState(d,D3DRS_DESTBLEND,&dst)) && dst==D3DBLEND_INVSRCALPHA &&
        SUCCEEDED(device_original->GetRenderState(d,D3DRS_BLENDOP,&op)) && op==D3DBLENDOP_ADD &&
        SUCCEEDED(device_original->GetSamplerState(d,4,D3DSAMP_SRGBTEXTURE,&srgb)) && srgb &&
        SUCCEEDED(device_original->GetSamplerState(d,4,D3DSAMP_MAGFILTER,&filter)) && filter==D3DTEXF_LINEAR &&
        SUCCEEDED(device_original->GetSamplerState(d,4,D3DSAMP_MAXMIPLEVEL,&base)) && !base &&
        SUCCEEDED(device_original->GetSamplerState(d,4,D3DSAMP_MIPMAPLODBIAS,&bias)) && !bias &&
        match_masks(d);
}

