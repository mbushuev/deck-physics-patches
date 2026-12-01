/* Bin camera-facing quads into 160-pixel tiles, preserving the original blend order. */
#define MAX_PUFF_TILES 40
static IDirect3DVertexBuffer9 *tile_vb;
static IDirect3DIndexBuffer9 *tile_ib;
#define MAX_PUFFS 2048
struct puff_vertex { float v[22]; };
struct puff_view {
    float c[29][4];
    double pixels, drift, axis_scale;
};
static BOOL puff_view(IDirect3DDevice9 *d, struct puff_view *view)
{
    D3DVIEWPORT9 vp;
    DWORD planes=1;
    if (FAILED(device_original->GetViewport(d,&vp)) ||
        FAILED(device_original->GetVertexShaderConstantF(d,0,&view->c[0][0],29)) ||
        FAILED(device_original->GetRenderState(d,D3DRS_CLIPPLANEENABLE,&planes)) || planes)
        return FALSE;
    float (*c)[4]=view->c;
    if (c[23][0]!=1 || c[23][1]!=0 || c[23][2]!=0 || c[17][3]!=0 || c[18][3]!=0) return FALSE;
    double axis[2][4]={{0}}, length[2]={0};
    for (int i=0;i<2;++i) for (int k=0;k<3;++k) {
        length[i]+=(double)c[17+i][k]*c[17+i][k];
        for (int j=0;j<4;++j) axis[i][j]+=(double)c[17+i][k]*c[k][j];
    }
    double a=axis[0][0]*vp.Width*.5, b=axis[1][0]*vp.Width*.5;
    double e=axis[0][1]*vp.Height*.5, f=axis[1][1]*vp.Height*.5;
    double norm=a*a+b*b+e*e+f*f, det=fabs(a*f-b*e);
    if (!(det>0 && norm>0)) return FALSE;
    // Product of singular values is |det|. Using the larger eigenvalue
    // gives a lower bound on the smaller one even for rotated sprites.
    double upper=sqrt(.5*(norm+sqrt(fmax(0,norm*norm-4*det*det))));
    view->drift=fabs(axis[0][3])+fabs(axis[1][3]);
    view->pixels=det/upper - view->drift*(vp.Width+vp.Height);
    view->axis_scale=sqrt(length[0]+length[1]);
    return view->pixels>0 && view->drift<1e-5 && view->axis_scale<2;
}
struct puff_disk {double x,y,r;};
static BOOL tile_disk_bounds(IDirect3DDevice9 *d,const struct puff_vertex *v,const WORD *ix,
                             UINT count,UINT n,struct puff_disk *disks)
{
    struct puff_view view;
    if (!n || n>MAX_PUFFS || count!=4*n || !puff_view(d,&view) || view.c[23][2]!=0) return FALSE;
    const float (*c)[4]=view.c;
    double ax[2][2]={{0}};
    for (int i=0;i<2;++i) for (int j=0;j<2;++j) for (int k=0;k<3;++k)
        ax[i][j]+=c[17+i][k]*(double)c[k][j]*(j?400:640);
    double trace=0;
    for (int i=0;i<2;++i) for (int j=0;j<2;++j) trace+=ax[i][j]*ax[i][j];
    double det=ax[0][0]*ax[1][1]-ax[0][1]*ax[1][0];
    double largest=sqrt(.5*(trace+sqrt(fmax(0,trace*trace-4*det*det))));
    static const WORD pattern[]={0,2,3,0,1,2};
    static const float corners[4][2]={{0,0},{0,1},{1,1},{1,0}};
    for (UINT q=0;q<n;q++) {
        const float *f=v[4*q].v;
        for (int k=0;k<6;k++) if (ix[6*q+k]!=4*q+pattern[k]) return FALSE;
        for (int k=0;k<4;k++) {
            const float *b=v[4*q+k].v;
            if (memcmp(b,f,14*sizeof(float)) || b[14]!=corners[k][0] || b[15]!=corners[k][1] ||
                b[20]!=b[14] || b[21]!=b[15]) return FALSE;
        }
        disks[q].r=1e30; disks[q].x=0; disks[q].y=0;
        if (f[13]==0) { disks[q].r=-1; continue; }
        if (!(f[6]>0 && f[6]==f[7])) continue;
        double center[4],clip[4]={0};
        for (int j=0;j<4;j++) center[j]=(double)c[6][j]*f[0]+(double)c[7][j]*f[1]+(double)c[8][j]*f[2]+c[9][j];
        for (int j=0;j<4;j++) for (int k=0;k<4;k++) clip[j]+=center[k]*c[k][j];
        double drift=f[6]*view.drift+.0625;
        if (!(clip[3]>drift+4)) continue;
        double radius=view.pixels*f[6]>512*(clip[3]+drift)? .53 : .708;
        disks[q].x=640*(1+clip[0]/clip[3]);
        disks[q].y=400*(1-clip[1]/clip[3]);
        disks[q].r=8+(largest*f[6]*radius+
                        (fabs(disks[q].x-640)+fabs(disks[q].y-400))*drift)/(clip[3]-drift);
    }
    return TRUE;
}

