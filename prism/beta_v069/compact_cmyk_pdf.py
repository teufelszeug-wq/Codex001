"""Keep 300dpi full-page geometry; map rare anti-aliased CMYK colors to a compact
indexed DeviceCMYK palette. Frequent ink colors and all source text geometry stay.
This is a viewing proof; not a calibrated physical-print proof."""
import numpy as np,zlib,sys,json,hashlib
from pathlib import Path
from pypdf import PdfReader,PdfWriter
from pypdf.generic import NameObject as N, ArrayObject as A, NumberObject as I, ByteStringObject as B

def compress(src,dst):
 reader=PdfReader(src);writer=PdfWriter();writer.clone_document_from_reader(reader);stats=[]
 for i,pg in enumerate(writer.pages,1):
  im=pg['/Resources']['/XObject']['/Im0'].get_object();raw=im.get_data();w,h=int(im['/Width']),int(im['/Height']);assert im['/ColorSpace']=='/DeviceCMYK' and len(raw)==w*h*4
  arr=np.frombuffer(raw,dtype=np.uint32);vals,counts=np.unique(arr,return_counts=True);order=np.argsort(-counts,kind='stable')[:256];sel=vals[order];pal=sel.view(np.uint8).reshape(-1,4).copy();colors=vals.view(np.uint8).reshape(-1,4).astype(np.int32);p=pal.astype(np.int32)
  idx=np.empty(len(vals),dtype=np.uint8);maxerr=0
  for k in range(0,len(vals),512):
   diff=colors[k:k+512,None,:]-p[None,:,:];err=np.sum(diff*diff,axis=2);best=err.argmin(axis=1);idx[k:k+512]=best;maxerr=max(maxerr,int(err.min(axis=1).max()))
  # Map 32-bit pixel to its unique-value index; chunk input to bound memory.
  out=bytearray()
  for k in range(0,len(arr),1<<20):out+=idx[np.searchsorted(vals,arr[k:k+(1<<20)])].tobytes()
  assert len(out)==w*h
  im._data=zlib.compress(out,9);im[N('/ColorSpace')]=A([N('/Indexed'),N('/DeviceCMYK'),I(len(pal)-1),B(pal.tobytes())]);im[N('/Filter')]=N('/FlateDecode');im.pop(N('/DecodeParms'),None)
  fraction=float(counts[order].sum()/len(arr));assert fraction>.99
  stats.append(dict(page=i,colors=len(vals),palette=len(pal),exact_pixel_fraction=fraction,max_squared_channel_error=maxerr,raw_pixel_sha=hashlib.sha256(raw).hexdigest(),indexed_bytes=len(im._data)))
 with Path(dst).open('xb') as f:writer.write(f)
 q=PdfReader(dst);assert len(q.pages)==len(reader.pages)
 for a,b in zip(reader.pages,q.pages):assert a.mediabox==b.mediabox and a.get_contents().get_data()==b.get_contents().get_data()
 return stats
if __name__=='__main__':
 s=compress(sys.argv[1],sys.argv[2]);print(json.dumps(s,indent=2))
