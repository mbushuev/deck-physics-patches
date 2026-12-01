/* D3D9 material specialization for Alice's Pepper Grinder. */
#define COBJMACROS
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <bcrypt.h>
#include <d3d9.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static BCRYPT_ALG_HANDLE hash_algorithm;
static const IDirect3DDevice9Vtbl *device_original;
static IDirect3DDevice9 *active_device;
static IDirect3DDevice9Vtbl saved_device;
static IDirect3D9Vtbl saved_api;
static const IDirect3D9Vtbl *api_original;
static const IDirect3DDevice9Vtbl *installed_device_table;
static IDirect3DTexture9 *opacity;
static IDirect3DPixelShader9 *matched_ps, *compact_ps, *early_ps;
static IDirect3DVertexShader9 *matched_vs, *billboard_vs;
static BOOL clearing;

/* Optional one-line milestones for validating a packaged renderer on the Deck. */
static void milestone(unsigned flag, const char *name)
{
    static unsigned seen;
    if (seen & flag) return;
    seen |= flag;
    wchar_t file[2048];
    DWORD length=GetEnvironmentVariableW(L"DECK_PHYSICS_SMOKE_LOG",file,_countof(file));
    if (!length || length>=_countof(file)) return;
    HANDLE log=CreateFileW(file,FILE_APPEND_DATA,FILE_SHARE_READ|FILE_SHARE_WRITE,NULL,OPEN_ALWAYS,FILE_ATTRIBUTE_NORMAL,NULL);
    if (log==INVALID_HANDLE_VALUE) return;
    DWORD written;
    WriteFile(log,name,(DWORD)strlen(name),&written,NULL);
    CloseHandle(log);
}

#include "material.inc"
#include "match.inc"
#include "tiles.inc"
#include "billboard.inc"

#define DROP(type, value) do { if (value) { type *old = value; value = NULL; IUnknown_Release((IUnknown *)old); } } while (0)

static void clear_resources(void)
{
    if (clearing) return;
    clearing = TRUE;
    DROP(IDirect3DIndexBuffer9, tile_ib);
    DROP(IDirect3DVertexBuffer9, tile_vb);
    DROP(IDirect3DTexture9, opacity);
    DROP(IDirect3DPixelShader9, matched_ps);
    DROP(IDirect3DPixelShader9, compact_ps);
    DROP(IDirect3DPixelShader9, early_ps);
    DROP(IDirect3DVertexShader9, matched_vs);
    DROP(IDirect3DVertexShader9, billboard_vs);
    for (unsigned i=0; i<3; i++) DROP(IDirect3DBaseTexture9, verified_mask[i]);
    clearing = FALSE;
}

static BOOL upload_mask(IDirect3DDevice9 *d)
{
    if (opacity) return TRUE;
    wchar_t file[2048];
    DWORD length = GetEnvironmentVariableW(L"DECK_PHYSICS_SMOKE_MASK",file+2,_countof(file)-2);
    if (!length || length>=_countof(file)-2 || file[2]!=L'/') return FALSE;
    file[0]=L'Z'; file[1]=L':';
    FILE *stream;
    if (_wfopen_s(&stream,file,L"rb")) return FALSE;
    IDirect3DTexture9 *texture=NULL;
    BOOL ok=SUCCEEDED(device_original->CreateTexture(d,512,512,10,0,
        (D3DFORMAT)MAKEFOURCC('A','T','I','1'),D3DPOOL_MANAGED,&texture,NULL));
    for (UINT level=0; ok && level<10; level++) {
        UINT rows=((512u>>level)+3)/4;
        D3DLOCKED_RECT lock;
        ok=SUCCEEDED(IDirect3DTexture9_LockRect(texture,level,&lock,NULL,0));
        if (ok) {
            /* DXVK stores ATI1 as tightly packed BC4 even when LockRect reports a legacy pitch. */
            size_t bytes=(size_t)rows*rows*8;
            ok=fread(lock.pBits,1,bytes,stream)==bytes;
            if (FAILED(IDirect3DTexture9_UnlockRect(texture,level))) ok=FALSE;
        }
    }
    ok=ok && fgetc(stream)==EOF;
    fclose(stream);
    if (!ok) { DROP(IDirect3DTexture9,texture); return FALSE; }
    milestone(32,"opacity loaded\n");
    opacity=texture;
    return TRUE;
}