static BOOL upload_tile_buffer(IDirect3DDevice9 *d,const void *vertices,UINT bytes)
{
    if (!tile_vb && FAILED(device_original->CreateVertexBuffer(d,4*MAX_PUFFS*88,D3DUSAGE_WRITEONLY|D3DUSAGE_DYNAMIC,
                                                              0,D3DPOOL_DEFAULT,&tile_vb,NULL))) return FALSE;
    if (!tile_ib && FAILED(device_original->CreateIndexBuffer(d,MAX_PUFF_TILES*6*MAX_PUFFS*sizeof(WORD),
               D3DUSAGE_WRITEONLY|D3DUSAGE_DYNAMIC,D3DFMT_INDEX16,D3DPOOL_DEFAULT,&tile_ib,NULL))) return FALSE;
    void *ptr=NULL;
    if (FAILED(IDirect3DVertexBuffer9_Lock(tile_vb,0,bytes,&ptr,D3DLOCK_DISCARD))) return FALSE;
    memcpy(ptr,vertices,bytes);
    return SUCCEEDED(IDirect3DVertexBuffer9_Unlock(tile_vb));
}

static BOOL draw_binned(IDirect3DDevice9 *d,UINT vertices,UINT triangles,const WORD *indices,
                        const struct puff_vertex *data,HRESULT *result)
{
    static struct puff_disk disks[MAX_PUFFS];
    UINT n=triangles/2;
    UINT width=160,height=160;
    UINT columns=(1280+width-1)/width,rows=(800+height-1)/height,tile_count=columns*rows;
    RECT saved,tiles[MAX_PUFF_TILES]={0};
    DWORD scissor=0;
    UINT starts[MAX_PUFF_TILES+1];
    if (triangles%2 || vertices != n*4 || FAILED(device_original->GetScissorRect(d,&saved)) ||
        FAILED(device_original->GetRenderState(d,D3DRS_SCISSORTESTENABLE,&scissor)) ||
        !tile_disk_bounds(d,data,indices,vertices,n,disks) || !upload_tile_buffer(d,data,vertices*88)) return FALSE;
    WORD *out=NULL;
    if (FAILED(IDirect3DIndexBuffer9_Lock(tile_ib,0,tile_count*6*n*sizeof(WORD),(void **)&out,D3DLOCK_DISCARD))) return FALSE;
    UINT used=0;
    for (UINT i=0;i<tile_count;i++) {
        LONG x=(i%columns)*width,y=(i/columns)*height;
        RECT area={x,y,min(1280,x+(LONG)width),min(800,y+(LONG)height)};
        starts[i]=used;
        if (scissor && !IntersectRect(&area,&area,&saved)) continue;
        tiles[i]=area;
        for (UINT q=0;q<n;q++) {
            const struct puff_disk *b=disks+q;
            double dx=fmax(0,fmax(area.left-b->x,b->x-area.right)),dy=fmax(0,fmax(area.top-b->y,b->y-area.bottom));
            if (b->r<0 || dx*dx+dy*dy>b->r*b->r) continue;
            memcpy(out+used,indices+6*q,6*sizeof(WORD)); used+=6;
        }
    }
    starts[tile_count]=used;
    if (FAILED(IDirect3DIndexBuffer9_Unlock(tile_ib))) return FALSE;
    HRESULT hr=device_original->SetStreamSource(d,0,tile_vb,0,88);
    if (SUCCEEDED(hr)) hr=device_original->SetIndices(d,tile_ib);
    if (SUCCEEDED(hr)) hr=device_original->SetRenderState(d,D3DRS_SCISSORTESTENABLE,TRUE);
    BOOL submitted=FALSE;
    for (UINT i=0;SUCCEEDED(hr) && i<tile_count;i++) {
        if (starts[i]==starts[i+1]) continue;
        hr=device_original->SetScissorRect(d,tiles+i);
        if (SUCCEEDED(hr)) {
            submitted=TRUE;
            hr=device_original->DrawIndexedPrimitive(d,D3DPT_TRIANGLELIST,0,0,vertices,starts[i],(starts[i+1]-starts[i])/3);
        }
    }
    device_original->SetScissorRect(d,&saved);
    device_original->SetRenderState(d,D3DRS_SCISSORTESTENABLE,scissor);
    /* A completed DrawIndexedPrimitiveUP clears the index buffer and stream zero. */
    device_original->SetStreamSource(d,0,NULL,0,0);
    device_original->SetIndices(d,NULL);
    *result=hr;
    return SUCCEEDED(hr) || submitted;
}
