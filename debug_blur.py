
import sys
sys.path.insert(0, r"C:/Users/AGUNG/AppData/Local/hermes/cache/scratch/u1-shaper-per-head/tools")
import make_synthetic_ringing as ms, ringing_analyzer as ra

def blur_x(rows, k):
    out=[]
    for row in rows:
        n=len(row); r=[]
        for i in range(n):
            lo=max(0,i-k//2); hi=min(n,i+k//2+1)
            r.append(sum(row[lo:hi])//(hi-lo))
        out.append(r)
    return out

for k in (1,3,5):
    errs=[]
    for f in (44,54,64):
        rows=ms.make(f, seed=5)
        if k>1: rows=blur_x(rows,k)
        res=ra.analyze_roi(rows,[40,60,440,180],120.0,mm_per_px=0.05)
        errs.append((f,res['freq_hz'],round(100*(res['freq_hz']-f)/f,2),res['confidence'],res['reliable']))
    print('blur',k,errs)
# perspective squeeze: resample x by factor
def squeeze(rows, factor):
    out=[]
    for row in rows:
        n=len(row); m=int(n*factor); r=[]
        for i in range(m):
            src=min(n-1,int(i/factor)); r.append(row[src])
        out.append(r)
    return out
rows=squeeze(ms.make(54, seed=5),0.8)  # simulated perspective: x compressed 20% -> need to pass adjusted mm_per_px? (0.05/0.8)
res=ra.analyze_roi(rows,[40,60,440,180],120.0,mm_per_px=0.05/0.8)
print('squeeze 0.8 w/ corrected scale:',res['freq_hz'], 'conf',res['confidence'])
res2=ra.analyze_roi(rows,[40,60,440,180],120.0,mm_per_px=0.05)
print('squeeze 0.8 with wrong scale:',res2['freq_hz'])
