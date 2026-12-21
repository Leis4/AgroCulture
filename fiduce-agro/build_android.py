"""Build a minimal Android WebView APK without an SDK. DEX 035, binary manifest, JAR signing.
For release builds use the standard Android project instead."""
from pathlib import Path
import struct as st, hashlib, zlib, zipfile, subprocess, os
P=Path(__file__).parent
U=lambda *x:st.pack('<'+'I'*len(x),*x)
H=lambda *x:st.pack('<'+'H'*len(x),*x)
NO=0xffffffff

def leb(n):
 b=bytearray()
 while n>=128:b.append((n&127)|128);n>>=7
 b.append(n);return b

def dex():
 A='Landroid/app/Activity;'; C='Landroid/content/Context;'; B='Landroid/os/Bundle;'; V='Landroid/view/View;'; W='Landroid/webkit/WebView;'; S='Landroid/webkit/WebSettings;'; CH='Landroid/webkit/WebChromeClient;'; WIN='Landroid/view/Window;'; M='Lcom/fiduce/agro/MainActivity;'; STR='Ljava/lang/String;'; URL='file:///android_asset/index.html'
 # method = class, name, return, parameters
 ctor=(M,'<init>','V',()); create=(M,'onCreate','V',(B,)); ac=(A,'<init>','V',()); ao=(A,'onCreate','V',(B,)); wc=(W,'<init>','V',(C,)); gs=(W,'getSettings',S,()); js=(S,'setJavaScriptEnabled','V',('Z',)); ds=(S,'setDomStorageEnabled','V',('Z',)); cc=(CH,'<init>','V',()); setcc=(W,'setWebChromeClient','V',(CH,)); sc=(A,'setContentView','V',(V,)); load=(W,'loadUrl','V',(STR,)); gw=(A,'getWindow',WIN,()); status=(WIN,'setStatusBarColor','V',('I',)); nav=(WIN,'setNavigationBarColor','V',('I',)); decor=(WIN,'getDecorView',V,()); ui=(V,'setSystemUiVisibility','V',('I',));
 methods=[ctor,create,ac,ao,wc,gs,js,ds,cc,setcc,sc,load,gw,status,nav,decor,ui]
 types=set(); strings={URL,'MainActivity.java'}; protos=set()
 for c,n,r,p in methods:types.update([c,r,*p]);strings.add(n);protos.add((r,p))
 short=lambda t:t if len(t)==1 else 'L'
 shorty=lambda r,p:short(r)+''.join(map(short,p))
 strings.update(types);strings.update(shorty(r,p) for r,p in protos);strings=sorted(strings);si={v:i for i,v in enumerate(strings)};types=sorted(types,key=si.get);ti={v:i for i,v in enumerate(types)};protos=sorted(protos,key=lambda p:(ti[p[0]],tuple(ti[t] for t in p[1])));pi={v:i for i,v in enumerate(protos)};methods=sorted(methods,key=lambda m:(ti[m[0]],si[m[1]],pi[m[2:]]));mi={v:i for i,v in enumerate(methods)}
 off=112; so=off;off+=4*len(strings);to=off;off+=4*len(types);po=off;off+=12*len(protos);mo=off;off+=8*len(methods);co=off;off+=32;dataoff=off;data=bytearray();maps=[(0,1,0),(1,len(strings),so),(2,len(types),to),(3,len(protos),po),(5,len(methods),mo),(6,1,co)]
 def pos():return dataoff+len(data)
 def align():data.extend(b'\0'*((-pos())%4))
 pl={}; params=sorted(set(p for r,p in protos if p),key=lambda p:tuple(ti[t] for t in p));align();first=pos()
 for p in params:align();pl[p]=pos();data.extend(U(len(p))+H(*(ti[t] for t in p)))
 if params:maps.append((0x1001,len(params),first))
 stringoff=[];first=pos()
 for s in strings:stringoff.append(pos());data.extend(leb(len(s))+s.encode()+b'\0')
 maps.append((0x2002,len(strings),first))
 def inv(op,m,*regs):
  rr=list(regs)+[0]*(5-len(regs));return [op|(rr[4]<<8)|(len(regs)<<12),mi[m],rr[0]|rr[1]<<4|rr[2]<<8|rr[3]<<12]
 def new(reg,t):return [0x22|reg<<8,ti[t]]
 def move(reg):return [0x0c|reg<<8]
 def c32(reg,v):return [0x14|reg<<8,v&0xffff,(v>>16)&0xffff]
 def code(regs,ins,outs,words):
  align();o=pos();data.extend(H(regs,ins,outs,0)+U(0,len(words))+H(*words));return o
 align();first=pos();ctoroff=code(1,1,1,inv(0x70,ac,0)+[0x0e]);words=inv(0x6f,ao,3,4)
 # window system bars, then WebView
 words+=inv(0x6e,gw,3)+move(0)+c32(1,0xfff1f2f3)+inv(0x6e,status,0,1)+inv(0x6e,nav,0,1)+inv(0x6e,decor,0)+move(1)+c32(2,8192|16)+inv(0x6e,ui,1,2)
 words+=new(0,W)+inv(0x70,wc,0,3)+inv(0x6e,gs,0)+move(1)+[0x1212]+inv(0x6e,js,1,2)+inv(0x6e,ds,1,2)+new(1,CH)+inv(0x70,cc,1)+inv(0x6e,setcc,0,1)+inv(0x6e,sc,3,0)+[0x011a,si[URL]]+inv(0x6e,load,0,1)+[0x0e]
 createoff=code(5,2,2,words);maps.append((0x2001,2,first));classdata=pos();data.extend(b'\0\0\1\1'+leb(mi[ctor])+leb(0x10001)+leb(ctoroff)+leb(mi[create])+leb(4)+leb(createoff));maps.append((0x2000,1,classdata));align();mapoff=pos();maps.append((0x1000,1,mapoff));maps.sort(key=lambda x:x[2]);data.extend(U(len(maps)));data.extend(b''.join(H(t,0)+U(n,o) for t,n,o in maps));size=pos()
 hdr=b'dex\n035\0'+U(0)+b'\0'*20+U(size,112,0x12345678,0,0,mapoff,len(strings),so,len(types),to,len(protos),po,0,0,len(methods),mo,1,co,len(data),dataoff)
 ids=b''.join(U(x) for x in stringoff)+b''.join(U(si[t]) for t in types)+b''.join(U(si[shorty(r,p)],ti[r],pl.get(p,0)) for r,p in protos)+b''.join(H(ti[c],pi[r,p])+U(si[n]) for c,n,r,p in methods)+U(ti[M],1,ti[A],0,si['MainActivity.java'],0,classdata,0)
 out=bytearray(hdr+ids+data);assert len(out)==size;out[12:32]=hashlib.sha1(out[32:]).digest();out[8:12]=U(zlib.adler32(out[12:])&NO);return bytes(out)

