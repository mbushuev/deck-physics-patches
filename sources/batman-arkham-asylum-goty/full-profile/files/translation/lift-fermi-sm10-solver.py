from collections import Counter
from pathlib import Path
import json
import re
import struct
import sys

DIMENSIONS = {0x08: '%ntid.x', 0x14: '%nctaid.x', 0x18: '%nctaid.y', 0x1c: '%nctaid.z'}
SPECIAL = {'SR_Tid_X': '%tid.x', 'SR_CTAid_X': '%ctaid.x', 'SR_Tid_Y': '%tid.y', 'SR_Tid_Z': '%tid.z'}
INSTRUCTION = re.compile(r'/\*([0-9a-f]+)\*/\s*/\*0x[0-9a-f]+\*/\s+([^;]+);')
REG = re.compile(r'R([0-9]+)$')
PARAM = re.compile(r'c\s*\[(0x[0-9a-f]+)\]\s*\[(0x[0-9a-f]+)\]$')
MEM = re.compile(r'\[(R[0-9]+)(?:\+(0x[0-9a-f]+))?\]$')

def string_at(data,offset):
    return data[offset:data.index(b'\0',offset)].decode('ascii')

def elf_sections(path):
    image=path.read_bytes()
    if image[:6]!=b'\x7fELF\x01\x01':
        raise ValueError('Expected a little-endian ELF32')
    offset,=struct.unpack_from('<I',image,32)
    size,count,strings=struct.unpack_from('<HHH',image,46)
    sections=[struct.unpack_from('<10I',image,offset+i*size) for i in range(count)]
    def segment(row):
        return image[row[4]:row[4]+row[5]]
    names=segment(sections[strings])
    return {string_at(names,row[0]):segment(row) for row in sections}

def parameter_metadata(info):
    attr={}
    at=0
    while at<len(info):
        fmt,tag,n=struct.unpack_from('<BBH',info,at)
        if fmt!=4 or at+4+n>len(info):
            raise ValueError('Unexpected Fermi metadata format')
        attr.setdefault(tag,[]).append(info[at+4:at+4+n])
        at+=4+n
    return attr

def elf_metadata(path):
    contents=elf_sections(path)
    names=[name[6:] for name in contents if name.startswith('.text.')]
    if len(names)!=1 or not names[0].startswith('_Z22KernelRigidBodySolverD'):
        raise ValueError('Expected the single SM 1.0 rigid-body solver kernel')
    kernel=names[0]
    count=len(contents['.text.'+kernel])//8
    if count not in (424,585):
        raise ValueError('Unexpected machine code size')
    sm11=count==585
    info=contents['.nv.info.'+kernel]
    attr=parameter_metadata(info)
    arguments=tuple(x[0] for x in struct.iter_unpack('<I',attr[0x0c][0]))
    _,base,span=struct.unpack('<IHH',attr[0x0a][0])
    expected=(0,8,16,24,32,40,44,48,52,60,68,76,84,92) if sm11 else (0,8,16,24,32,40,44,48,56,64,72,80,88)
    if base!=0x20 or span!=(100 if sm11 else 96) or arguments!=expected:
        raise ValueError('Unsupported solver ABI')
    c16=contents.get('.nv.constant16.'+kernel,b'')
    if sm11 and c16!=b'\x01\x00\x00\x00':
        raise ValueError('Unexpected static constant')
    table=list(struct.iter_unpack('<IIIBBH',contents['.symtab']))
    tex={binding:string_at(contents['.strtab'],table[symbol][0])
         for symbol,binding in struct.iter_unpack('<II',contents['.nv.images.'+kernel])}
    if sorted(tex)!=list(range(9)) or len(contents['.nv.constant2'])!=28:
        raise ValueError('Unexpected resource layout')
    return dict(kernel=kernel,base=base,span=span,args=arguments,textures=tex,constant_size=28,sm11=sm11,count=count)

def parse(sass,kernel,count):
    if 'Function : '+kernel not in sass:
        raise ValueError('SASS and ELF symbols disagree')
    instructions=[]
    for address,stmt in INSTRUCTION.findall(sass):
        fields=stmt.split(None,2)
        pred=''
        if fields[0].startswith('@'):
            pred=fields[0][1:]
            op=fields[1]
            args=fields[2] if len(fields)>2 else ''
        else:
            op=fields[0]
            args=stmt[len(op):].strip()
        parts=[item.strip() for item in args.split(',')] if args else []
        instructions.append((int(address,16),pred,op,parts))
    if [r[0] for r in instructions]!=list(range(0,count*8,8)):
        raise ValueError('Could not account for every instruction')
    return instructions

