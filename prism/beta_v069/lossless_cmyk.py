"""Embed exact CMYK pixels with Flate compression, no JPEG artifacts or DPI reduction."""
from pypdf import PdfWriter,PdfReader
from pypdf.generic import NameObject as N, DictionaryObject as D, NumberObject as I, DecodedStreamObject, EncodedStreamObject
import zlib
from pathlib import Path

def save_cmyk_pdf(im,path,dpi=300):
 assert im.mode=='CMYK';w,h=im.size;pw,ph=w*72/dpi,h*72/dpi
 doc=PdfWriter();page=doc.add_blank_page(pw,ph)
 image=EncodedStreamObject();image._data=zlib.compress(im.tobytes(),9)
 image.update({N('/Type'):N('/XObject'),N('/Subtype'):N('/Image'),N('/Width'):I(w),N('/Height'):I(h),N('/ColorSpace'):N('/DeviceCMYK'),N('/BitsPerComponent'):I(8),N('/Filter'):N('/FlateDecode')})
 ref=doc._add_object(image);page[N('/Resources')]=D({N('/XObject'):D({N('/Im0'):ref})})
 stream=DecodedStreamObject();stream.set_data(f'q {pw:.8f} 0 0 {ph:.8f} 0 0 cm /Im0 Do Q\n'.encode());page[N('/Contents')]=doc._add_object(stream)
 with Path(path).open('xb') as f:doc.write(f)
 reader=PdfReader(path);raw=reader.pages[0]['/Resources']['/XObject']['/Im0'].get_data();assert raw==im.tobytes()
