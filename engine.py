import math,re,collections,subprocess,hashlib
from datetime import date,timedelta
# Small supervised classifier. Training examples are synthetic and advisory.
samples={
'Damage':['arrived damaged cracked broken screen','the glass shattered in transit','box dented headphones broken','item defective not working damaged','leaking bottle cracked lid'],
'Delivery':['order never arrived missing parcel','tracking says delivered but nothing here','have not received my package','delivery delayed parcel lost','missing shipment never delivered'],
'Wrong item':['received wrong size','different product sent','wrong colour jacket','item does not match listing','incorrect model received'],
'Return':['changed my mind','return this unused item','does not fit','no longer need this','want store credit for return']}
def tokens(s):
    return re.findall('[a-z]+',s.lower())
counts={k:collections.Counter(tokens(' '.join(v))) for k,v in samples.items()}
vocab=set().union(*counts.values())
def classify(s):
    words=set(tokens(s)) & vocab
    if not words:return 'Unclear'
    return max(counts,key=lambda k:sum(math.log((counts[k][w]+1)/(counts[k].total()+len(vocab))) for w in words))

def orders():
    return {k:dict(name=n,item=i,amount=a,date=str(date.today()-timedelta(days=d)),finding=f) for k,n,i,a,d,f in [
        ('DS-1042','Anaya Rao','Studio headphones',7999,4,'Damage'),
        ('DS-1043','Kabir Shah','Travel speaker',3499,8,'Pending'),
        ('DS-1044','Maya Sen','Linen jacket',2499,45,'Wrong item'),
        ('DS-1045','Arjun Nair','Cinema camera',125000,2,'Damage'),
        ('DS-1046','Tara Bose','Reading lamp',1899,6,'Delivery')]}

def extract(data):
    if not data:return 'No attachment',False
    from PIL import Image
    digest=hashlib.sha256(data).hexdigest()[:12]
    pdf=data.startswith(b'%PDF')
    if not pdf and not data.startswith((b'\xff\xd8\xff',b'\x89PNG')):return 'Unsupported document',True
    try:
        if not pdf:
            import io
            with Image.open(io.BytesIO(data)) as img:
                if img.format not in ('PNG','JPEG') or img.width*img.height>16000000 or getattr(img,'is_animated',False):
                    return 'Unsupported image',True
                img.verify()
            from PIL import ImageOps
            with Image.open(io.BytesIO(data)) as source:
                gray=ImageOps.exif_transpose(source).convert('L')
                gray.thumbnail((2400,3000))
                gray=ImageOps.autocontrast(gray)
                if gray.width<900:gray=gray.resize((gray.width*2,gray.height*2))
                buf=io.BytesIO()
                gray.save(buf,format='PNG')
                data=buf.getvalue()
        cmd=['pdftotext','-f','1','-l','2','-','-'] if pdf else ['tesseract','stdin','stdout']
        text=subprocess.run(cmd,input=data,capture_output=True,timeout=6,check=True).stdout.decode(errors='replace')[:16000]
        text=re.sub(r'(?i)for(?=(?:DS|INV|ORD)-[0-9])','for ',text)
        ids=set(re.findall(r'\b(?:DS|ORD|INV)-[A-Z0-9]+\b',text.upper()))
        if not ids:
            ids=set(re.findall(r'(?i)\b(?:order|invoice|receipt)\s*(?:number|no\.?|id|#)?\s*[:#-]?\s*([A-Z0-9-]*\d[A-Z0-9-]*)\b',text.upper()))
        if not re.search(r'(?i)\b(order|invoice|receipt|bill|tax invoice)\b',text):
            return 'No invoice labels found',True
        amounts=set(re.findall(r'\b(?:grand total|total|amount paid|amount due|net payable)\s*[: ]*\s*(?:INR|₹|Rs\.?)?\s*([\d,]+(?:\.\d+)?)',text,re.I))
        if len(ids)==len(amounts)==1 and float(next(iter(amounts)).replace(',',''))>0:
            return (ids.pop(),float(amounts.pop().replace(',','')),digest),False
    except (OSError,ValueError,subprocess.SubprocessError,SyntaxError,Image.DecompressionBombError):pass
    return 'Unreadable or ambiguous invoice · '+digest,True

def evidence(data,k,a):
    result,flag=extract(data)
    if isinstance(result,tuple):
        key,amount,digest=result
        flag=key!=k or amount!=a
        result=f'{key} · ₹{amount:,.2f} · {digest} · '+('Mismatch' if flag else 'Fields match, authenticity unverified')
    return result,flag