static BOOL digest_matches(const DWORD *code, UINT size, const BYTE *expected)
{
    BYTE hash[20];
    return BCryptHash(hash_algorithm,NULL,0,(BYTE *)code,size,hash,sizeof(hash))==0 &&
           memcmp(hash,expected,sizeof(hash))==0;
}

static BOOL shaders_match(IDirect3DDevice9 *d, IDirect3DPixelShader9 *ps, IDirect3DVertexShader9 *vs)
{
    static const BYTE pixel_id[20]={0xb4,0xa8,0x28,0xa3,0x22,0x9c,0x6f,0x59,0x92,0x7c,0x06,0x42,0x84,0x22,0xd5,0x6c,0x4e,0xed,0xb4,0x54};
    static const BYTE vertex_id[20]={0xe8,0x18,0xfb,0x77,0xbf,0x9b,0xd5,0xd1,0x10,0xfe,0xe0,0x7f,0x62,0x84,0x1f,0xaa,0xef,0x8b,0xea,0x69};
    if (!ps || !vs) return FALSE;
    if (matched_ps && matched_ps!=ps) return FALSE;
    if (matched_vs && matched_vs!=vs) return FALSE;
    if (!matched_ps) {
        DWORD code[311], program[146];
        UINT size=sizeof(code);
        if (FAILED(IDirect3DPixelShader9_GetFunction(ps,code,&size)) || size!=sizeof(code) ||
            !digest_matches(code,size,pixel_id)) return FALSE;
        milestone(4,"pixel shader matched\n");
        make_compact(code,program);
        if (FAILED(device_original->CreatePixelShader(d,program,&compact_ps))) return FALSE;
        make_early(code,program);
        if (FAILED(device_original->CreatePixelShader(d,program,&early_ps))) {
            DROP(IDirect3DPixelShader9,compact_ps); return FALSE;
        }
        IDirect3DPixelShader9_AddRef(ps);
        matched_ps=ps;
    }
    if (!matched_vs) {
        DWORD code[816], program[281];
        UINT size=sizeof(code);
        if (FAILED(IDirect3DVertexShader9_GetFunction(vs,code,&size)) || size!=sizeof(code) ||
            !digest_matches(code,size,vertex_id)) return FALSE;
        milestone(8,"vertex shader matched\n");
        make_billboard(code,program);
        if (FAILED(device_original->CreateVertexShader(d,program,&billboard_vs))) return FALSE;
        IDirect3DVertexShader9_AddRef(vs);
        matched_vs=vs;
    }
    return TRUE;
}

static HRESULT WINAPI draw_up(IDirect3DDevice9 *d,D3DPRIMITIVETYPE kind,UINT first,UINT vertices,
                              UINT triangles,const void *indices,D3DFORMAT format,const void *data,UINT stride)
{
    HRESULT result=D3D_OK;
    BOOL handled=FALSE;
    if (d==active_device && kind==D3DPT_TRIANGLELIST && !first && stride==sizeof(struct puff_vertex) &&
        format==D3DFMT_INDEX16 && indices && data && triangles && triangles<=8192) {
        milestone(2,"particle draw observed\n");
        IDirect3DPixelShader9 *ps=NULL;
        IDirect3DVertexShader9 *vs=NULL;
        if (SUCCEEDED(device_original->GetPixelShader(d,&ps)) && SUCCEEDED(device_original->GetVertexShader(d,&vs)) &&
            shaders_match(d,ps,vs) && cutout_material(d) && same_mask_samplers(d) && upload_mask(d)) {
            if (SUCCEEDED(device_original->SetTexture(d,2,(IDirect3DBaseTexture9 *)opacity)) &&
                SUCCEEDED(device_original->SetSamplerState(d,2,D3DSAMP_SRGBTEXTURE,0))) {
                float stereo[4];
                if (triangles>=200 && SUCCEEDED(device_original->GetPixelShaderConstantF(d,3,stereo,1)) &&
                    stereo[0]==0 && billboard_compatible(d,data,vertices) &&
                    SUCCEEDED(device_original->SetPixelShader(d,early_ps)) &&
                    SUCCEEDED(device_original->SetVertexShader(d,billboard_vs)))
                    handled=draw_binned(d,vertices,triangles,indices,data,&result);
                device_original->SetVertexShader(d,vs);
                if (handled && SUCCEEDED(result)) milestone(64,"tiled smoke drawn\n");
                if (!handled && SUCCEEDED(device_original->SetPixelShader(d,compact_ps))) {
                    result=device_original->DrawIndexedPrimitiveUP(d,kind,first,vertices,triangles,indices,format,data,stride);
                    handled=TRUE;
                    if (SUCCEEDED(result)) milestone(128,"compact smoke drawn\n");
                }
            }
            device_original->SetTexture(d,2,verified_mask[0]);
            device_original->SetSamplerState(d,2,D3DSAMP_SRGBTEXTURE,TRUE);
            device_original->SetPixelShader(d,ps);
        }
        if (vs) IDirect3DVertexShader9_Release(vs);
        if (ps) IDirect3DPixelShader9_Release(ps);
    }
    return handled?result:device_original->DrawIndexedPrimitiveUP(d,kind,first,vertices,triangles,indices,format,data,stride);
}

