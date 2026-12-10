from pathlib import Path
import csv, datetime as dt, subprocess, hashlib, tarfile, re, gzip, io, collections, concurrent.futures, sys
root=Path(__file__).resolve().parent
raw=root/'原始資料_M03A'
raw.mkdir(parents=True,exist_ok=True)
src=root/'春節日期.csv'
years=[]
for row in csv.DictReader(src.open(encoding='utf-8-sig')):
 if 111<=int(row['roc'])<=115:
  start=dt.date.fromisoformat(row['start']); end=dt.date.fromisoformat(row['end']); eve=dt.date.fromisoformat(row['eve'])
  years.extend((start+dt.timedelta(days=i),eve) for i in range((end-start).days+1))
def fetch(pair):
 d,eve=pair; stamp=d.strftime('%Y%m%d'); name=f'M03A_{stamp}.tar.gz'; p=raw/name
 url=f'https://tisvcloud.freeway.gov.tw/history/TDCS/M03A/{name}'
 if not p.exists():
  part=p.with_suffix('.part')
  res=subprocess.run(['curl','-fLsS','--retry','2','--connect-timeout','20','--max-time','180',url,'-o',str(part)],capture_output=True,text=True)
  if res.returncode:
   part.unlink(missing_ok=True); return (d,eve,url,None,res.stderr.strip())
  part.replace(p)
 print('已下載',d,flush=True)
 return (d,eve,url,p,'')
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
 results=sorted(ex.map(fetch,years),key=lambda x:x[0])
with (root/'下載與完整性清單.csv').open('w',encoding='utf-8-sig',newline='') as mf, gzip.open(root/'春節每小時各門架車種通行量.csv.gz','wt',encoding='utf-8',newline='') as of:
 m=csv.writer(mf); w=csv.writer(of)
 m.writerow(['日期','除夕日期','相對除夕天數','原始資料網址','檔案','下載狀態','5分鐘檔案數','應有5分鐘檔案數','壓縮檔位元組','SHA256','備註'])
 w.writerow(['date','hour','lunar_new_year_eve_offset','gantry_id','direction','vehicle_type','traffic_count','observed_intervals','expected_intervals'])
 for d,eve,url,p,error in results:
  if p is None:
   m.writerow([d,eve,(d-eve).days,url,'','失敗',0,288,'','',error]);continue
  counts=collections.Counter(); observed=collections.Counter(); stamps=set(); errors=[]
  try:
   with tarfile.open(p,'r:gz') as tar:
    members=[x for x in tar if x.isfile() and x.name.endswith('.csv')]
    for member in members:
     match=re.search(r'_(\d{8})_(\d{4})\d{2}\.csv$',member.name)
     if not match or match.group(1)!=d.strftime('%Y%m%d'):
      errors.append('檔名日期錯誤');continue
     hhmm=match.group(2); stamps.add(hhmm)
     f=tar.extractfile(member)
     for row in csv.reader(io.TextIOWrapper(f,encoding='utf-8-sig')):
      if len(row)!=5:
       errors.append('欄位異常');continue
      timestamp,gantry,direction,vehicle,value=row
      try:
       if timestamp[:10]!=str(d) or timestamp[11:16]!=hhmm[:2]+':'+hhmm[2:]: raise ValueError('timestamp')
       key=(int(hhmm[:2]),gantry,direction,vehicle)
       counts[key]+=int(value); observed[key]+=1
      except ValueError: errors.append('日期或數值異常')
   expected={f'{h:02d}{mi:02d}' for h in range(24) for mi in range(0,60,5)}
   missing=len(expected-stamps); extra=len(stamps-expected)
   if len(members)!=288 or missing or extra: errors.append(f'檔數{len(members)} 缺{missing} 多{extra}')
   for key in sorted(counts): w.writerow([d,f'{key[0]:02d}',(d-eve).days,*key[1:],counts[key],observed[key],12])
   checksum=hashlib.sha256(p.read_bytes()).hexdigest()
   m.writerow([d,eve,(d-eve).days,url,p.name,'完成',len(stamps),288,p.stat().st_size,checksum,'；'.join(sorted(set(errors)))])
   print('已整理',d,'筆數',len(counts),'時段',len(stamps),flush=True)
  except Exception as exc:
   m.writerow([d,eve,(d-eve).days,url,p.name,'處理失敗',len(stamps),288,p.stat().st_size,'',str(exc)])