def manifest():
 # Resource IDs for framework attributes. Resource map corresponds to string pool indexes.
 attrs={'theme':0x01010000,'label':0x01010001,'name':0x01010003,'exported':0x01010010,'minSdkVersion':0x0101020c,'versionCode':0x0101021b,'versionName':0x0101021c,'targetSdkVersion':0x01010270,'allowBackup':0x01010280}
 strings=list(attrs)+['android','http://schemas.android.com/apk/res/android','manifest','package','com.fiduce.agro','1.0','uses-sdk','application','Fiduce Agro','activity','com.fiduce.agro.MainActivity','intent-filter','action','android.intent.action.MAIN','category','android.intent.category.LAUNCHER'];idx={s:i for i,s in enumerate(strings)};uri=idx['http://schemas.android.com/apk/res/android'];
 def chunk(t,hs,body):return H(t,hs)+U(8+len(body))+body
 raw=bytearray();offset=[]
 for s in strings:
  b=s.encode();offset.append(len(raw));raw.extend(bytes([len(s),len(b)])+b+b'\0')
 raw.extend(b'\0'*((-len(raw))%4));pool=chunk(1,28,U(len(strings),0,0x100,28+4*len(strings),0)+U(*offset)+raw);res=chunk(0x180,8,U(*attrs.values()))
 def node(t,ext):return chunk(t,16,U(1,NO)+ext)
 def ns(t):return node(t,U(idx['android'],uri))
 def attr(name,val,kind=3,android=True):
  v=idx[val] if kind==3 else val;return U(uri if android else NO,idx[name],v if kind==3 else NO)+H(8)+bytes([0,kind])+U(v)
 def start(name,*aa):return node(0x102,U(NO,idx[name])+H(20,20,len(aa),0,0,0)+b''.join(aa))
 def end(name):return node(0x103,U(NO,idx[name]))
 body=pool+res+ns(0x100)+start('manifest',attr('package','com.fiduce.agro',android=False),attr('versionCode',1,0x10),attr('versionName','1.0'))+start('uses-sdk',attr('minSdkVersion',26,0x10),attr('targetSdkVersion',28,0x10))+end('uses-sdk')+start('application',attr('theme',0x0103000e,1),attr('label','Fiduce Agro'),attr('allowBackup',0,0x12))+start('activity',attr('name','com.fiduce.agro.MainActivity'),attr('exported',NO,0x12))+start('intent-filter')+start('action',attr('name','android.intent.action.MAIN'))+end('action')+start('category',attr('name','android.intent.category.LAUNCHER'))+end('category')+end('intent-filter')+end('activity')+end('application')+end('manifest')+ns(0x101)
 return chunk(3,8,body)

def build():
 unsigned=P/'unsigned.apk'; signed=P/'FiduceAgro.apk';
 with zipfile.ZipFile(unsigned,'w',zipfile.ZIP_DEFLATED) as z:z.writestr('AndroidManifest.xml',manifest());z.writestr('classes.dex',dex());z.write(P/'FiduceAgro.html','assets/index.html')
 key=P/'debug-signing.p12'
 if not key.exists():subprocess.run(['keytool','-genkeypair','-keystore',str(key),'-storetype','PKCS12','-storepass','android','-keypass','android','-alias','fiduce','-keyalg','RSA','-keysize','2048','-validity','10000','-dname','CN=Fiduce Agro Test, O=Fiduce Agro'],check=True)
 subprocess.run(['jarsigner','-keystore',str(key),'-storepass','android','-sigalg','SHA256withRSA','-digestalg','SHA-256','-signedjar',str(signed),str(unsigned),'fiduce'],check=True)
 subprocess.run(['jarsigner','-verify',str(signed)],check=True)
 with zipfile.ZipFile(signed) as z:assert z.testzip() is None;d=z.read('classes.dex');assert d[:8]==b'dex\n035\0' and d[12:32]==hashlib.sha1(d[32:]).digest() and st.unpack_from('<I',d,8)[0]==zlib.adler32(d[12:])&NO
 print('APK packaged, signed, ZIP and DEX checks passed. Device installation not tested.')
if __name__=='__main__':build()
