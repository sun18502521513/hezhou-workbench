# coding: utf-8
"""Fixed-path bounded readback of the locally verified report, never arbitrary files."""
import hashlib,os,stat,re
MAX_BYTES=4096
SHA=re.compile(r'[a-f0-9]{64}')
def read_verified(workspace,project,proof):
 if project!='public-document' or type(proof) is not dict or proof.get('path')!='evidence.txt' or type(proof.get('bytes')) is not int or not 1<=proof['bytes']<=MAX_BYTES or type(proof.get('sha256')) is not str or not SHA.fullmatch(proof['sha256']):raise ValueError('invalid report proof')
 flags=os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW
 fd=os.open(workspace,flags)
 try:
  core=os.open('.agent-core',flags,dir_fd=fd)
  try:
   projectfd=os.open('p-public-document',flags,dir_fd=core)
   try:
    reportfd=os.open('evidence.txt',os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=projectfd)
    with os.fdopen(reportfd,'rb') as f:
     st=os.fstat(f.fileno())
     if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_size!=proof['bytes']:raise ValueError('report file mismatch')
     data=f.read(MAX_BYTES+1)
     final=os.fstat(f.fileno())
     if final.st_dev!=st.st_dev or final.st_ino!=st.st_ino or final.st_size!=st.st_size or final.st_mtime_ns!=st.st_mtime_ns:raise ValueError('report changed while reading')
     actual=os.stat('evidence.txt',dir_fd=projectfd,follow_symlinks=False)
     if actual.st_dev!=st.st_dev or actual.st_ino!=st.st_ino:raise ValueError('report replaced')
   finally:os.close(projectfd)
  finally:os.close(core)
 finally:os.close(fd)
 if len(data)!=proof['bytes'] or hashlib.sha256(data).hexdigest()!=proof['sha256']:raise ValueError('report SHA mismatch')
 data.decode('utf8','strict')
 return data