static HRESULT WINAPI reset(IDirect3DDevice9 *d,D3DPRESENT_PARAMETERS *params)
{
    if (d==active_device) clear_resources();
    return device_original->Reset(d,params);
}

static ULONG WINAPI release_device(IDirect3DDevice9 *d)
{
    /* Drop resource references before releasing the owning device. */
    if (d==active_device) clear_resources();
    ULONG count=device_original->Release(d);
    if (!count && d==active_device) active_device=NULL;
    return count;
}

static HRESULT WINAPI create_device(IDirect3D9 *api,UINT adapter,D3DDEVTYPE type,HWND win,
                                    DWORD behavior,D3DPRESENT_PARAMETERS *params,IDirect3DDevice9 **out)
{
    HRESULT hr=api_original->CreateDevice(api,adapter,type,win,behavior,params,out);
    if (FAILED(hr) || !out || !*out || active_device) return hr;
    IDirect3DDevice9 *d=*out;
    if (!installed_device_table) {
        IDirect3DDevice9Vtbl *methods=(IDirect3DDevice9Vtbl *)d->lpVtbl;
        DWORD old, ignored;
        if (!VirtualProtect(methods,sizeof(*methods),PAGE_READWRITE,&old)) return hr;
        saved_device=*methods;
        device_original=&saved_device;
        installed_device_table=methods;
        methods->DrawIndexedPrimitiveUP=draw_up;
        methods->Reset=reset;
        methods->Release=release_device;
        VirtualProtect(methods,sizeof(*methods),old,&ignored);
    }
    if (d->lpVtbl==installed_device_table) {
        active_device=d;
        milestone(1,"device ready\n");
    }
    return hr;
}

IDirect3D9 *WINAPI pepper_create9(UINT version)
{
    typedef IDirect3D9 *(WINAPI *Create9)(UINT);
    HMODULE dxvk=GetModuleHandleW(L"alice_dxvk_d3d9.dll");
    if (!dxvk) dxvk=LoadLibraryW(L"alice_dxvk_d3d9.dll");
    Create9 create=dxvk?(Create9)(void *)GetProcAddress(dxvk,"Direct3DCreate9"):NULL;
    IDirect3D9 *api=create?create(version):NULL;
    if (!api || api_original) return api;
    if (!hash_algorithm && BCryptOpenAlgorithmProvider(&hash_algorithm,BCRYPT_SHA1_ALGORITHM,NULL,0)) return api;
    /* DXVK uses additional virtual methods internally. Keep its original tables intact
       apart from the public D3D9 entries used by this material. */
    IDirect3D9Vtbl *methods=(IDirect3D9Vtbl *)api->lpVtbl;
    DWORD old, ignored;
    if (VirtualProtect(methods,sizeof(*methods),PAGE_READWRITE,&old)) {
        saved_api=*methods;
        api_original=&saved_api;
        methods->CreateDevice=create_device;
        VirtualProtect(methods,sizeof(*methods),old,&ignored);
    }
    return api;
}