def register(name):
    m=REG.fullmatch(name)
    if not m:
        raise ValueError(f'Unexpected register {name}')
    return '%r'+m[1]

def as_pred(name):
    negative=name.startswith('!')
    name=name.lstrip('!')
    if name=='pt':
        return '%never' if negative else '%always'
    if not re.fullmatch('P[0-6]',name) or negative:
        raise ValueError(f'Unexpected predicate {name}')
    return '%p'+name[1:]

def as_mem(name):
    m=MEM.fullmatch(name)
    if not m:
        raise ValueError(f'Unexpected global address {name}')
    return '['+register(m[1])+('+'+m[2] if m[2] else '')+']'

class Instruction:
    def __init__(self,abi):
        self.abi=abi
        self.lines=[]
        self.scratch=0

    def emit(self,command):
        self.lines.append('    '+command+';')

    def temporary(self):
        self.scratch+=1
        if self.scratch>8:
            raise ValueError('Instruction exceeds scratch space')
        return '%t'+str(self.scratch-1)

    def read(self,operand,floating=False,full_immediate=False):
        neg=operand.startswith('-')
        absolute=operand.startswith('|') and operand.endswith('|')
        plain=operand[1:] if neg else (operand[1:-1] if absolute else operand)
        if plain=='RZ':
            value='0f00000000' if floating else '0'
        elif REG.fullmatch(plain):
            value=register(plain)
        elif plain.startswith('0x'):
            number=int(plain,16)
            if floating:
                if number>=1<<20:
                    raise ValueError(f'Invalid 20-bit float immediate {plain}')
                value=f'0f{number << 12:08x}'
            else:
                if not full_immediate and 0x80000<=number<0x100000:
                    number-=1<<20
                value=f'0x{number & 0xffffffff:08x}'
        elif plain.startswith('c'):
            bank=PARAM.fullmatch(plain)
            if not bank:
                raise ValueError(f'Unknown constant operand {plain}')
            section,offset=(int(k,16) for k in bank.groups())
            value=self.temporary()
            if section==0 and offset in DIMENSIONS:
                self.emit(f'mov.u32 {value}, {DIMENSIONS[offset]}')
            elif section==0 and self.abi['base']<=offset<self.abi['base']+self.abi['span']:
                param=offset-self.abi['base']
                argument=max(x for x in self.abi['args'] if x<=param)
                extra=param-argument
                loc=f'arg{argument:x}'+(f'+{extra}' if extra else '')
                self.emit(f'ld.param.u32 {value}, [{loc}]')
            elif section==0x10 and offset==0 and (self.abi['sm11'] or 'fixed_constant_16' in self.abi):
                self.emit(f"mov.b32 {value}, {self.abi.get('fixed_constant_16', 1)}")
            elif section==2 and offset<28 and offset%4==0:
                self.emit(f'ld.const.u32 {value}, [cParams+{offset}]')
            else:
                raise ValueError(f'Unmapped constant 0x{section:x}:0x{offset:x}')
        else:
            raise ValueError(f'Unexpected value {operand}')
        if neg or absolute:
            destination=self.temporary()
            op=('abs.ftz.f32' if absolute else 'neg.ftz.f32') if floating else 'neg.s32'
            self.emit(f'{op} {destination}, {value}')
            value=destination
        return value

    def operands(self,args,fp=False,wide=False):
        return ', '.join(self.read(x,fp,wide) for x in args)

    def translate(self,op,args):
        if op=='NOP' and args==['CC.T']:
            return
        if op=='EXIT' and not args:
            self.emit('ret')
            return
        if op.startswith('PSETP.'):
            _,first,second=op.split('.')
            out,other,gate,a,b=args
            if other!='pt' or first not in ('AND','OR') or second!='AND':
                raise ValueError(op)
            self.emit(f'{first.lower()}.pred %pred_tmp, {as_pred(a)}, {as_pred(b)}')
            self.emit(f'and.pred {as_pred(out)}, %pred_tmp, {as_pred(gate)}')
            return
        if op.startswith(('FSETP.','ISETP.')):
            kind,*options=op.split('.')
            compare=options[0].lower()
            out,other,lhs,rhs,gate=args
            if other!='pt' or options[-1]!='AND':
                raise ValueError(op)
            fp=kind=='FSETP'
            ty=('ftz.f32' if fp else ('u32' if 'U32' in options else 's32'))
            inputs=self.operands((lhs,rhs),fp)
            dst=as_pred(out) if gate=='pt' else '%pred_tmp'
            self.emit(f'setp.{compare}.{ty} {dst}, {inputs}')
            if gate!='pt':
                self.emit(f'and.pred {as_pred(out)}, %pred_tmp, {as_pred(gate)}')
            return
        if op=='BAR.RED.POPC' and args==['RZ','RZ']:
            self.emit('bar.sync 0')
            return
        if op in ('LDLK','STUL'):
            if not self.abi['sm11']:
                raise ValueError(op)
            # The host parameters taking this alternative are CUDA global
            # pointers. A shared-memory lock path is outside this port's ABI.
            self.emit('trap')
            return
        if op in ('STL','LDL'):
            location,reg=args if op=='STL' else reversed(args)
            if not self.abi['sm11'] or location!='[0x0]':
                raise ValueError(args)
            dst,src=('%spill0',register(reg)) if op=='STL' else (register(reg),'%spill0')
            self.emit(f'mov.b32 {dst}, {src}')
            return
        if op in ('ATOM.INC','RED.INC'):
            if op=='ATOM.INC':
                out,addr,limit=args
                dst=register(out)
            else:
                addr,limit=args
                dst=self.temporary()
            limit=self.read(limit)
            self.emit('membar.gl')
            self.emit(f'atom.global.inc.u32 {dst}, {as_mem(addr)}, {limit}')
            return
        if op.startswith('ST'):
            addr,value=args
            self.emit(f'st.global.u32 {as_mem(addr)}, {self.read(value)}')
            return
        if op.startswith(('LD','LDU')):
            out,addr=args
            location=as_mem(addr)
            if op in ('LD.128','LD.64'):
                count=4 if op=='LD.128' else 2
                base=int(REG.fullmatch(out)[1])
                places=', '.join(f'%r{i}' for i in range(base,base+count))
                self.emit(f'ld.global.v{count}.u32 {{{places}}}, {location}')
            elif op=='LD.CV':
                self.emit(f'ld.volatile.global.u32 {register(out)}, {location}')
            elif op in ('LD','LDU','LD.U16'):
                self.emit(f'ld.global.{("u16" if op=="LD.U16" else "u32")} {register(out)}, {location}')
            else:
                raise ValueError(op)
            return
        if op=='TLD.LZ.T':
            out,index,binding,dimension,mask=args
            mask=int(mask,16)
            if dimension!='1D' or mask not in (1,7):
                raise ValueError(f'Unhandled texture {args}')
            texture=self.abi['textures'][int(binding,16)]
            self.emit(f'tex.1d.v4.f32.s32 {{%tex0,%tex1,%tex2,%tex3}}, [{texture},{{{register(index)}}}]')
            base=int(REG.fullmatch(out)[1])
            for i in range(mask.bit_count()):
                self.emit(f'mov.b32 %r{base+i}, %tex{i}')
            return
        if op=='S2R':
            out,name=args
            self.emit(f'mov.u32 {register(out)}, {SPECIAL[name]}')
            return

        out,*remaining=args
        dest=register(out)
        if op in ('FADD.FTZ','FMUL.FTZ','FFMA.FTZ'):
            instruction={'FADD.FTZ':'add.ftz.f32','FMUL.FTZ':'mul.ftz.f32','FFMA.FTZ':'fma.rn.ftz.f32'}[op]
            values=self.operands(remaining,True)
            self.emit(f'{instruction} {dest}, {values}')
        elif op=='FMNMX.FTZ':
            lhs,rhs,condition=remaining
            if condition not in ('pt','!pt'):
                raise ValueError(op)
            values=self.operands((lhs,rhs),True)
            self.emit(f'{"min" if condition=="pt" else "max"}.ftz.f32 {dest}, {values}')
        elif op=='MUFU.RCP':
            value=self.read(remaining[0],True)
            self.emit(f'rcp.approx.ftz.f32 {dest}, {value}')
        elif op=='F2F.FTZ.PASS':
            if not remaining[0].startswith(('-', '|')):
                raise ValueError(op)
            value=self.read(remaining[0],True)
            self.emit(f'mov.b32 {dest}, {value}')
        elif op in ('MOV','MOV32I','IADD','IMAD.U32.U32','IMUL.U32.U32','SHL','LOP32I.AND','LOP.AND'):
            conversions={'MOV':'mov.b32','MOV32I':'mov.b32','IADD':'add.u32','IMAD.U32.U32':'mad.lo.u32',
                      'IMUL.U32.U32':'mul.lo.u32','SHL':'shl.b32','LOP32I.AND':'and.b32','LOP.AND':'and.b32'}
            values=self.operands(remaining,wide=op in ('MOV32I','LOP32I.AND'))
            self.emit(f'{conversions[op]} {dest}, {values}')
        elif op.startswith('I2I.') and op in ('I2I.U16.U32','I2I.U32.U16'):
            value=self.read(remaining[0])
            self.emit(f'and.b32 {dest}, {value}, 65535')
        elif op=='ISCADD':
            lhs,rhs,shift=remaining
            lhs,rhs=self.read(lhs),self.read(rhs)
            shifted=self.temporary()
            self.emit(f'shl.b32 {shifted}, {lhs}, {shift}')
            self.emit(f'add.u32 {dest}, {shifted}, {rhs}')
        elif op=='SEL':
            a,b,p=remaining
            values=self.operands((a,b))
            self.emit(f'selp.b32 {dest}, {values}, {as_pred(p)}')
        else:
            raise ValueError(op)

