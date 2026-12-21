"""Add APK Signature Scheme v2 (RSA PKCS#1 SHA-256) to a v1-signed APK."""
from pathlib import Path
import struct as s,hashlib
from cryptography.hazmat.primitives.serialization import pkcs12,Encoding,PublicFormat
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives import hashes
P=Path(__file__).parent
U=lambda n:s.pack('<I',n)
Q=lambda n:s.pack('<Q',n)
L=lambda b:U(len(b))+b
MAGIC=b'APK Sig Block 42';ALG=0x0103

def digest(sections):
 chunks=[]
 for sec in sections:
  for i in range(0,len(sec),1024*1024):
   c=sec[i:i+1024*1024];chunks.append(hashlib.sha256(b'\xa5'+U(len(c))+c).digest())
 return hashlib.sha256(b'\x5a'+U(len(chunks))+b''.join(chunks)).digest()

def add(path,keyfile):
 data=path.read_bytes();e=data.rfind(b'PK\x05\x06');assert e>=0 and e+22+s.unpack_from('<H',data,e+20)[0]==len(data)
 cd=s.unpack_from('<I',data,e+16)[0];assert data[cd:cd+4]==b'PK\x01\x02';key,cert,_=pkcs12.load_key_and_certificates(keyfile.read_bytes(),b'android');d=digest([data[:cd],data[cd:e],data[e:]])
 signed=L(L(U(ALG)+L(d)))+L(L(cert.public_bytes(Encoding.DER)))+L(b'');sig=key.sign(signed,padding.PKCS1v15(),hashes.SHA256());key.public_key().verify(sig,signed,padding.PKCS1v15(),hashes.SHA256());signer=L(signed)+L(L(U(ALG)+L(sig)))+L(key.public_key().public_bytes(Encoding.DER,PublicFormat.SubjectPublicKeyInfo));value=L(L(signer));pair=Q(4+len(value))+U(0x7109871a)+value;size=len(pair)+24;block=Q(size)+pair+Q(size)+MAGIC;end=bytearray(data[e:]);end[16:20]=U(cd+len(block));path.write_bytes(data[:cd]+block+data[cd:e]+end)
 # Independently re-derive the digest from the final file and verify signature.
 final=path.read_bytes();ee=final.rfind(b'PK\x05\x06');cc=s.unpack_from('<I',final,ee+16)[0];assert final[cc-16:cc]==MAGIC;bs=s.unpack_from('<Q',final,cc-24)[0];start=cc-bs-8;assert start==cd;ee_bytes=bytearray(final[ee:]);ee_bytes[16:20]=U(start);assert digest([final[:start],final[cc:ee],ee_bytes])==d
 print('APK v2 block added; RSA signature and content digest verified locally.')
if __name__=='__main__':add(P/'FiduceAgro.apk',P/'debug-signing.p12')
