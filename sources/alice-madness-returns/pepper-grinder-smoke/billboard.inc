static BOOL billboard_compatible(IDirect3DDevice9 *d,const struct puff_vertex *v,UINT count)
{
    FLOAT c[5][4],axes[7][4];
    D3DVIEWPORT9 vp;
    if (!count || count%4 || !v || FAILED(device_original->GetViewport(d,&vp)) ||
        vp.X || vp.Y || vp.Width!=1280 || vp.Height!=800 ||
        FAILED(device_original->GetPixelShaderConstantF(d,0,&c[0][0],5)) ||
        c[0][0]!=0 || c[0][1]!=0 || c[0][2]!=0 || c[4][0]!=1 ||
        c[1][0]!=.5f || c[1][1]!=-.5f || fabs(c[1][2]-(.5+0.5/800))>1e-6 ||
        fabs(c[1][3]-(.5+0.5/1280))>1e-6 ||
        FAILED(device_original->GetVertexShaderConstantF(d,17,&axes[0][0],7)) ||
        axes[0][3]!=0 || axes[1][3]!=0 || axes[6][0]!=1 || axes[6][1]!=0 || axes[6][2]!=0) return FALSE;
    for (UINT i=0;i<count;i+=4) for (UINT k=1;k<4;k++)
        if (memcmp(v[i].v+10,v[i+k].v+10,3*sizeof(float))) return FALSE;
    return TRUE;
}