def lift(abi,instructions,ordered_diagnostic=False,split_iteration=False,
         instruction_class=Instruction):
    symbols='\n'.join('.global .texref '+name+';' for _,name in sorted(abi['textures'].items()))
    ends=(*abi['args'][1:],abi['span'])
    params=',\n    '.join(f'.param .align 4 .b8 arg{start:x}[{end-start}]' for start,end in zip(abi['args'],ends))
    if split_iteration:
        if not abi['sm11']:
            raise ValueError('Split dispatch is for SM 1.1')
        # Keep the original per-thread setup and per-contact iteration.
        # Zeroing the counters and the grid rendezvous move to the launch queue.
        instructions=[row for row in instructions if row[0]<0xd8 or 0x358<=row[0]<0x1030]
        instructions.append((0x1030,'','EXIT',[]))
        params+=',\n    .param .u32 launch_iteration'
    source=[
        '.version 6.4','.target sm_50','.address_size 32','',
        abi.get('constant_declaration','.visible .const .align 4 .b8 cParams[28];'),symbols,'',
        f'.visible .entry {abi["kernel"]}(\n    {params}\n) {{',
        '    .reg .b32 %r<64>;',
        '    .reg .b32 %t<8>;',
        '    .reg .f32 %tex<4>;',
        '    .reg .pred %p<7>;',
        '    .reg .pred %always, %never, %pred_tmp;',
        '    setp.eq.u32 %always, 0, 0;',
        '    not.pred %never, %always;',
    ]
    source[-2:-2]=abi.get('local_registers', ())
    if abi['sm11']:
        source[-2:-2]=['    .reg .b32 %spill0;']
    if ordered_diagnostic:
        source[-2:-2]=['    .reg .u32 %iterations, %diagnostic;',
                         '    .reg .pred %budget_ok;',
                         '    mov.u32 %iterations, 0;']
    stack=[]
    targets=set()
    for address,pred,op,args in instructions:
        while stack and address==stack[-1]:
            stack.pop()
        if op=='SSY':
            if pred:
                raise ValueError('Conditional reconvergence setup')
            stack.append(int(args[0],16))
            targets.add(stack[-1])
        elif op.startswith('BRA'):
            targets.add(int(args[-1],16))
    if stack:
        raise ValueError('Unbalanced reconvergence targets')
    stack=[]
    for address,pred,op,args in instructions:
        while stack and address==stack[-1]:
            stack.pop()
        if address in targets:
            source.append(f'L{address:04x}:')
        if ordered_diagnostic and abi['sm11'] and address in (0x320,0x1018,0x11e8):
            resume={0x320:0x340,0x1018:0x1028,0x11e8:0x1208}[address]
            source.extend((
                '    add.u32 %iterations, %iterations, 1;',
                '    setp.lt.u32 %budget_ok, %iterations, 8192;',
                f'    @%budget_ok bra BUDGET_OK_{address:04x};',
                '    ld.param.u32 %diagnostic, [arg0];',
                f'    atom.global.cas.b32 %t0, [%diagnostic], 0x80000000, 0xdead{address:04x};',
                f'    bra L{resume:04x};',
                f'BUDGET_OK_{address:04x}:',
            ))
        if ordered_diagnostic and not abi['sm11'] and address==0xd28:
            source.extend((
                '    add.u32 %iterations, %iterations, 1;',
                '    setp.lt.u32 %budget_ok, %iterations, 4096;',
                '    @%budget_ok bra BUDGET_OK;',
                '    setp.lt.u32 %budget_ok, %r15, %r19;',
                '    @!%budget_ok ret;',
                '    shr.u32 %diagnostic, %r15, 2;',
                '    ld.param.u32 %t0, [arg0];',
                '    add.u32 %diagnostic, %diagnostic, %t0;',
                '    st.global.u32 [%diagnostic], 0xdead0007;',
                '    ret;',
                'BUDGET_OK:',
            ))
        if op=='SSY':
            stack.append(int(args[0],16))
            continue
        if split_iteration and address==0xb0:
            if op!='MOV' or args!=['R7','RZ']:
                raise ValueError('Iteration register changed')
            source.append('    ld.param.u32 %r7, [launch_iteration];')
            continue
        if abi['sm11'] and op=='S2R' and args[-1]=='SR_SWinLo':
            if address not in (0x1a0,0x278,0x1068,0x1140):
                raise ValueError('Unexpected shared-memory check')
            continue
        if abi['sm11'] and address in (0x1e0,0x288,0x10a8,0x1150):
            if op!='ISETP.EQ.U32.AND' or args[0]!='P3':
                raise ValueError('Shared-memory predicate changed')
            source.append('    and.pred %p3, %never, %never;')
            continue
        if pred:
            skip='@' if pred.startswith('!') else '@!'
            source.append(f'    {skip}{as_pred(pred.lstrip("!"))} bra S{address:04x};')
        if op.startswith('BRA'):
            if len(args)==1:
                source.append(f'    bra L{int(args[0],16):04x};')
            elif args[0]!='CC.F':
                raise ValueError(f'Unhandled branch flags {args}')
        else:
            body=instruction_class(abi)
            body.translate(op.removesuffix('.S'),args)
            release_sites=(0xf90,0xfe0) if abi['sm11'] else (0xcb0,0xd00)
            if ordered_diagnostic and address in release_sites:
                assert op=='ST' and body.lines[0].startswith('    st.global.u32 ')
                source.append('    membar.gl;')
                body.lines[0]=body.lines[0].replace('st.global','st.volatile.global')
            source.extend(body.lines)
            if ordered_diagnostic and op=='LD.CV':
                source.append('    membar.gl;')
            if op.endswith('.S'):
                if not stack:
                    raise ValueError('Reconvergence without matching SSY')
                source.append(f'    bra L{stack[-1]:04x};')
        if pred:
            source.append(f'S{address:04x}:')
    source.extend(('    ret;','}',''))
    return '\n'.join(source)

def main():
    args=sys.argv[1:]
    ordered_diagnostic='--ordered-diagnostic' in args
    split_iteration='--split-iteration' in args
    cubin,sass,ptx=map(Path,(x for x in args if x not in ('--ordered-diagnostic','--split-iteration')))
    abi=elf_metadata(cubin)
    instructions=parse(sass.read_text(),abi['kernel'],abi['count'])
    ptx.write_text(lift(abi,instructions,ordered_diagnostic,split_iteration))
    report=abi|{'source_instructions':len(instructions),'opcode_variants':len(Counter(x[2] for x in instructions))}
    if split_iteration:
        report.update(original_span=abi['span'],span=abi['span']+4,split_iteration=True)
    print(json.dumps(report))

if __name__=='__main__':
    main()
